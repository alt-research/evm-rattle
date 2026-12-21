"""Writes block headers, and what Ethereum's own specification reads in them.

    python make.py OUT COUNT SEED [FIXTURES..]

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. Each line is FORK BYTES HEADER. The fork is `osaka` or `amsterdam`, whose headers have two more fields.
HEADER is `none`, or the hash and the 23 fields with commas between them. An Osaka header has 0 for the two fields
that it lacks.

The headers of all blocks of the official tests in the folders FIXTURES are there, valid or not, each read as a header
of either fork. Where a test names the hash of a block, execution-specs has to give that hash. Then there are COUNT
random headers for each fork, and COUNT more with a small mistake, in a byte or in how something is encoded.
"""

import json
import random
import sys
from itertools import chain
from multiprocessing import Pool
from pathlib import Path

from ethereum.crypto.hash import keccak256
from ethereum.forks.amsterdam.blocks import Header as Amsterdam
from ethereum.forks.osaka.blocks import Header as Osaka
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import RLPException

HEADERS = {"osaka": Osaka, "amsterdam": Amsterdam}
NAMES = (
    "parent_hash ommers_hash coinbase state_root transactions_root receipt_root bloom difficulty number gas_limit "
    "gas_used timestamp extra_data prev_randao nonce base_fee_per_gas withdrawals_root blob_gas_used excess_blob_gas "
    "parent_beacon_block_root requests_hash block_access_list_hash slot_number"
).split()
# `headers` takes no more, and execution-specs refuses a block with more, or never comes to it.
SMALL = {"difficulty": 256, "number": 64, "gas_limit": 64, "gas_used": 64, "timestamp": 64, "base_fee_per_gas": 256}


def show(name, value):
    if name in ("bloom", "extra_data"):
        return value.hex() or "-"
    return f"{int.from_bytes(value, 'big') if isinstance(value, bytes) else int(value):x}"


def answer(fork, encoded):
    """What a header of this fork with these bytes is"""
    try:
        header = rlp.decode_to(HEADERS[fork], encoded)
    except (RLPException, ValueError, TypeError, OverflowError):
        return "none"
    if any(int(getattr(header, name)) >= 2**bits for name, bits in SMALL.items()):
        return "none"
    return ",".join([keccak256(encoded).hex(), *(show(name, getattr(header, name, 0)) for name in NAMES)])


def in_file(path):
    """The headers of every block in a file, each with the hash that the test names, if it names one"""
    found = {}
    for test in json.loads(path.read_text()).values():
        blocks = [{"rlp": test.get("genesisRLP", "0x"), "blockHeader": test.get("genesisBlockHeader")}]
        for block in [*blocks, *test.get("blocks", [])]:
            try:
                header = rlp.encode(rlp.decode(bytes.fromhex(block["rlp"][2:]))[0])
            except (RLPException, IndexError, TypeError, ValueError):
                continue
            named = block.get("blockHeader") or {}
            found[header] = named.get("hash", found.get(header))
    return found


# ---- Random ones


