"""The lines that `official` reads, and Ethereum's own specification, run on them.

The fields of a line are separated by spaces, numbers are hexadecimal, and `-` is nothing. A line has one transaction:

    block          NUMBER,TIMESTAMP,COINBASE,GAS_LIMIT,BASE_FEE,PREV_RANDAO,BLOB_BASE_FEE,CHAIN_ID,MOST_BLOBS
                   or `+` if this is the next transaction of the same block, in the world that the line above leaves
    hashes         the last 256 blocks' hashes, if a contract asks for one: NUMBER=HASH,..
    transaction    SENDER,NONCE,GAS,TO,VALUE,MAX_FEE,MAX_TIP,CHAIN_ID
    input
    access list    ADDRESS:KEY,KEY,..;..
    blobs          MAX_FEE:HASH,HASH,..
    authorizations CHAIN_ID:ADDRESS:NONCE:AUTHORITY;..
    result         invalid, or ok or fails with the gas used and the output, as in ok:5208:-
    logs           ADDRESS:TOPIC,TOPIC,..:BYTES;..
    before         ADDRESS:NONCE:BALANCE:CODE:KEY=VALUE,..;..
    after          the same for all accounts and slots that are there before or after, or were touched
    name

or a whole block:

    =
    block          as above
    hashes         as above
    roots          the parent block's hash, and the root of the parent's beacon block: PARENT_HASH,BEACON_ROOT
    transactions   for each the five fields from `transaction` to `authorizations`: A/B/C/D/E|..
    withdrawals    ADDRESS:AMOUNT;.. with amounts in units of 10^9 wei
    receipts       invalid, or the result of each transaction as above: RESULT;..
    logs           as above for each transaction: LOGS|..
    requests       what the contracts of EIP-7002 and EIP-7251 give at the end: BYTES:BYTES
    before         as above
    after          as above, and nothing if the block is invalid
    name
"""

from contextlib import contextmanager
from dataclasses import dataclass, field

from ethereum.crypto.hash import Hash32, keccak256
from ethereum.exceptions import InvalidBlock, InvalidSignatureError, InvalidTransaction
from ethereum.forks.bpo1.vm.gas import GasCosts as Bpo1Costs
from ethereum.forks.bpo2.vm.gas import GasCosts as Bpo2Costs
from ethereum.forks.osaka import fork
from ethereum.forks.osaka.blocks import Withdrawal
from ethereum.forks.osaka.fork_types import Authorization
from ethereum.forks.osaka.state_tracker import BlockState
from ethereum.forks.osaka.transactions import Access, BlobTransaction, FeeMarketTransaction, SetCodeTransaction
from ethereum.forks.osaka.vm import BlockEnvironment, BlockOutput, eoa_delegation
from ethereum.forks.osaka.vm.gas import GasCosts, calculate_blob_gas_price
from ethereum.forks.osaka.vm.instructions import Ops, op_implementation
from ethereum.state import Account
from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32
from ethereum_types.numeric import U8, U64, U256, Uint


# The forks BPO1 and BPO2 are Osaka with other numbers for blobs. For how many fit in a block: the number by which the
# blob base fee grows
FRACTIONS = {int(it.BLOB_SCHEDULE_MAX): it.BLOB_BASE_FEE_UPDATE_FRACTION for it in (GasCosts, Bpo1Costs, Bpo2Costs)}


def use_blobs(most):
    """Makes the specification follow the fork in which so many blobs fit in a block."""
    GasCosts.BLOB_BASE_FEE_UPDATE_FRACTION = FRACTIONS[most]
    fork.MAX_BLOB_GAS_PER_BLOCK = U64(most) * GasCosts.PER_BLOB


def number(text):
    return int(text, 16) if text not in ("", "0x") else 0


def address(n):
    return Bytes20(n.to_bytes(20, "big"))


def word(n):
    return Bytes32(n.to_bytes(32, "big"))


def hexes(data):
    return bytes(data).hex() or "-"


def whole(data):
    """A number from its bytes"""
    return int.from_bytes(data, "big")


def split(text, by):
    return [] if text == "-" else [part for part in text.split(by) if part]


