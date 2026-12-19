"""Turns Ethereum's official state tests for the Osaka fork into lines that `official` reads without a JSON library.

    python make.py OUT FIXTURES [FILTER]

FIXTURES is the folder `state_tests` (or one within it) of `fixtures_develop.tar.gz`, release v5.4.0, of
https://github.com/ethereum/execution-spec-tests. Only the tests with FILTER in their names are taken, if it is given.
The lines go into the folder OUT, spread over as many files as there are cores.

It decodes the transactions with the Osaka fork of https://github.com/ethereum/execution-specs, whose `src` folder has
to be on PYTHONPATH, with its dependencies installed. Then it runs that specification on each line, with nothing but
what the line says, and compares the end with the fixture: so the lines hold all that matters. The end in a line is what
this run gives: it has also the gas used, the logs (a fixture has only their hash), and the accounts and slots that were
touched and that the fixture doesn't list, since they are empty.

The fields of a line are separated by spaces, numbers are hexadecimal, and `-` is nothing:

    block          NUMBER,TIMESTAMP,COINBASE,GAS_LIMIT,BASE_FEE,PREV_RANDAO,BLOB_BASE_FEE,CHAIN_ID
    hashes         the last 256 blocks' hashes, if a contract asks for one: NUMBER=HASH,..
    transaction    SENDER,NONCE,GAS,TO,VALUE,MAX_FEE,MAX_TIP,CHAIN_ID
    input
    access list    ADDRESS:KEY,KEY,..;..
    blobs          MAX_FEE:HASH,HASH,..
    authorizations CHAIN_ID:ADDRESS:NONCE:AUTHORITY;..
    result         invalid, or ok or fails with the gas used, as in ok:5208
    logs           ADDRESS:TOPIC,TOPIC,..:BYTES;..
    before         ADDRESS:NONCE:BALANCE:CODE:KEY=VALUE,..;..
    after          the same for all accounts and slots that are there before or after, or were touched
    name
"""

import json
import os
import sys
import threading
from multiprocessing import Pool
from pathlib import Path

from ethereum.crypto.hash import Hash32, keccak256
from ethereum.exceptions import InvalidSignatureError, InvalidTransaction
from ethereum.forks.osaka import fork
from ethereum.forks.osaka.fork_types import Authorization
from ethereum.forks.osaka.state_tracker import BlockState
from ethereum.forks.osaka.transactions import (
    Access,
    BlobTransaction,
    FeeMarketTransaction,
    LegacyTransaction,
    SetCodeTransaction,
    chain_id,
    decode_transaction,
    recover_sender,
)
from ethereum.forks.osaka.vm import BlockEnvironment, BlockOutput, eoa_delegation
from ethereum.forks.osaka.vm.eoa_delegation import recover_authority
from ethereum.forks.osaka.vm.gas import calculate_blob_gas_price
from ethereum.forks.osaka.vm.instructions import Ops, op_implementation
from ethereum.state import Account
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import DecodingError
from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32
from ethereum_types.numeric import U8, U64, U256, Uint

FORK = "Osaka"

# These fixtures still follow EIP-7610, by which no contract can be created where there is storage. The specification
# has dropped that rule: https://github.com/ethereum/execution-specs/pull/3508. The lines have what it says now.
DROPPED = ("eip7610_create_collision", "create2collisionStorageParis", "dynamicAccountOverwriteEmpty_Paris")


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


# ---- From JSON to a line


def accounts(state):
    """The nonce, balance, code and storage of each account that a fixture lists"""
    found = {}
    for name, account in state.items():
        slots = {number(key): number(value) for key, value in account["storage"].items()}
        code = bytes.fromhex(account["code"][2:])
        found[number(name)] = (number(account["nonce"]), number(account["balance"]), code, slots)
    return found


def show_accounts(state):
    shown = []
    for name, (nonce, balance, code, slots) in state.items():
        values = ",".join(f"{key:x}={value:x}" for key, value in slots.items())
        shown.append(f"{name:x}:{nonce:x}:{balance:x}:{hexes(code)}:{values}")
    return ";".join(shown) or "-"


