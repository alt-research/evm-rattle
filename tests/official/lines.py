"""The lines that `official` reads, and Ethereum's own specification, run on them.

The fields of a line are separated by spaces, numbers are hexadecimal, and `-` is nothing. A line has one transaction:

    block          NUMBER,TIMESTAMP,COINBASE,GAS_LIMIT,BASE_FEE,PREV_RANDAO,BLOB_BASE_FEE,CHAIN_ID,MOST_BLOBS
                   with ,SLOT_NUMBER in Amsterdam, and only there
                   or `+` if this is the next transaction of the same block, in the world that the line above leaves
    hashes         the last 256 blocks' hashes, if a contract asks for one: NUMBER=HASH,..
    transaction    SENDER,NONCE,GAS,TO,VALUE,MAX_FEE,MAX_TIP,CHAIN_ID
    input
    access list    ADDRESS:KEY,KEY,..;..
    blobs          MAX_FEE:HASH,HASH,..
    authorizations CHAIN_ID:ADDRESS:NONCE:AUTHORITY;..
    result         invalid, or ok or fails with the gas used and the output, as in ok:5208:-
                   In Amsterdam with what counts as work and as new state in the block: ok:5208,5208,0:-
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
    header         the type of each transaction as a digit, and what the block's header names: the root of the
                   receipts, the filter of all logs, and the root of the state after the block:
                   TYPES:RECEIPTS_ROOT:BLOOM:STATE_ROOT
    requests       what the contracts of EIP-7002 and EIP-7251 give at the end: BYTES:BYTES
                   in Amsterdam also the two of EIP-8282
    accesses       in Amsterdam the block's access list: ADDRESS:READS:WRITES:BALANCES:NONCES:CODES;.. with
                   READS as KEY,KEY,.. and WRITES as KEY=INDEX=VALUE=INDEX=VALUE..,.. and the others as INDEX=VALUE,..
    before         as above
    after          as above, and nothing if the block is invalid
    name

or a whole block as it is sent:

    @
    rules          FORK:SCHEDULE:CHAIN_ID:PARENT with `o` for Osaka and `a` for Amsterdam, 0, 1 or 2 for the blobs of
                   Osaka, BPO1 or BPO2, which are also Amsterdam's, and 1 if the header before is one of Amsterdam
    parent         the bytes of the header before
    hashes         as above, and all that there are
    bytes          the block
    valid          `valid:` and the hash of the block's header, or `invalid`
    before         as above
    name

or the block after the one of the line before, which is applied to what that one has left, under the same rules:

    >
    bytes          the block
    valid          as above
    name

For blocks from a node, the output in each receipt, the field `requests` and the root of the state are `?`, which agrees
with everything: such a line has only the accounts that the block touches.
"""

import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib import import_module

from ethereum.crypto.hash import Hash32, keccak256
from ethereum.exceptions import InvalidBlock, InvalidSignatureError, InvalidTransaction
from ethereum.merkle_patricia_trie import root
from ethereum.state_mpt import State, set_account, set_storage, state_root, store_code
from ethereum.state import Account
from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32
from ethereum_types.numeric import U8, U64, U256, Uint

# The fork whose specification runs. `make.py` sets it before it loads this.
FORK = os.environ.get("EVM_FORK", "osaka")
IS_AMSTERDAM = FORK == "amsterdam"


def part(name, fork=FORK):
    """A module of a fork's specification"""
    return import_module(f"ethereum.forks.{fork}.{name}")


fork, vm, eoa_delegation, instructions = map(part, ("fork", "vm", "vm.eoa_delegation", "vm.instructions"))
Authorization, BlockState = part("fork_types").Authorization, part("state_tracker").BlockState
GasCosts, Ops, op_implementation = part("vm.gas").GasCosts, instructions.Ops, instructions.op_implementation
its_types = part("transactions")
Access, BlobTransaction, SetCodeTransaction = its_types.Access, its_types.BlobTransaction, its_types.SetCodeTransaction

# BPO1 and BPO2 are Osaka with other numbers for blobs. For how many fit in a block: the number by which the blob base
# fee grows
FRACTIONS = {
    int(it.BLOB_SCHEDULE_MAX): it.BLOB_BASE_FEE_UPDATE_FRACTION
    for it in (part("vm.gas", name).GasCosts for name in ([FORK] if IS_AMSTERDAM else [FORK, "bpo1", "bpo2"]))
}
# What runs a transaction's message
MESSAGE = "process_top_level" if IS_AMSTERDAM else "process_message_call"


