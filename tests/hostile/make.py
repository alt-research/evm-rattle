"""Spoils transactions, headers and blocks the way someone would who wants to break their readers, and writes what
Ethereum's own specification says of each.

    python make.py decoding|heads|parts OUT COUNT SEED [FIXTURES..]
    python make.py [--amsterdam] blocks OUT COUNT SEED FIXTURES..

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. The first writes COUNT cases for the test program of that name, from the official tests in the folders
FIXTURES and from what the program's own `make.py` invents. In each case one to three items are spoiled, which may be
within each other:

- the size before an item is 2^64 - 1 or near it, larger than what is there by any amount, or smaller, or has zeros in
  front, or is written with more bytes than it needs
- the item is there twice, or not at all, or has changed places with another, or is another item of the same bytes
- the item is a list where a string was, or the other way around, or is within up to 5,000 lists
- the item is empty, or has zeros in front, or has other bytes: as many as it had, as many as fill 64 or 256 bits and
  one more, or 70,000

The second writes COUNT whole blocks for the program `official`. Each is a valid block of the official blockchain tests
with one number of its header changed: to 0, to the next or the last one, or to one at 2^63, 2^64 or 2^256.
"""

import importlib.util
import os
import random
import sys
import threading
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).parent
KINDS = ("decoding", "heads", "parts")
# How many lists an item may be within
DEEP = (1, 2, 3, 60, 1000, 5000)