def authority(authorization):
    try:
        return f"{whole(recover_authority(authorization)):x}"
    except InvalidSignatureError:
        return "-"


def decode(encoded, sender):
    """The transaction and its sender. Blobs and authorizations without a `to` can't be decoded, but `execute` can get
    such a transaction, so it is decoded with another `to`. Then only the fixture knows the sender."""
    if encoded[0] >= 0xC0:
        tx = rlp.decode_to(LegacyTransaction, encoded)
        return tx, tx.to, whole(recover_sender(tx))
    try:
        tx = decode_transaction(Bytes(encoded))
        return tx, tx.to, whole(recover_sender(tx))
    except DecodingError:
        fields = list(rlp.decode(encoded[1:]))
        if encoded[0] not in (3, 4) or fields[5] != b"":
            raise
        fields[5] = address(0)
        return decode_transaction(Bytes(encoded[:1] + rlp.encode(fields))), Bytes0(b""), sender


def show_transaction(tx, to, sender):
    """The fields from `transaction` to `authorizations`"""
    chain = chain_id(tx)
    fees = [tx.max_fee_per_gas, tx.max_priority_fee_per_gas] if hasattr(tx, "max_fee_per_gas") else [tx.gas_price] * 2
    # The program's types have no room for more.
    assert int(tx.nonce) < 2**64 and int(tx.gas) < 2**64 and all(int(fee) < 2**256 for fee in fees)
    fields = [sender, tx.nonce, tx.gas, whole(to) if to else None, tx.value, *fees, chain]
    access = []
    for it in getattr(tx, "access_list", ()):
        access.append(f"{whole(it.account):x}:" + ",".join(f"{whole(key):x}" for key in it.slots))
    blobs = authorizations = "-"
    if isinstance(tx, BlobTransaction):
        blobs = f"{int(tx.max_fee_per_blob_gas):x}:" + ",".join(f"{whole(it):x}" for it in tx.blob_versioned_hashes)
    if isinstance(tx, SetCodeTransaction):
        authorizations = "".join(
            f"{int(it.chain_id):x}:{whole(it.address):x}:{int(it.nonce):x}:{authority(it)};" for it in tx.authorizations
        ) or ";"
    return [
        ",".join("-" if field is None else f"{int(field):x}" for field in fields),
        hexes(tx.data),
        ";".join(access) or "-",
        blobs,
        authorizations,
    ]


def show_block(env, chain):
    fields = ["Number", "Timestamp", "Coinbase", "GasLimit", "BaseFee", "Random"]
    fee = calculate_blob_gas_price(U64(number(env["currentExcessBlobGas"])))
    return ",".join(f"{n:x}" for n in [*[number(env["current" + field]) for field in fields], int(fee), chain])


def earlier(block):
    """The hashes that the state tests give to the blocks before this one: those of their numbers in decimal"""
    return {n: whole(keccak256(str(n).encode())) for n in range(max(block - 256, 0), block)}


# ---- The specification, run on a line


def split(text, by):
    return [] if text == "-" else [part for part in text.split(by) if part]


class Before:
    """The state before the transaction. It notes what is asked for."""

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
        return dict(sorted(found.items()))


class Run:
    """What the changed parts of the specification see of the run at hand"""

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
    sender, nonce, gas, to, value, max_fee, max_tip, own_chain = fields[0].split(",")
    Run.sender = address(number(sender))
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


def replay(block, hashes, *transaction, before, excess):
    """The result, the logs and the state afterwards. `excess` gives the blob base fee, and nothing else."""
    n, time, coinbase, gas_limit, base_fee, randao, blob_fee, chain = [number(it) for it in block.split(",")]
    assert calculate_blob_gas_price(excess) == blob_fee
    state = BlockState(pre_state=before)
    Run.state, Run.asks_for_hash = before, False
    env = BlockEnvironment(
        chain_id=U64(chain),
        state=state,
        block_gas_limit=Uint(gas_limit),
        block_hashes=[Hash32(word(number(it.split("=")[1]))) for it in split(hashes, ",")],
        coinbase=address(coinbase),
        number=Uint(n),
        base_fee_per_gas=Uint(base_fee),
        time=U256(time),
        prev_randao=word(randao),
        excess_blob_gas=excess,
        parent_beacon_block_root=Hash32(word(0)),
    )
    output = BlockOutput()
    try:
        fork.process_transaction(env, output, read_transaction(transaction, chain), Uint(0))
    except InvalidTransaction:
        return "invalid", (), before.after(BlockState(pre_state=before))
    how = "ok" if Run.output.error is None else "fails"
    return f"{how}:{int(output.block_gas_used):x}", output.block_logs, before.after(state)