def use_blobs(most):
    """Makes the specification follow the fork in which so many blobs fit in a block."""
    GasCosts.BLOB_BASE_FEE_UPDATE_FRACTION = FRACTIONS[most]
    if not IS_AMSTERDAM:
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


def show_name(name):
    """A name as one field, whatever a fixture has put into it: spaces, line ends and control characters become `_`"""
    return "".join(it if it.isprintable() and it != " " else "_" for it in name) or "_"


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
    return int(part("vm.gas").calculate_blob_gas_price(U64(excess_blob_gas)))


def show_block(n, time, coinbase, gas_limit, base_fee, randao, excess_blob_gas, chain, most_blobs, slot_number=0):
    fee = blob_base_fee(excess_blob_gas, most_blobs)
    shown = [n, time, coinbase, gas_limit, base_fee, randao, fee, chain, most_blobs]
    return ",".join(f"{it:x}" for it in [*shown, *([slot_number] if IS_AMSTERDAM else [])])


def show_hashes(block):
    """The hashes that the state tests give to the blocks before this one: those of their numbers in decimal"""
    earlier = range(max(block - 256, 0), block)
    return ",".join(f"{n:x}={whole(keccak256(str(n).encode())):x}" for n in earlier) or "-"


def show_logs(logs):
    return ";".join(
        f"{whole(log.address):x}:{','.join(f'{whole(it):x}' for it in log.topics)}:{hexes(log.data)}" for log in logs
    ) or "-"


def show_accesses(accesses):
    """A block's access list"""
    shown = []
    for it in accesses:
        reads = [f"{int(key):x}" for key in it.storage_reads]
        writes = []
        for slot in it.storage_changes:
            changes = [f"={int(to.block_access_index):x}={int(to.new_value):x}" for to in slot.changes]
            writes.append(f"{int(slot.slot):x}" + "".join(changes))
        balances = [f"{int(to.block_access_index):x}={int(to.post_balance):x}" for to in it.balance_changes]
        nonces = [f"{int(to.block_access_index):x}={int(to.new_nonce):x}" for to in it.nonce_changes]
        codes = [f"{int(to.block_access_index):x}={hexes(to.new_code)}" for to in it.code_changes]
        parts = [",".join(part) for part in (reads, writes, balances, nonces, codes)]
        shown.append(":".join([f"{whole(it.address):x}", *parts]))
    return ";".join(shown) or "-"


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


def clean(state):
    """The state without zeros and empty accounts, which are the same as none"""
    found = {}
    for name, (nonce, balance, code, slots) in state.items():
        account = (nonce, balance, code, {key: value for key, value in slots.items() if value})
        if any(account):
            found[name] = account
    return found


def trie(state):
    """The state as the specification keeps it, so that it has a root"""
    found = State()
    for name, (nonce, balance, code, slots) in state.items():
        code_hash = store_code(found, Bytes(code))
        set_account(found, address(name), Account(nonce=Uint(nonce), balance=U256(balance), code_hash=code_hash))
        for key, value in slots.items():
            set_storage(found, address(name), word(key), U256(value))
    return found


def kind(tx):
    """The type of a transaction, which is 0 for a legacy one"""
    encoded = part("transactions").encode_transaction(tx)
    return encoded[0] if isinstance(encoded, bytes) else 0


def gas_used(output):
    """What the transactions so far have used: in Amsterdam what they pay for, and what counts in the block"""
    if IS_AMSTERDAM:
        return [int(output.cumulative_gas_used), int(output.block_gas_used), int(output.block_state_gas_used)]
    return [int(output.block_gas_used)]


def keep_receipt(env, output, tx, index):
    before, logs = gas_used(output), len(output.block_logs)
    run_transaction(env, output, tx, index)
    how = "ok" if Run.output.error is None else "fails"
    gas = ",".join(f"{now - was:x}" for was, now in zip(before, gas_used(output), strict=True))
    result = f"{how}:{gas}:{hexes(Run.output.return_data)}"
    Run.receipts.append((result, output.block_logs[logs:]))


