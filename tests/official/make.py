"""Writes transactions for `official`, and what Ethereum's own specification says that they do. For the format see
`lines.py`.

    python make.py OUT FIXTURES [FILTER]
    python make.py --random OUT COUNT SEED

The first takes Ethereum's official state tests for the Osaka fork. FIXTURES is the folder `state_tests` (or one within
it) of `fixtures_develop.tar.gz`, release v5.4.0, of https://github.com/ethereum/execution-spec-tests. Only the tests
with FILTER in their names are taken, if it is given. The second invents COUNT blocks, with a few transactions each.
Either way, the lines go into the folder OUT, spread over as many files as there are cores.

Both run the Osaka fork of https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with
its dependencies installed. It sees nothing but what a line says. For the official tests its answer is compared with the
fixture: so the lines hold all that matters. The answer in a line is always that of the specification. It has also the
gas used, the output, the logs (a fixture has only their hash), and the accounts and slots that were touched and that
the fixture doesn't list, since they are empty.
"""

import json
import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

from ethereum.crypto.hash import keccak256
from ethereum.exceptions import InvalidSignatureError
from ethereum.forks.osaka.transactions import (
    BlobTransaction,
    LegacyTransaction,
    SetCodeTransaction,
    chain_id,
    decode_transaction,
    recover_sender,
)
from ethereum.forks.osaka.vm.eoa_delegation import recover_authority
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import DecodingError
from ethereum_types.bytes import Bytes

# `lines` changes how the specification recovers signers, so the names above have to come first.
import lines
from lines import Transaction, number, whole

FORK = "Osaka"

# These fixtures still follow EIP-7610, by which no contract can be created where there is storage. The specification
# has dropped that rule: https://github.com/ethereum/execution-specs/pull/3508. The lines have what it says now.
DROPPED = ("eip7610_create_collision", "create2collisionStorageParis", "dynamicAccountOverwriteEmpty_Paris")


# ---- Official tests


def accounts(state):
    """The nonce, balance, code and storage of each account that a fixture lists"""
    found = {}
    for name, account in state.items():
        slots = {number(key): number(value) for key, value in account["storage"].items()}
        code = bytes.fromhex(account["code"][2:])
        found[number(name)] = (number(account["nonce"]), number(account["balance"]), code, slots)
    return found


def authority(authorization):
    try:
        return whole(recover_authority(authorization))
    except InvalidSignatureError:
        return None


def decode(encoded, sender):
    """The transaction. Blobs and authorizations without a `to` can't be decoded, but `execute` can get such a
    transaction, so it is decoded with another `to`. Then only the fixture knows the sender."""
    is_odd = False
    try:
        tx = rlp.decode_to(LegacyTransaction, encoded) if encoded[0] >= 0xC0 else decode_transaction(Bytes(encoded))
    except DecodingError:
        fields = list(rlp.decode(encoded[1:]))
        if encoded[0] not in (3, 4) or fields[5] != b"":
            raise
        fields[5] = lines.address(0)
        is_odd = True
        tx = decode_transaction(Bytes(encoded[:1] + rlp.encode(fields)))
    chain = chain_id(tx)
    fees = [tx.max_fee_per_gas, tx.max_priority_fee_per_gas] if hasattr(tx, "max_fee_per_gas") else [tx.gas_price] * 2
    # The program's types have no room for more.
    assert int(tx.nonce) < 2**64 and int(tx.gas) < 2**64 and all(int(fee) < 2**256 for fee in fees)
    blobs = authorizations = None
    if isinstance(tx, BlobTransaction):
        blobs = (int(tx.max_fee_per_blob_gas), [whole(it) for it in tx.blob_versioned_hashes])
    if isinstance(tx, SetCodeTransaction):
        authorizations = [
            (int(it.chain_id), whole(it.address), int(it.nonce), authority(it)) for it in tx.authorizations
        ]
    return Transaction(
        sender=sender if is_odd else whole(recover_sender(tx)),
        nonce=int(tx.nonce),
        gas=int(tx.gas),
        to=None if is_odd or not tx.to else whole(tx.to),
        value=int(tx.value),
        max_fee=int(fees[0]),
        max_tip=int(fees[1]),
        chain=None if chain is None else int(chain),
        input=bytes(tx.data),
        access=[(whole(it.account), [whole(key) for key in it.slots]) for it in getattr(tx, "access_list", ())],
        blobs=blobs,
        authorizations=authorizations,
    )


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
    env, sender = test["env"], number(test["transaction"]["sender"])
    tx = decode(bytes.fromhex(entry["txbytes"][2:]), sender)
    fields = ["Number", "Timestamp", "Coinbase", "GasLimit", "BaseFee", "Random", "ExcessBlobGas"]
    values = [number(env["current" + field]) for field in fields]
    block = lines.show_block(*values, number(test["config"]["chainid"]))
    hashes, before = lines.show_hashes(values[0]), lines.show_accounts(accounts(test["pre"]))
    wanted = accounts(entry["state"])
    replay = lines.Replay(block, hashes, before, values[-1])
    result, logs = replay.run(tx.show())
    after = replay.after()

    wrong = []
    if tx.sender != sender:
        wrong.append("sender")
    if (result == "invalid") != ("expectException" in entry):
        wrong.append(result)
    if clean(after) != clean(wanted):
        wrong.append("state")
    if keccak256(rlp.encode(logs)) != bytes.fromhex(entry["logs"][2:]):
        wrong.append("logs")
    seen = {place: after.get(place, (0, 0, b"", {})) for place in {*after, *wanted}}
    line = [block, hashes if replay.asks_for_hash else "-", *tx.show(), result, lines.show_logs(logs), before]
    return " ".join([*line, lines.show_accounts(seen), name.replace(" ", "_")]), wrong


