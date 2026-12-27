"""Writes blocks as they are sent, and what Ethereum's own specification reads in them.

    python make.py OUT COUNT SEED [FIXTURES..]

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. Each line is BYTES and then `none`, or HEADER TRANSACTIONS WITHDRAWALS: the header's bytes, each
transaction as `t` and its bytes if it has a type and as `l` and its bytes if it is a legacy one, and each withdrawal
as its four numbers and its bytes, with colons between them. A string that starts with 0x80 or more is there as `x`
and its bytes: execution-specs reads it in a block, but it starts with no type, and `bodies` gives it out as no bytes.

`bodies` doesn't look into the header or into a legacy transaction, which `headers` and `signed` read. So before
execution-specs reads a block here, the bytes inside the header and inside each legacy transaction become zeros, which
are items that it reads, and then the header and each legacy transaction are replaced with ones that it takes for a
header and for a transaction. The answer has the bytes that were there. A block with ommers is `none`.

The blocks of the official tests in the folders FIXTURES are there, valid or not. Then there are COUNT random blocks,
and COUNT more with a small mistake, in a byte or in how something is encoded.
"""

import json
import random
import sys
from multiprocessing import Pool
from pathlib import Path

from ethereum.forks.amsterdam.blocks import Block as Amsterdam
from ethereum.forks.osaka.blocks import Block as Osaka
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import RLPException

REFUSED = (RLPException, ValueError, TypeError, OverflowError, IndexError, AssertionError)
WORD = bytes(32)
# A header and a legacy transaction that execution-specs reads
HEADER = [WORD, WORD, bytes(20), WORD, WORD, WORD, bytes(256), *[b""] * 6, WORD, bytes(8), b"", WORD, b"", b"", WORD]
HEADER += [WORD]
LEGACY = [b""] * 9


def reads(encoded):
    """Whether execution-specs reads these bytes as a block, as they are"""
    for block in (Osaka, Amsterdam):
        try:
            rlp.decode_to(block, encoded)
            return True
        except REFUSED:
            pass
    return False


def inside(data, at):
    """Where the item at `at` has what is inside it, by its first bytes alone. Nothing if that isn't in `data`."""
    first = data[at]
    if first < 0x80:
        return at, at + 1
    long = 0xB7 if first < 0xC0 else 0xF7
    if first <= long:
        start, size = at + 1, first - (0x80 if first < 0xC0 else 0xC0)
    else:
        start = at + 1 + first - long
        size = int.from_bytes(data[at + 1 : start], "big")
    return (start, start + size) if start + size <= len(data) else None


def blank(encoded):
    """The bytes with zeros inside the header and inside each legacy transaction, and where these two kinds are"""
    data, header, legacy = bytearray(encoded), None, []

    def a_list(at, end):
        found = inside(data, at) if at < end and data[at] >= 0xC0 else None
        return found if found and found[1] <= end else None

    block = a_list(0, len(data))
    first = block and a_list(block[0], block[1])
    if first:
        header = (block[0], first[1])
        data[first[0] : first[1]] = bytes(first[1] - first[0])
        sent = a_list(first[1], block[1])
        at = sent[0] if sent else 0
        while sent and at < sent[1]:
            one = a_list(at, sent[1])
            if one:
                legacy.append((at, one[1]))
                data[one[0] : one[1]] = bytes(one[1] - one[0])
            item = inside(data, at)
            if item is None or item[1] > sent[1]:
                break
            at = item[1]
    return bytes(data), header, legacy


def answer(encoded):
    blanked, header, legacy = blank(encoded)
    try:
        parts = rlp.decode(blanked)
    except REFUSED:
        return "none"
    if not isinstance(parts, list) or len(parts) != 4 or not isinstance(parts[0], list):
        return "none"
    if not isinstance(parts[1], list):
        return "none"
    mended = [HEADER, [it if isinstance(it, bytes) else LEGACY for it in parts[1]], parts[2], parts[3]]
    try:
        block = rlp.decode_to(Osaka, rlp.encode(mended))
    except REFUSED:
        return "none"
    if block.ommers != ():
        return "none"
    legacy = iter(legacy)
    sent = []
    for it in parts[1]:
        if isinstance(it, bytes):
            sent.append(("x" if it[:1] >= b"\x80" else "t") + it.hex())
        else:
            start, end = next(legacy)
            sent.append("l" + encoded[start:end].hex())
    assert next(legacy, None) is None
    back = [
        f"{int(it.index):x}:{int(it.validator_index):x}:{int.from_bytes(it.address, 'big'):x}:{int(it.amount):x}"
        f":{rlp.encode(it).hex()}"
        for it in block.withdrawals
    ]
    return f"{encoded[header[0] : header[1]].hex()} {','.join(sent) or '-'} {','.join(back) or '-'}"


def in_file(path):
    """The bytes of every block in a file, and whether its test takes the block for valid"""
    found = {}
    for test in json.loads(path.read_text()).values():
        for block in [{"rlp": test.get("genesisRLP", "0x")}, *test.get("blocks", [])]:
            try:
                encoded = bytes.fromhex(block["rlp"][2:])
            except (KeyError, ValueError):
                continue
            found[encoded] = found.get(encoded, False) or "expectException" not in block
    return found


# ---- Random ones


class Raw(bytes):
    """Bytes that are an encoding already"""


