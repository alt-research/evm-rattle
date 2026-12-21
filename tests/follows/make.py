"""Writes pairs of block headers, and whether Ethereum's own specification lets the second follow the first.

    python make.py OUT COUNT SEED [FIXTURES..]

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. Each line is FORK WAS PARENT HEADER ANSWER KIND. FORK is the header's fork: `osaka`, `bpo1`, `bpo2` or
`amsterdam`. WAS says which fields the parent has: those of `osaka` or those of `amsterdam`. ANSWER is `valid` or
`invalid`, as `validate_header` says, or `error` where it stops with another error, as for a number that doesn't fit.
KIND is `official` or `random`.

Every block of the official tests in the folders FIXTURES is there with the block before it, valid or not, if its fork
is one of the four. Then there are COUNT random pairs for each fork. About half of them are valid, and the others have
one thing wrong, often by one.
"""

import importlib
import json
import random
import sys
from itertools import chain
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

from ethereum.crypto.hash import keccak256
from ethereum.exceptions import InvalidBlock
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import RLPException

FORKS = {name: importlib.import_module(f"ethereum.forks.{name}.fork") for name in "osaka bpo1 bpo2 amsterdam".split()}
HEADERS = {name: importlib.import_module(f"ethereum.forks.{name}.blocks").Header for name in FORKS}
NAMES = (
    "parent_hash ommers_hash coinbase state_root transactions_root receipt_root bloom difficulty number gas_limit "
    "gas_used timestamp extra_data prev_randao nonce base_fee_per_gas withdrawals_root blob_gas_used excess_blob_gas "
    "parent_beacon_block_root requests_hash block_access_list_hash slot_number"
).split()
# `headers` takes no more.
SMALL = {"difficulty": 256, "number": 64, "gas_limit": 64, "gas_used": 64, "timestamp": 64, "base_fee_per_gas": 256}
NO_OMMERS = keccak256(rlp.encode([]))


def shape(fork):
    """Which fields a header of this fork has"""
    return "amsterdam" if fork == "amsterdam" else "osaka"


def read(fork, was, encoded):
    """A header for the checks of a fork. `was` says which fields it has."""
    if was == shape(fork):
        kind = HEADERS[fork]
    else:
        kind = FORKS[fork].PreviousHeader
    header = rlp.decode_to(kind, encoded)
    if any(int(getattr(header, name)) >= 2**bits for name, bits in SMALL.items()):
        raise ValueError("too large for `headers`")
    return header


def answer(fork, was, parent, header):
    """What `validate_header` of this fork says, or nothing if one of the two is no header"""
    try:
        before, after = read(fork, was, parent), read(fork, shape(fork), header)
    except (RLPException, ValueError, TypeError, OverflowError):
        return None
    try:
        if fork == "amsterdam":
            FORKS[fork].validate_header(before, after)
        else:
            FORKS[fork].validate_header(SimpleNamespace(blocks=[SimpleNamespace(header=before)]), after)
    except InvalidBlock:
        return "invalid"
    except Exception:
        return "error"
    return "valid"


# ---- The official tests


def fork_at(network, time):
    """The fork of a block, or nothing if it is before Osaka"""
    if "To" in network:
        before, after = network.removesuffix("AtTime15k").split("To")
        network = after if time >= 15000 else before
    return network.lower() if network.lower() in FORKS else None


def in_file(path):
    """Each block with the last valid block before it: the fork, the parent's fields, both headers, and whether the
    test takes the block for valid"""
    found = set()
    for test in json.loads(path.read_text()).values():
        try:
            head = rlp.encode(rlp.decode(bytes.fromhex(test["genesisRLP"][2:]))[0])
        except (RLPException, IndexError, TypeError, ValueError, KeyError):
            continue
        time = lambda encoded: int.from_bytes(rlp.decode(encoded)[11], "big")
        for block in test.get("blocks", []):
            try:
                header = rlp.encode(rlp.decode(bytes.fromhex(block["rlp"][2:]))[0])
                fork, before = fork_at(test["network"], time(header)), fork_at(test["network"], time(head))
            except (RLPException, IndexError, TypeError, ValueError):
                continue
            is_valid = "expectException" not in block
            if fork is not None:
                found.add((fork, shape(before or "osaka"), head, header, is_valid))
            if is_valid:
                head = header
    return found