def convert_file(task):
    """The name of each case in a file, its line, and what is wrong with it"""
    path, only = task
    found = []
    for name, test in json.loads(path.read_text()).items():
        entries = test["post"].get(FORK, [])
        for i, entry in enumerate(entries):
            full = name if len(entries) == 1 else f"{name}#{i}"
            if only in full:
                try:
                    found.append((full, *convert(full, test, entry)))
                except Exception as error:
                    found.append((full, None, [repr(error)]))
    return found


# ---- Both


def deep(work):
    """Runs a function in a thread with room for 1024 calls within each other."""
    with ThreadPoolExecutor(1) as thread:
        return thread.submit(work).result()


def official_part(task):
    return deep(lambda: convert_file(task))


def random_part(task):
    import invent

    return deep(lambda: invent.blocks(*task))


def write(out, texts):
    """Spreads texts of whole lines over as many files as there are cores."""
    files = os.cpu_count() or 1
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.txt"):
        old.unlink()
    for i in range(files):
        (out / f"{i:02}.txt").write_text("".join(texts[i::files]))
    return files


def official(out, fixtures, only=""):
    paths = sorted(Path(fixtures).glob("**/*.json"), key=lambda path: -path.stat().st_size)
    with Pool() as pool:
        found = pool.imap_unordered(official_part, [(path, only) for path in paths])
        cases = sorted(case for some in found for case in some)
    texts = [line + "\n" for _, line, _ in cases if line]
    print(f"{len(texts)} cases in {write(out, texts)} files")
    differ = [(name, what) for name, _, what in cases if what]
    wrong = [it for it in differ if it[1] != ["state"] or not any(part in it[0] for part in DROPPED)]
    for name, what in wrong[:20]:
        print(f"{name}: {', '.join(what)}")
    print(f"The specification differs from {len(wrong)} fixtures, and from {len(differ) - len(wrong)} by EIP-7610")
    if wrong:
        sys.exit(1)


def invented(out, count, seed):
    parts = [(seed, first, min(first + 100, count)) for first in range(0, count, 100)]
    texts, seen = [], Counter()
    with Pool() as pool:
        for some, counts in pool.imap(random_part, parts):
            texts += some
            seen += counts
    files = write(out, texts)
    total = seen.pop("transactions")
    print(f"{count} blocks with {total} transactions in {files} files. Share of the transactions, in percent:")
    for what, n in sorted(seen.items()):
        print(f"  {100 * n / total:7.3f}  {what} ({n})")


if __name__ == "__main__":
    sys.setrecursionlimit(50_000)
    threading.stack_size(512 * 2**20)
    if sys.argv[1] == "--random":
        invented(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
    else:
        official(Path(sys.argv[1]), *sys.argv[2:])