def load(folder):
    """The `make.py` of another test"""
    spec = importlib.util.spec_from_file_location(f"make_{folder}", HERE.parent / folder / "make.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---- Items of RLP, read from their first bytes alone and without going into them


def digits(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def head(base, size):
    if size < 56:
        return bytes([base + size])
    return bytes([base + 55 + len(digits(size))]) + digits(size)


def text(data):
    return data if len(data) == 1 and data[0] < 0x80 else head(0x80, len(data)) + data


def listed(inside):
    return head(0xC0, len(inside)) + inside


def item(data, at, end):
    """Whether an item is a list, where its inside starts, and where it ends. Nothing if it isn't all there."""
    first = data[at]
    if first < 0x80:
        return False, at, at + 1
    is_list = first >= 0xC0
    short = first - (0xC0 if is_list else 0x80)
    start, size = at + 1, short
    if short > 55:
        start += short - 55
        size = int.from_bytes(data[at + 1 : start], "big")
    return (is_list, start, start + size) if start + size <= end else None


def items(data, at, end):
    """Where each item is that follows another here"""
    found = []
    while at < end:
        it = item(data, at, end)
        if it is None:
            break
        found.append((at, *it))
        at = it[2]
    return found


# ---- Spoiling


def near(size):
    """A size that isn't the one of this item"""
    top = 2**64
    found = random.choice([
        top - 1, top - random.randrange(1, 12), top - size, top - size - 9, top // 2, top // 2 - 1, 2**32, 2**32 + size,
        2**56 + size, size + 1, size + 1, size + random.randrange(1, 300), max(size - 1, 0), 0,
    ])
    return min(found, top - 1)


def nested(encoded, depth):
    """The item within this many lists"""
    heads, size = [], len(encoded)
    for _ in range(depth):
        heads.append(head(0xC0, size))
        size += len(heads[-1])
    return b"".join(reversed(heads)) + encoded


def spoiled_item(is_list, whole, inside):
    """Other bytes in the place of one item"""
    base, size = (0xC0 if is_list else 0x80), len(inside)
    what = random.randrange(12 if is_list else 18)
    if what >= 15:  # a number that may fit
        return text(digits(random.getrandbits(random.choice([1, 7, 8, 16, 63, 64, 64, 65, 255, 256, 257]))))
    if what >= 12:
        return text(random.randbytes(size))
    if what < 2:  # another size, in as few bytes as it needs
        return head(base, near(size)) + inside
    if what == 2:  # the right size, or another one, after zeros, in up to 8 bytes
        shown = digits(random.choice([size, size, near(size)]))
        shown = bytes(random.randrange(0, 9 - len(shown))) + shown if len(shown) < 8 else shown
        return bytes([base + 55 + max(len(shown), 1)]) + (shown or b"\0") + inside
    if what == 3:
        return nested(whole, random.choice(DEEP))
    if what == 4:  # the other kind
        return listed(inside) if not is_list else text(inside)
    if what == 5:  # the whole encoding as a string
        return text(whole)
    if what == 6:
        return random.choice([b"\x80", b"\xc0", b"\x00", b"\x81\x00", b"\x81\x7f", b"\x81\x80", b""])
    if what == 7:
        return whole + whole
    if what == 8:
        return head(base, size + 1) + b"\0" + inside
    if what == 9:
        return text(random.choice([b"\xff", b"\x01"]) * random.choice([1, 8, 9, 20, 21, 32, 33, 48, 55, 56, 256, 257]))
    if what == 10:
        return text(random.randbytes(random.choice([31, 33, 255, 70_000])))
    # Bits of the first bytes
    place = random.randrange(min(len(whole), 9))
    return whole[:place] + bytes([whole[place] ^ (1 << random.randrange(8))]) + whole[place + 1 :]


def spoil(data, at=0, end=None):
    """These bytes with one item changed, and with the sizes around it as they have to be, or as they were"""
    end = len(data) if end is None else end
    found = items(data, at, end)
    if not found:
        return data[at:end] + random.randbytes(random.choice([0, 1, 9]))
    place, is_list, start, stop = random.choice(found)
    before, after = data[at:place], data[stop:end]
    if len(found) > 1 and random.randrange(12) == 0:
        other = random.choice(found)
        if other[0] > place:  # they change places
            between = data[stop : other[0]]
            return before + data[other[0] : other[3]] + between + data[place:stop] + data[other[3] : end]
        return before + data[other[0] : other[3]] + after
    if is_list and stop > start and random.randrange(4):
        inside = spoil(data, start, stop)
        return before + (head(0xC0, len(inside)) if random.randrange(8) else data[place:start]) + inside + after
    return before + spoiled_item(is_list, data[place:stop], data[start:stop]) + after


def spoil_some(encoded, has_type):
    """A transaction with a type has a byte before its RLP."""
    for _ in range(random.choice([1, 1, 1, 2, 3])):
        first = 1 if has_type and encoded[:1] < b"\x80" else 0
        encoded = encoded[:first] + spoil(encoded, first)
    if random.randrange(20) == 0:
        encoded = random.choice([encoded[: random.randrange(len(encoded) + 1)], encoded + b"\0", encoded + b"\xc0"])
    return encoded


def invented(which, make):
    """What the test's own script invents, as it is"""
    if which == "decoding":
        kind = random.randrange(5)
        return make.encode(kind, make.fields(kind))
    if which == "heads":
        return make.rlp.encode(make.items(random.choice(["osaka", "amsterdam"])))
    return make.encode(make.parts([]))


def cases(task):
    """The lines of some cases. They depend on the seed alone."""
    which, seed, part, count, given = task
    make, seen, found = load(which), Counter(), []
    random.seed(f"{seed} {which} {part}")
    for _ in range(count):
        encoded = random.choice(given) if given and random.randrange(2) else invented(which, make)
        encoded = spoil_some(encoded, which == "decoding")
        fork = random.choice(["osaka", "amsterdam"])
        try:
            if which == "heads":
                line = f"{fork} {encoded.hex() or '-'} {make.answer(fork, encoded)}"
            elif which == "decoding":
                line = make.answer(encoded)
            else:
                line = f"{encoded.hex() or '-'} {make.answer(encoded)}"
        except RecursionError:
            # Python goes into lists within lists. Nothing that is valid has so many.
            line = f"{fork + ' ' if which == 'heads' else ''}{encoded.hex()} none"
            seen["too deep for execution-specs"] += 1
        seen["refused" if line.endswith(" none") else "read"] += 1
        found.append(line)
    return found, seen


# ---- Whole blocks

# The numbers in a header, by their places
NUMBERS = {
    7: "difficulty", 8: "number", 9: "gas_limit", 10: "gas_used", 11: "timestamp", 15: "base_fee", 17: "blob_gas_used",
    18: "excess_blob_gas", 22: "slot_number",
}


def changed(old):
    """Another number"""
    near = [2**63 - 1, 2**63, 2**64 - 1, 2**64, 2**256 - 1, 2**256]
    return random.choice([it for it in [0, 1, old + 1, abs(old - 1), old * 2, 131072, old + 131072, *near] if it != old])


def whole_blocks(task):
    """Lines for `official` from the valid blocks of one file"""
    path, count, seed = task
    sys.path.insert(0, str(HERE.parent / "official"))
    import json

    import fixtures
    import lines

    rlp, found, seen = fixtures.rlp, [], Counter()
    random.seed(f"{seed} {path.name}")
    tests = [(name, test) for name, test in json.loads(path.read_text()).items() if "blocks" in test]
    tests = [it for it in tests if len(fixtures.NETWORKS.get(it[1]["network"], ())) == 1]
    for name, test in random.sample(tests, min(len(tests), max(1, count // 9))):
        (fork,) = fixtures.NETWORKS[test["network"]]
        spec, item = fixtures.specification(fork), test["blocks"][0]
        if "expectException" in item:
            continue
        genesis = rlp.decode_to(spec.Block, bytes.fromhex(test["genesisRLP"][2:]))
        its_id, state = fixtures.U64(fixtures.number(test["config"]["chainid"])), fixtures.accounts(test["pre"])
        chain = fixtures.fork.BlockChain(blocks=[genesis], state=fixtures.trie(state), chain_id=its_id)
        hashes = fixtures.fork.get_last_256_block_hashes(chain)[-(int(genesis.header.number) + 1) :]
        first = int(genesis.header.number) + 1 - len(hashes)
        given = ",".join(f"{first + n:x}={fixtures.whole(it):x}" for n, it in enumerate(hashes)) or "-"
        is_new = fork == "amsterdam"
        rules = f"{'a' if is_new else 'o'}:{fixtures.SCHEDULES[fork]}:{int(its_id):x}:{int(is_new)}"
        header, *others = rlp.decode(bytes.fromhex(item["rlp"][2:]))
        for place, field in NUMBERS.items():
            if place >= len(header):
                continue
            number = changed(int.from_bytes(header[place], "big"))
            data = rlp.encode([[*header[:place], digits(number), *header[place + 1 :]], *others])
            trial = fixtures.fork.BlockChain(blocks=[genesis], state=fixtures.trie(state), chain_id=its_id)
            wanted, _ = fixtures.judge(spec, trial, data)
            if field == "timestamp" and number >= 2**64:
                # execution-specs has 256 bits for a time, and here there are 64. Nothing else has more.
                seen[f"{field} of 2^64 or more: execution-specs says {wanted.split(':')[0]}"] += 1
                wanted = "invalid"
            else:
                seen[f"{field}: {wanted.split(':')[0]}"] += 1
            before, shown = lines.show_accounts(fixtures.read(fixtures.trie(state))), name.replace(" ", "_")
            found.append(f"@ {rules} {rlp.encode(genesis.header).hex()} {given} {data.hex()} {wanted} {before} "
                         f"{shown}~{field}={number:x}")
            if len(found) >= count:
                return found, seen
    return found, seen


def main():
    which, out, count, seed = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    files = sorted(path for folder in sys.argv[5:] for path in Path(folder).rglob("*.json"))
    files = [path for path in files if ".meta" not in path.parts]
    seen = Counter()
    with Pool() as pool, open(out, "w") as file:
        if which == "blocks":
            random.seed(seed)
            files = random.sample(files, min(len(files), max(1, count // 9)))
            work = pool.imap(whole_blocks, [(path, max(9, count // len(files)), seed) for path in files])
        else:
            # In some places `in_file` gives the bytes, and in some also what a test says of them.
            official = sorted(set().union(*pool.imap_unordered(load_in_file, [(which, path) for path in files], 16)))
            # Python takes seconds for each of the largest blocks.
            official = [it for it in official if len(it) < 200_000]
            size = 500
            tasks = [(which, seed, at, min(size, count - at), random.Random(at).sample(official, min(len(official), 400)))
                     for at in range(0, count, size)]
            work = pool.imap(cases, tasks)
        n = 0
        for some, counts in work:
            seen += counts
            n += len(some)
            file.writelines(line + "\n" for line in some)
    print(f"{n} cases")
    for what, k in sorted(seen.items()):
        print(f"{k:8} {what}")


def load_in_file(task):
    which, path = task
    return set(load(which).in_file(path))


if __name__ == "__main__":
    if sys.argv[1] == "--amsterdam":
        # `lines.py` reads this, also in the other processes.
        os.environ["EVM_FORK"] = sys.argv.pop(1)[2:]
    sys.setrecursionlimit(3000)
    threading.stack_size(256 * 2**20)
    work = threading.Thread(target=main)
    work.start()
    work.join()