# ---- Writing


@dataclass
class Transaction:
    """What the crate `transactions` has too"""

    sender: int
    nonce: int
    gas: int
    to: int | None
    value: int
    max_fee: int
    max_tip: int
    chain: int | None
    input: bytes = b""
    # An address and its keys
    access: list = field(default_factory=list)
    # The highest fee and the hashes
    blobs: tuple | None = None
    # The chain, the address, the nonce, and who signed it, or None
    authorizations: list | None = None

    def show(self):
        """The fields from `transaction` to `authorizations`"""
        head = [self.sender, self.nonce, self.gas, self.to, self.value, self.max_fee, self.max_tip, self.chain]
        access = [f"{place:x}:" + ",".join(f"{key:x}" for key in keys) for place, keys in self.access]
        blobs = authorizations = "-"
        if self.blobs is not None:
            blobs = f"{self.blobs[0]:x}:" + ",".join(f"{it:x}" for it in self.blobs[1])
        if self.authorizations is not None:
            shown = [":".join("-" if n is None else f"{n:x}" for n in it) for it in self.authorizations]
            authorizations = ";".join(shown) or ";"
        return [
            ",".join("-" if n is None else f"{n:x}" for n in head),
            hexes(self.input),
            ";".join(access) or "-",
            blobs,
            authorizations,
        ]


def show_accounts(state):
    """From the nonce, balance, code and storage of each account"""
    shown = []
    for name, (nonce, balance, code, slots) in sorted(state.items()):
        values = ",".join(f"{key:x}={value:x}" for key, value in slots.items())
        shown.append(f"{name:x}:{nonce:x}:{balance:x}:{hexes(code)}:{values}")
    return ";".join(shown) or "-"


def blob_base_fee(excess_blob_gas, most_blobs):
    use_blobs(most_blobs)
    return int(calculate_blob_gas_price(U64(excess_blob_gas)))


def show_block(n, time, coinbase, gas_limit, base_fee, randao, excess_blob_gas, chain, most_blobs):
    fee = blob_base_fee(excess_blob_gas, most_blobs)
    return ",".join(f"{it:x}" for it in [n, time, coinbase, gas_limit, base_fee, randao, fee, chain, most_blobs])


def show_hashes(block):
    """The hashes that the state tests give to the blocks before this one: those of their numbers in decimal"""
    earlier = range(max(block - 256, 0), block)
    return ",".join(f"{n:x}={whole(keccak256(str(n).encode())):x}" for n in earlier) or "-"


def show_logs(logs):
    return ";".join(
        f"{whole(log.address):x}:{','.join(f'{whole(it):x}' for it in log.topics)}:{hexes(log.data)}" for log in logs
    ) or "-"


# ---- The specification, run on lines


class Before:
    """The state before a line. It notes what is asked for."""

    def __init__(self, text):
        self.codes, self.accounts, self.slots, self.touched = {}, {}, {}, {}
        for account in split(text, ";"):
            name, nonce, balance, code, slots = account.split(":")
            code = Bytes(b"" if code == "-" else bytes.fromhex(code))
            self.codes[keccak256(code)] = code
            self.accounts[address(number(name))] = Account(
                nonce=Uint(number(nonce)), balance=U256(number(balance)), code_hash=keccak256(code)
            )
            pairs = [slot.split("=") for slot in split(slots, ",")]
            self.slots[address(number(name))] = {word(number(key)): U256(number(value)) for key, value in pairs}

    def get_account_optional(self, a):
        self.touched.setdefault(a, set())
        return self.accounts.get(a)

    def get_storage(self, a, key):
        self.touched.setdefault(a, set()).add(key)
        return self.slots.get(a, {}).get(key, U256(0))

    def get_code(self, code_hash):
        return self.codes[code_hash]

    def after(self, writes):
        """The state after a block's writes, with all that was touched"""
        found = {}
        for a in {*self.accounts, *self.touched, *writes.account_writes, *writes.storage_writes}:
            account = writes.account_writes[a] if a in writes.account_writes else self.accounts.get(a)
            slots = {key: U256(0) for key in {*self.slots.get(a, {}), *self.touched.get(a, ())}}
            if a not in writes.storage_clears:
                slots |= self.slots.get(a, {})
            slots |= writes.storage_writes.get(a, {})
            code = b""
            if account is not None and account.code_hash != keccak256(b""):
                code = writes.code_writes.get(account.code_hash) or self.codes[account.code_hash]
            nonce, balance = (account.nonce, account.balance) if account is not None else (0, 0)
            found[whole(a)] = (
                int(nonce), int(balance), bytes(code), {whole(key): int(slots[key]) for key in sorted(slots)}
            )
        return found