# ---- Both together


def clean(state):
    """The state without zeros and empty accounts, which are the same as none"""
    found = {}
    for name, (nonce, balance, code, slots) in state.items():
        account = (nonce, balance, code, {key: value for key, value in slots.items() if value})
        if any(account):
            found[name] = account
    return found


def convert(name, test, entry):
    """The line of a case, and what is wrong with it"""
    tx, to, sender = decode(bytes.fromhex(entry["txbytes"][2:]), number(test["transaction"]["sender"]))
    chain = number(test["config"]["chainid"])
    before, wanted = accounts(test["pre"]), accounts(entry["state"])
    block, transaction = show_block(test["env"], chain), show_transaction(tx, to, sender)
    hashes = ",".join(f"{n:x}={it:x}" for n, it in earlier(number(test["env"]["currentNumber"])).items()) or "-"
    state = Before(show_accounts(before))
    excess = U64(number(test["env"]["currentExcessBlobGas"]))
    result, logs, after = replay(block, hashes, *transaction, before=state, excess=excess)

    wrong = []
    if sender != number(test["transaction"]["sender"]):
        wrong.append("sender")
    if (result == "invalid") != ("expectException" in entry):
        wrong.append(result)
    if clean(after) != clean(wanted):
        wrong.append("state")
    if keccak256(rlp.encode(logs)) != bytes.fromhex(entry["logs"][2:]):
        wrong.append("logs")
    shown = ";".join(
        f"{whole(log.address):x}:{','.join(f'{whole(it):x}' for it in log.topics)}:{hexes(log.data)}" for log in logs
    )
    seen = {place: after.get(place, (0, 0, b"", {})) for place in {*after, *wanted}}
    line = [block, hashes if Run.asks_for_hash else "-", *transaction, result, shown or "-", show_accounts(before)]
    return " ".join([*line, show_accounts(dict(sorted(seen.items()))), name.replace(" ", "_")]), wrong


def convert_file(task):
    """The lines of a file, in a thread with room for 1024 calls within each other"""
    path, only = task
    found = []

    def work():
        for name, test in json.loads(path.read_text()).items():
            entries = test["post"].get(FORK, [])
            for i, entry in enumerate(entries):
                full = name if len(entries) == 1 else f"{name}#{i}"
                if only in full:
                    try:
                        found.append((full, *convert(full, test, entry)))
                    except Exception as error:
                        found.append((full, None, [repr(error)]))

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    return found


def main():
    out, fixtures = Path(sys.argv[1]), Path(sys.argv[2])
    only = sys.argv[3] if len(sys.argv) > 3 else ""
    sys.setrecursionlimit(50_000)
    threading.stack_size(512 * 2**20)
    paths = sorted(fixtures.glob("**/*.json"), key=lambda path: -path.stat().st_size)
    files = os.cpu_count() or 1
    with Pool(files) as pool:
        found = pool.imap_unordered(convert_file, [(path, only) for path in paths])
        cases = sorted(case for some in found for case in some)
    lines = [line for _, line, _ in cases if line]
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.txt"):
        old.unlink()
    for i in range(files):
        (out / f"{i:02}.txt").write_text("".join(line + "\n" for line in lines[i::files]))
    differ = [(name, what) for name, _, what in cases if what]
    wrong = [it for it in differ if it[1] != ["state"] or not any(part in it[0] for part in DROPPED)]
    for name, what in wrong[:20]:
        print(f"{name}: {', '.join(what)}")
    print(f"{len(lines)} cases in {files} files")
    print(f"The specification differs from {len(wrong)} fixtures, and from {len(differ) - len(wrong)} by EIP-7610")
    if wrong:
        sys.exit(1)


if __name__ == "__main__":
    main()