def number(bits):
    most = 2**bits - 1
    return random.choice([0, 1, 0x7F, 0x80, 0xFF, 0x100, most, most // 2 + 1, random.getrandbits(bits)])


def digits(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def items(fork):
    """The fields of a header, as strings of bytes"""
    def word():
        return random.choice([random.randbytes(32), bytes(32), bytes(31) + b"\x01"])

    all = [word(), word(), random.randbytes(20), word(), word(), word()]
    all += [random.choice([bytes(256), random.randbytes(256)])]
    all += [digits(number(bits)) for bits in (256, 64, 64, 64, 64)]
    all += [random.randbytes(random.choice([0, 1, 1, 31, 32, 33, 55, 56, 300])), word(), random.randbytes(8)]
    all += [digits(number(256)), word(), digits(number(64)), digits(number(64)), word(), word()]
    if fork == "amsterdam":
        all += [word(), digits(number(64))]
    return all


def clumsy(item):
    """A string in a longer way than it needs"""
    if len(item) == 1 and item[0] < 0x80:
        return b"\x81" + item
    if len(item) < 56:
        return bytes([0xB8, len(item)]) + item
    size = digits(len(item))
    return bytes([0xB8 + len(size), 0]) + size + item


def listed(inside):
    """A list from the encodings of its items"""
    if len(inside) < 56:
        return bytes([0xC0 + len(inside)]) + inside
    size = digits(len(inside))
    return bytes([0xF7 + len(size)]) + size + inside


def mistaken(fork):
    fields = items(fork)
    whole = rlp.encode(fields)
    what = random.randrange(9)
    at = random.randrange(len(fields))
    if what == 0:
        place = random.choice([random.randrange(len(whole)), random.randrange(4)])
        return whole[:place] + bytes([whole[place] ^ (1 << random.randrange(8))]) + whole[place + 1 :]
    if what == 1:
        return random.choice([whole[:-1], whole + b"\x00", whole + whole, b""])
    if what == 2:  # a field more, or one less
        more = [*fields[:at], b"\x01", *fields[at:]]
        return rlp.encode(random.choice([fields[:at] + fields[at + 1 :], [*fields, b""], more]))
    if what == 3:  # another length
        changed = random.choice([fields[at][1:], fields[at] + b"\x00", b"\x00" + fields[at], b""])
        return rlp.encode([*fields[:at], changed, *fields[at + 1 :]])
    if what == 4:  # a number that is too large for its field
        at = random.choice([7, 8, 9, 10, 11, 15, 17, 18, len(fields) - 1])
        size = random.choice([9, 32, 33])
        return rlp.encode([*fields[:at], b"\x01" + random.randbytes(size - 1), *fields[at + 1 :]])
    if what == 5:  # a list where a string has to be
        return rlp.encode([*fields[:at], [fields[at]], *fields[at + 1 :]])
    if what == 6:  # one field in a longer way
        encoded = [rlp.encode(it) for it in fields]
        encoded[at] = clumsy(fields[at])
        return listed(b"".join(encoded))
    if what == 7:  # the fields of the other fork
        return rlp.encode(items("osaka" if fork == "amsterdam" else "amsterdam"))
    # A string and no list
    return rlp.encode(b"".join(rlp.encode(it) for it in fields))


def judged(cases):
    """Each case with its answer"""
    return [(*it, answer(*it)) for it in cases]


def invented(group):
    """A group of random headers and of mistaken ones, with their answers. They depend on the group's seed alone, and
    not on which process makes them."""
    seed, fork, at, count = group
    random.seed(f"{seed} {fork} {at}")
    cases = [(fork, rlp.encode(items(fork))) for _ in range(count)]
    return judged(cases + [(fork, mistaken(fork)) for _ in range(count)])


GROUP = 500

if __name__ == "__main__":
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(path for folder in sys.argv[4:] for path in Path(folder).rglob("*.json"))
    files = [path for path in files if ".meta" not in path.parts]
    named = {}
    with Pool() as pool:
        for found in pool.imap_unordered(in_file, files, 16):
            for header, its_hash in found.items():
                named[header] = its_hash or named.get(header)
    cases, other = [], 0
    for header in sorted(named):
        for fork in HEADERS:
            cases.append((fork, header))
        wanted, given = named[header], keccak256(header).hex()
        other += wanted is not None and wanted[2:] != given
    official = len(named)
    cases = [cases[at : at + GROUP] for at in range(0, len(cases), GROUP)]
    groups = [(seed, fork, at, min(GROUP, count - at)) for fork in HEADERS for at in range(0, count, GROUP)]
    seen = valid = 0
    with Pool() as pool, open(out, "w") as file:
        answers = chain(pool.imap(judged, cases), pool.imap(invented, groups))
        for fork, encoded, shown in chain.from_iterable(answers):
            seen += 1
            valid += shown != "none"
            print(fork, encoded.hex() or "-", shown, file=file)
    print(f"{official} official headers, read as either fork, and {4 * count} random ones")
    print(f"{valid} of {seen} cases are headers")
    print(f"execution-specs gives another hash than the test for {other} headers")
