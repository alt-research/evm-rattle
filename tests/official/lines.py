"""The lines that `official` reads, and Ethereum's own specification, run on them.

The fields of a line are separated by spaces, numbers are hexadecimal, and `-` is nothing:

    block          NUMBER,TIMESTAMP,COINBASE,GAS_LIMIT,BASE_FEE,PREV_RANDAO,BLOB_BASE_FEE,CHAIN_ID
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
"""

from dataclasses import dataclass, field

from ethereum.crypto.hash import Hash32, keccak256
from ethereum.exceptions import InvalidSignatureError, InvalidTransaction
from ethereum.forks.osaka import fork
from ethereum.forks.osaka.fork_types import Authorization
from ethereum.forks.osaka.state_tracker import BlockState
from ethereum.forks.osaka.transactions import Access, BlobTransaction, FeeMarketTransaction, SetCodeTransaction
from ethereum.forks.osaka.vm import BlockEnvironment, BlockOutput, eoa_delegation
from ethereum.forks.osaka.vm.gas import calculate_blob_gas_price
from ethereum.forks.osaka.vm.instructions import Ops, op_implementation
from ethereum.state import Account
from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32
from ethereum_types.numeric import U8, U64, U256, Uint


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


def show_block(n, time, coinbase, gas_limit, base_fee, randao, excess_blob_gas, chain):
    fee = int(calculate_blob_gas_price(U64(excess_blob_gas)))
    return ",".join(f"{it:x}" for it in [n, time, coinbase, gas_limit, base_fee, randao, fee, chain])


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
    """What the changed parts of the specification see of the transaction at hand"""

    sender = state = output = None
    asks_for_hash = False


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


run_message = fork.process_message_call
store, block_hash = op_implementation[Ops.SSTORE], op_implementation[Ops.BLOCKHASH]
fork.recover_sender = lambda tx: Run.sender
fork.process_message_call = keep_output
eoa_delegation.recover_authority = sign
op_implementation[Ops.SSTORE], op_implementation[Ops.BLOCKHASH] = noting_slot, noting_hash


def read_transaction(fields, chain):
    """The transaction of a line. One with a single gas price works like one whose two fees are that price."""
    _, nonce, gas, to, value, max_fee, max_tip, own_chain = fields[0].split(",")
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
        r=U256(0),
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
    """A block in which the specification runs one transaction after the other, with nothing but what the lines say.
    `excess_blob_gas` is what the blob base fee comes from."""

    def __init__(self, block, hashes, before, excess_blob_gas):
        n, time, coinbase, gas_limit, base_fee, randao, blob_fee, self.chain = [number(it) for it in block.split(",")]
        assert int(calculate_blob_gas_price(U64(excess_blob_gas))) == blob_fee
        self.before = Before(before)
        self.state = BlockState(pre_state=self.before)
        self.env = BlockEnvironment(
            chain_id=U64(self.chain),
            state=self.state,
            block_gas_limit=Uint(gas_limit),
            block_hashes=[Hash32(word(number(it.split("=")[1]))) for it in split(hashes, ",")],
            coinbase=address(coinbase),
            number=Uint(n),
            base_fee_per_gas=Uint(base_fee),
            time=U256(time),
            prev_randao=word(randao),
            excess_blob_gas=U64(excess_blob_gas),
            parent_beacon_block_root=Hash32(word(0)),
        )
        self.output = BlockOutput()
        self.asks_for_hash = False
        self.count = 0
        # Why the last transaction is invalid, if it is
        self.error = None

    def run(self, fields):
        """The result and the logs of the next transaction, from its five fields"""
        Run.sender, Run.state, Run.asks_for_hash = address(number(fields[0].split(",")[0])), self.before, False
        gas, logs, self.error = self.output.block_gas_used, len(self.output.block_logs), None
        try:
            fork.process_transaction(self.env, self.output, read_transaction(fields, self.chain), Uint(self.count))
        except InvalidTransaction as error:
            self.error = error
            return "invalid", ()
        self.count += 1
        self.asks_for_hash |= Run.asks_for_hash
        how = "ok" if Run.output.error is None else "fails"
        result = f"{how}:{int(self.output.block_gas_used - gas):x}:{hexes(Run.output.return_data)}"
        return result, self.output.block_logs[logs:]

    def after(self):
        """The state now: the nonce, balance, code and storage of each account that was there or was touched"""
        return self.before.after(self.state)