# ---- Random ones


def digits(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def near(n, most):
    """A number at or next to this one"""
    return min(max(n + random.choice([-2, -1, 0, 0, 1, 2]), 0), most)


def written(fork, values):
    fields = [values[name] for name in NAMES[: 23 if shape(fork) == "amsterdam" else 21]]
    return rlp.encode([digits(it) if isinstance(it, int) else it for it in fields])


def some_header(fork):
    """A header as a block before could have it, and now and then one with very large numbers"""
    costs = FORKS[fork].GasCosts
    limit = random.choice([5000, 5001, 1023, 1024, 1025, 30_000_000, 36_000_000, random.getrandbits(40), 2**64 - 1])
    limit = random.choice([limit, limit, limit, random.getrandbits(64), random.randrange(3)])
    used = random.choice([0, limit // 2, near(limit // 2, 2**64 - 1), limit, random.randrange(limit + 1)])
    used = random.choice([used, used, used, used, random.getrandbits(64)])
    fee = random.choice([0, 1, 7, 8, 9, 10**9, random.getrandbits(40), random.getrandbits(64)])
    fee = random.choice([fee, fee, fee, fee, 2**256 - 1, 2**255, random.getrandbits(200)])
    target = int(costs.BLOB_TARGET_GAS_PER_BLOCK)
    excess = random.choice([0, near(target, 2**64 - 1), random.getrandbits(27), random.getrandbits(31)])
    # With more, the price takes execution-specs too long.
    excess = random.choice([*[excess] * 12, random.getrandbits(29), random.getrandbits(33)])
    blobs = random.choice([0, 2**17 * random.randrange(22), near(target, 2**64 - 1), random.getrandbits(25)])
    blobs = random.choice([blobs, blobs, blobs, blobs, blobs, 2**64 - 1, random.getrandbits(64)])
    word = lambda: random.randbytes(32)
    return {
        "parent_hash": word(), "ommers_hash": NO_OMMERS, "coinbase": random.randbytes(20), "state_root": word(),
        "transactions_root": word(), "receipt_root": word(), "bloom": bytes(256), "difficulty": 0,
        "number": random.choice([0, 1, random.getrandbits(32), random.getrandbits(32), 2**64 - 2, 2**64 - 1]),
        "gas_limit": limit, "gas_used": used,
        "timestamp": random.choice([0, random.getrandbits(34), random.getrandbits(34), 2**64 - 2, 2**64 - 1]),
        "extra_data": random.randbytes(random.choice([0, 1, 31, 32])), "prev_randao": word(), "nonce": bytes(8),
        "base_fee_per_gas": fee, "withdrawals_root": word(), "blob_gas_used": blobs, "excess_blob_gas": excess,
        "parent_beacon_block_root": word(), "requests_hash": word(), "block_access_list_hash": word(),
        "slot_number": random.getrandbits(32),
    }  # fmt: skip


def child(fork, was, parent):
    """A header that may follow this one, as far as the specification gives the numbers for it"""
    after = some_header(fork)
    encoded = written(was, parent)
    after["parent_hash"] = keccak256(encoded)
    after["number"] = min(parent["number"] + 1, 2**64 - 1)
    after["timestamp"] = min(parent["timestamp"] + random.choice([1, 12, random.getrandbits(20) + 1]), 2**64 - 1)
    most = parent["gas_limit"] // 1024
    limit = random.choice([parent["gas_limit"], parent["gas_limit"] + most - 1, parent["gas_limit"] - most + 1])
    after["gas_limit"] = min(max(limit, 0), 2**64 - 1)
    after["gas_used"] = random.randrange(after["gas_limit"] + 1)
    try:
        before = read(fork, was, encoded)
        after["excess_blob_gas"] = int(FORKS[fork].calculate_excess_blob_gas(before))
        after["base_fee_per_gas"] = int(
            FORKS[fork].calculate_base_fee_per_gas(
                type(before.gas_limit)(after["gas_limit"]), before.gas_limit, before.gas_used, before.base_fee_per_gas
            )
        )
    except Exception:
        pass
    after["base_fee_per_gas"] = min(after["base_fee_per_gas"], 2**256 - 1)
    after["excess_blob_gas"] = min(after["excess_blob_gas"], 2**64 - 1)
    return after


def spoil(parent, after):
    """One thing in the header that may make it invalid"""
    most = parent["gas_limit"] // 1024
    what = random.randrange(13)
    if what == 0:
        after["number"] = random.choice([0, parent["number"], min(parent["number"] + 2, 2**64 - 1)])
    elif what == 1:
        after["excess_blob_gas"] = random.choice([near(after["excess_blob_gas"], 2**64 - 1), random.getrandbits(64)])
    elif what == 2:
        after["gas_used"] = min(after["gas_limit"] + random.choice([0, 1, 1, 2]), 2**64 - 1)
    elif what == 3:
        limit = random.choice([parent["gas_limit"] + most, parent["gas_limit"] - most, 4999, 5000, 5001])
        after["gas_limit"] = min(max(near(limit, 2**64 - 1), 0), 2**64 - 1)
    elif what == 4:
        after["base_fee_per_gas"] = near(after["base_fee_per_gas"], 2**256 - 1)
    elif what == 5:
        after["base_fee_per_gas"] = random.choice([parent["base_fee_per_gas"], 0, random.getrandbits(64)])
    elif what == 6:
        after["timestamp"] = random.choice([parent["timestamp"], max(parent["timestamp"] - 1, 0), 0])
    elif what == 7:
        after["extra_data"] = random.randbytes(random.choice([32, 33, 33, 34, 100]))
    elif what == 8:
        after["difficulty"] = random.choice([1, 2**64, 2**256 - 1])
    elif what == 9:
        after["nonce"] = random.choice([bytes(7) + b"\x01", b"\x80" + bytes(7), random.randbytes(8)])
    elif what == 10:
        after["ommers_hash"] = random.choice([bytes(32), random.randbytes(32), NO_OMMERS[:-1] + b"\x00"])
    elif what == 11:
        at = random.randrange(32)
        flipped = after["parent_hash"][at] ^ (1 << random.randrange(8))
        after["parent_hash"] = after["parent_hash"][:at] + bytes([flipped]) + after["parent_hash"][at + 1 :]
    else:
        after["gas_used"] = after["gas_limit"]


def pair(fork):
    was = random.choice([shape(fork), shape(fork), "osaka"])
    parent = some_header(was)
    after = child(fork, was, parent)
    if random.random() < 0.5:
        spoil(parent, after)
    return fork, was, written(was, parent), written(fork, after)


def judged(cases):
    """Each case with its answer, without those where one of the two is no header"""
    shown = [(*it, answer(*it[:4])) for it in cases]
    return [it for it in shown if it[-1] is not None]


def invented(group):
    """A group of random pairs with their answers. They depend on the group's seed alone, and not on which process makes
    them."""
    seed, fork, at, count = group
    random.seed(f"{seed} {fork} {at}")
    return judged([(*pair(fork), "random", None) for _ in range(count)])


GROUP = 500

if __name__ == "__main__":
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(path for folder in sys.argv[4:] for path in Path(folder).rglob("*.json"))
    files = [path for path in files if ".meta" not in path.parts]
    official = set()
    seen = {"official": 0, "random": 0, "valid": 0, "invalid": 0, "error": 0}
    refused = 0
    with Pool() as pool, open(out, "w") as file:
        for found in pool.imap_unordered(in_file, files, 16):
            official |= found
        cases = [(*it[:4], "official", it[4]) for it in sorted(official)]
        cases = [cases[at : at + GROUP] for at in range(0, len(cases), GROUP)]
        groups = [(seed, fork, at, min(GROUP, count - at)) for fork in FORKS for at in range(0, count, GROUP)]
        answers = chain(pool.imap(judged, cases), pool.imap(invented, groups))
        for fork, was, parent, header, kind, is_valid, shown in chain.from_iterable(answers):
            seen[kind] += 1
            seen[shown] += 1
            # A block that a test takes for valid has a valid header.
            refused += is_valid is True and shown != "valid"
            print(fork, was, parent.hex(), header.hex(), shown, kind, file=file)
    print(f"{seen['official']} pairs of official headers, and {seen['random']} random ones")
    print(f"{seen['valid']} valid, {seen['invalid']} invalid, and {seen['error']} where execution-specs stops")
    print(f"execution-specs refuses the header of {refused} blocks that a test takes for valid")