class Run:
    """What the changed parts of the specification see and note"""

    # The state before, and the output of the last message
    state = output = None
    asks_for_hash = False
    # The result and the logs of each transaction
    receipts = []


def keep_receipt(env, output, tx, index):
    gas, logs = output.block_gas_used, len(output.block_logs)
    run_transaction(env, output, tx, index)
    how = "ok" if Run.output.error is None else "fails"
    result = f"{how}:{int(output.block_gas_used - gas):x}:{hexes(Run.output.return_data)}"
    Run.receipts.append((result, output.block_logs[logs:]))


def sign(authorization):
    """Finds the authority that the line names, which `read_transaction` puts where the signature is."""
    if authorization.s == 0:
        raise InvalidSignatureError
    return address(int(authorization.r))


def keep_output(message):
    Run.output = run_message(message)
    return Run.output


def noting_slot(evm):
    """SSTORE, which doesn't ask for the state before if the contract is new"""
    if evm.stack:
        Run.state.touched.setdefault(evm.message.current_target, set()).add(word(int(evm.stack[-1])))
    store(evm)


def noting_hash(evm):
    Run.asks_for_hash = True
    block_hash(evm)


run_message, run_transaction = fork.process_message_call, fork.process_transaction
recover_sender, recover_authority = fork.recover_sender, eoa_delegation.recover_authority
store, block_hash = op_implementation[Ops.SSTORE], op_implementation[Ops.BLOCKHASH]


def change():
    """Makes the specification take signers from where `read_transaction` puts them, and note what it does."""
    fork.recover_sender = lambda tx: address(int(tx.r))
    fork.process_message_call, fork.process_transaction = keep_output, keep_receipt
    eoa_delegation.recover_authority = sign
    op_implementation[Ops.SSTORE], op_implementation[Ops.BLOCKHASH] = noting_slot, noting_hash


@contextmanager
def unchanged():
    """Within this, the specification is as it was written."""
    use_blobs(9)
    fork.recover_sender, eoa_delegation.recover_authority = recover_sender, recover_authority
    fork.process_message_call, fork.process_transaction = run_message, run_transaction
    op_implementation[Ops.SSTORE], op_implementation[Ops.BLOCKHASH] = store, block_hash
    try:
        yield
    finally:
        change()


change()


def read_transaction(fields, chain):
    """The transaction of a line. One with a single gas price works like one whose two fees are that price."""
    sender, nonce, gas, to, value, max_fee, max_tip, own_chain = fields[0].split(",")
    access = []
    for item in split(fields[2], ";"):
        place, keys = item.split(":")
        slots = tuple(word(number(key)) for key in split(keys, ","))
        access.append(Access(account=address(number(place)), slots=slots))
    common = dict(
        chain_id=U64(chain if own_chain == "-" else number(own_chain)),
        nonce=U64(number(nonce)),
        max_priority_fee_per_gas=Uint(number(max_tip)),
        max_fee_per_gas=Uint(number(max_fee)),
        gas=Uint(number(gas)),
        to=Bytes0(b"") if to == "-" else address(number(to)),
        value=U256(number(value)),
        data=Bytes(b"" if fields[1] == "-" else bytes.fromhex(fields[1])),
        access_list=tuple(access),
        y_parity=U256(0),
        r=U256(number(sender)),
        s=U256(0),
    )
    if fields[3] != "-":
        fee, hashes = fields[3].split(":")
        hashes = tuple(Hash32(word(number(it))) for it in split(hashes, ","))
        return BlobTransaction(**common, max_fee_per_blob_gas=U256(number(fee)), blob_versioned_hashes=hashes)
    if fields[4] != "-":
        authorizations = []
        for item in split(fields[4], ";"):
            its_chain, place, its_nonce, who = item.split(":")
            authorizations.append(
                Authorization(
                    chain_id=U256(number(its_chain)),
                    address=address(number(place)),
                    nonce=U64(number(its_nonce)),
                    y_parity=U8(0),
                    r=U256(0 if who == "-" else number(who)),
                    s=U256(who != "-"),
                )
            )
        return SetCodeTransaction(**common, authorizations=tuple(authorizations))
    return FeeMarketTransaction(**common)