def digits(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def number(bits):
    most = 2**bits - 1
    return digits(random.choice([0, 1, 0x7F, 0x80, 0xFF, 0x100, most, most // 2 + 1, random.getrandbits(bits)]))


def listed(inside):
    if len(inside) < 56:
        return bytes([0xC0 + len(inside)]) + inside
    size = digits(len(inside))
    return bytes([0xF7 + len(size)]) + size + inside


def clumsy(item):
    """A string in a longer way than it needs"""
    if len(item) == 1 and item[0] < 0x80:
        return b"\x81" + item
    if len(item) < 56:
        return bytes([0xB8, len(item)]) + item
    size = digits(len(item))
    return bytes([0xB8 + len(size), 0]) + size + item


def encode(item):
    if isinstance(item, Raw):
        return bytes(item)
    if isinstance(item, bytes):
        return rlp.encode(item)
    return listed(b"".join(encode(it) for it in item))


def transaction():
    if random.randrange(3) == 0:
        return [random.randbytes(random.choice([0, 1, 20, 32])) for _ in range(random.choice([9, 9, 9, 0, 6, 12]))]
    first = bytes([random.choice([1, 2, 3, 4, 0, 0x7F, 0x80, 0xB7, 0xC0, 0xC1, 0xF8, 0xFF])])
    return random.choice([b"", first, first + random.randbytes(random.choice([1, 54, 55, 56, 300]))])


def withdrawal():
    return [number(64), number(64), random.randbytes(20), number(64)]


def parts(headers):
    header = random.choice(headers) if headers and random.randrange(4) else HEADER
    sent = [transaction() for _ in range(random.choice([0, 0, 1, 2, 5]))]
    return [header, sent, [], [withdrawal() for _ in range(random.choice([0, 0, 1, 3, 20]))]]


def mistaken(headers):
    block = parts(headers)
    whole = encode(block)
    what = random.randrange(8)
    if what == 0:
        place = random.choice([random.randrange(len(whole)), random.randrange(4), len(whole) - 1])
        return whole[:place] + bytes([whole[place] ^ (1 << random.randrange(8))]) + whole[place + 1 :]
    if what == 1:
        return random.choice([whole[:-1], whole + b"\x00", whole + whole, b"", whole[1:]])
    if what == 2:  # a part more, or one less
        at = random.randrange(4)
        return encode(random.choice([block[:at] + block[at + 1 :], [*block, []], [*block, b""], [[], *block]]))
    if what == 3:  # ommers
        block[2] = random.choice([[HEADER], [b""], b"", [[]], Raw(b"\xc1\x80"), Raw(b"\x80")])
        return encode(block)
    if what == 4:  # a withdrawal of another shape
        one = withdrawal()
        at = random.randrange(4)
        bad = random.choice([
            one[:at] + one[at + 1 :], [*one, b""], b"", [one],
            [one[0], one[1], random.randbytes(random.choice([0, 19, 21, 32])), one[3]],
            [*one[:at], b"\x00" + one[at], *one[at + 1 :]],
            [*one[:at], b"\x01" + random.randbytes(8), *one[at + 1 :]],
            [*one[:at], [one[at]], *one[at + 1 :]],
        ])
        block[3] = [*block[3], bad] if random.randrange(2) else [bad, *block[3]]
        return encode(block)
    if what == 5:  # something in a longer way
        one = withdrawal()
        at = random.randrange(4)
        one[at] = Raw(clumsy(one[at]))
        typed = Raw(clumsy(bytes([2]) + random.randbytes(random.choice([0, 3, 60]))))
        choice = random.randrange(4)
        if choice == 0:
            block[3] = [*block[3], one]
        elif choice == 1:
            block[1] = [*block[1], typed]
        else:
            at = random.choice([0, 1, 3])
            inside = b"".join(encode(it) for it in block[at])
            size = digits(len(inside))
            long = bytes([0xF8 + len(size), 0]) + size + inside
            block[at] = Raw(bytes([0xF8, len(inside)]) + inside if len(inside) < 56 else long)
        return encode(block)
    if what == 6:  # a string where a list has to be
        at = random.randrange(4)
        block[at] = encode(block[at])
        return encode(block)
    # The block is a string, or one of its items is taken out of its list
    at = random.choice([1, 3])
    return random.choice([rlp.encode(whole), encode([*block[:at], *block[at], *block[at + 1 :]])])


if __name__ == "__main__":
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(path for folder in sys.argv[4:] for path in Path(folder).rglob("*.json"))
    files = [path for path in files if ".meta" not in path.parts]
    blocks = {}
    with Pool() as pool:
        for found in pool.imap_unordered(in_file, files, 16):
            for encoded, is_valid in found.items():
                blocks[encoded] = blocks.get(encoded, False) or is_valid
    official = sorted(blocks)
    headers = []
    for encoded in official[:: max(1, len(official) // 500)]:
        try:
            headers.append(rlp.decode(encoded)[0])
        except REFUSED:
            pass
    headers = [it for it in headers if isinstance(it, list)]
    random.seed(seed)
    cases = [*official]
    cases += [encode(parts(headers)) for _ in range(count)]
    cases += [mistaken(headers) for _ in range(count)]
    with Pool() as pool:
        answers = pool.map(answer, cases, 256)
        direct = pool.map(reads, official, 256)
    unread = sum(blocks[encoded] and not ok for encoded, ok in zip(official, direct))
    both = zip(official, direct, answers)
    lost = sum(ok and shown == "none" and rlp.decode(encoded)[2] == [] for encoded, ok, shown in both)
    with open(out, "w") as file:
        for encoded, shown in zip(cases, answers):
            print(encoded.hex() or "-", shown, file=file)
    print(f"{len(official)} official blocks, and {2 * count} random ones")
    print(f"{sum(shown != 'none' for shown in answers)} of {len(cases)} cases are blocks")
    print(f"execution-specs can't read {unread} blocks that a test takes for valid")
    print(f"the answer is none for {lost} blocks without ommers that execution-specs reads as they are")