def sign(authorization):
    """Finds the authority that the line names, which `read_transaction` puts where the signature is."""
    if authorization.s == 0:
        raise InvalidSignatureError
    return address(int(authorization.r))


def keep_output(*what):
    Run.output = run_message(*what)
    return Run.output


def noting_slot(evm):
    """SSTORE, which doesn't ask for the state before if the contract is new"""
    if evm.stack:
        Run.state.touched.setdefault(getattr(evm, "message", evm).current_target, set()).add(word(int(evm.stack[-1])))
    store(evm)


def noting_hash(evm):
    Run.asks_for_hash = True
    block_hash(evm)


run_message, run_transaction = getattr(fork, MESSAGE), fork.process_transaction
recover_sender, recover_authority = fork.recover_sender, eoa_delegation.recover_authority
store, block_hash = op_implementation[Ops.SSTORE], op_implementation[Ops.BLOCKHASH]


def change():
    """Makes the specification take signers from where `read_transaction` puts them, and note what it does."""
    fork.recover_sender = lambda tx: address(int(tx.r))
    setattr(fork, MESSAGE, keep_output)
    fork.process_transaction = keep_receipt
    eoa_delegation.recover_authority = sign
    op_implementation[Ops.SSTORE], op_implementation[Ops.BLOCKHASH] = noting_slot, noting_hash


@contextmanager
def unchanged():
    """Within this, the specification is as it was written."""
    use_blobs(min(FRACTIONS))
    fork.recover_sender, eoa_delegation.recover_authority = recover_sender, recover_authority
    setattr(fork, MESSAGE, run_message)
    fork.process_transaction = run_transaction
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
    return its_types.FeeMarketTransaction(**common)


class Replay:
    """A block that the specification runs with nothing but what the lines say: one transaction after the other, or as
    a whole. `excess_blob_gas` is what the blob base fee comes from."""

    def __init__(self, block, hashes, before, excess_blob_gas, roots="0,0"):
        parent, beacon = [Hash32(word(number(it))) for it in roots.split(",")]
        numbers = map(number, block.split(","))
        n, time, coinbase, gas_limit, base_fee, randao, blob_fee, self.chain, blobs, *slot = numbers
        assert blob_base_fee(excess_blob_gas, blobs) == blob_fee
        self.before = Before(before)
        self.state = BlockState(pre_state=self.before)
        more = {}
        if IS_AMSTERDAM:
            builder = part("block_access_lists").BlockAccessListBuilder()
            more = dict(block_access_list_builder=builder, slot_number=U64(*slot))
        self.env = vm.BlockEnvironment(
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
            **more,
        )
        self.output = vm.BlockOutput()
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
        """The fields from `receipts` to `accesses` of a block, from its transactions and withdrawals. The header's part
        is what the specification computes."""
        Run.state, Run.asks_for_hash, Run.receipts = self.before, False, []
        given = []
        for item in split(withdrawals, ";"):
            place, amount = item.split(":")
            given.append(part("blocks").Withdrawal(U64(0), U64(0), address(number(place)), U64(number(amount))))
        decoded = tuple(read_transaction(it.split("/"), self.chain) for it in split(transactions, "|"))
        try:
            self.output = fork.apply_body(self.env, decoded, tuple(given))
        except (InvalidBlock, InvalidTransaction) as error:
            self.error = error
            return ["invalid", "-", "-", "-", "-"]
        finally:
            self.asks_for_hash = Run.asks_for_hash
        # Each request starts with its type.
        requests = {request[0]: hexes(request[1:]) for request in self.output.requests}
        return [
            ";".join(result for result, _ in Run.receipts) or "-",
            "|".join(show_logs(logs) for _, logs in Run.receipts) or "-",
            ":".join([
                "".join(str(kind(tx)) for tx in decoded),
                root(self.output.receipts_trie).hex(),
                part("bloom").logs_bloom(self.output.block_logs).hex(),
                state_root(trie(clean(self.after()))).hex(),
            ]),
            ":".join(requests.get(kind, "-") for kind in ((1, 2, 3, 4) if IS_AMSTERDAM else (1, 2))),
            show_accesses(self.output.block_access_list) if IS_AMSTERDAM else "-",
        ]

    def after(self):
        """The state now: the nonce, balance, code and storage of each account that was there or was touched"""
        return self.before.after(self.state)