class Replay:
    """A block that the specification runs with nothing but what the lines say: one transaction after the other, or as
    a whole. `excess_blob_gas` is what the blob base fee comes from."""

    def __init__(self, block, hashes, before, excess_blob_gas, roots="0,0"):
        parent, beacon = [Hash32(word(number(it))) for it in roots.split(",")]
        n, time, coinbase, gas_limit, base_fee, randao, blob_fee, self.chain, blobs = map(number, block.split(","))
        assert blob_base_fee(excess_blob_gas, blobs) == blob_fee
        self.before = Before(before)
        self.state = BlockState(pre_state=self.before)
        self.env = BlockEnvironment(
            chain_id=U64(self.chain),
            state=self.state,
            block_gas_limit=Uint(gas_limit),
            block_hashes=[Hash32(word(number(it.split("=")[1]))) for it in split(hashes, ",")] or [parent],
            coinbase=address(coinbase),
            number=Uint(n),
            base_fee_per_gas=Uint(base_fee),
            time=U256(time),
            prev_randao=word(randao),
            excess_blob_gas=U64(excess_blob_gas),
            parent_beacon_block_root=beacon,
        )
        self.output = BlockOutput()
        self.asks_for_hash = False
        self.count = 0
        # Why the last transaction or the block is invalid, if it is
        self.error = None

    def start(self):
        """The system calls that come before the first transaction"""
        Run.state = self.before
        for place, data in [
            (fork.BEACON_ROOTS_ADDRESS, self.env.parent_beacon_block_root),
            (fork.HISTORY_STORAGE_ADDRESS, self.env.block_hashes[-1]),
        ]:
            fork.process_unchecked_system_transaction(self.env, place, data)

    def run(self, fields):
        """The result and the logs of the next transaction, from its five fields"""
        Run.state, Run.asks_for_hash, self.error = self.before, False, None
        try:
            fork.process_transaction(self.env, self.output, read_transaction(fields, self.chain), Uint(self.count))
        except InvalidTransaction as error:
            self.error = error
            return "invalid", ()
        self.count += 1
        self.asks_for_hash |= Run.asks_for_hash
        return Run.receipts.pop()

    def run_whole(self, transactions, withdrawals):
        """The fields from `receipts` to `requests` of a block, from its transactions and withdrawals"""
        Run.state, Run.asks_for_hash, Run.receipts = self.before, False, []
        given = []
        for item in split(withdrawals, ";"):
            place, amount = item.split(":")
            given.append(Withdrawal(U64(0), U64(0), address(number(place)), U64(number(amount))))
        decoded = tuple(read_transaction(it.split("/"), self.chain) for it in split(transactions, "|"))
        try:
            self.output = fork.apply_body(self.env, decoded, tuple(given))
        except (InvalidBlock, InvalidTransaction) as error:
            self.error = error
            return ["invalid", "-", "-"]
        finally:
            self.asks_for_hash = Run.asks_for_hash
        # Each request starts with its type.
        requests = {request[0]: hexes(request[1:]) for request in self.output.requests}
        return [
            ";".join(result for result, _ in Run.receipts) or "-",
            "|".join(show_logs(logs) for _, logs in Run.receipts) or "-",
            f"{requests.get(1, '-')}:{requests.get(2, '-')}",
        ]

    def after(self):
        """The state now: the nonce, balance, code and storage of each account that was there or was touched"""
        return self.before.after(self.state)
