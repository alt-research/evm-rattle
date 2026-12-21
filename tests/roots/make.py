"""Writes tries, and their roots.

    python make.py OUT COUNT SEED [FIXTURES..]

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. Each line is KIND ROOT ITEMS. For the kind `keys`, the items are KEY=VALUE, and for `ordered` they are the
values of the keys 0, 1, 2 and so on. For `changes`, they are made one after the other to a trie that starts empty:
KEY=VALUE sets a value, KEY= takes the key out, and ?ROOT is the root at that point. `-` stands for no items.

First come the transactions and the withdrawals of every valid block of the official tests in the folders FIXTURES, with the
roots that the block's header names. Then there are COUNT random tries of each kind, with the roots that
execution-specs gives them.
"""

import json
import random
import sys
from itertools import chain
from multiprocessing import Pool
from pathlib import Path

from ethereum.merkle_patricia_trie import Trie, root, trie_set
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import RLPException
from ethereum_types.numeric import Uint


def line(kind, found, items):
    return f"{kind} {bytes(found).hex()} {','.join(items) or '-'}"


def in_file(path):
    """The lists of every block in a file, with the roots in its header"""
    found = set()
    for test in json.loads(path.read_text()).values():
        for block in test.get("blocks", []):
            if "expectException" in block:
                continue
            try:
                items = rlp.decode(bytes.fromhex(block["rlp"][2:]))
                header = items[0]
                lists = [(header[4], items[1])]
                if len(items) > 3 and len(header) > 16:
                    lists.append((header[16], items[3]))
                for wanted, values in lists:
                    values = [rlp.encode(it) if isinstance(it, list) else bytes(it) for it in values]
                    if len(wanted) == 32:
                        found.add(line("ordered", wanted, [it.hex() for it in values]))
            except (RLPException, IndexError, TypeError):
                continue
    return found


def size():
    return random.choice([0, 1, 2, 2, 3, 5, 8, 16, 17, 40, 127, 128, 129, 300, random.randrange(600)])


def value():
    return random.randbytes(random.choice([1, 1, 2, 5, 20, 31, 32, 33, 55, 56, 70, random.randrange(1, 300)]))


def key(way):
    if way == 0:  # as in the state: hashes
        return random.randbytes(32)
    if way == 1:  # few nibbles, so that keys end inside other keys
        return bytes(random.choice([0, 1, 0x10, 0x11, 0xFF]) for _ in range(random.randrange(5)))
    if way == 2:  # long parts in common
        return bytes(random.choice([0xAB, 0xAC]) for _ in range(random.randrange(1, 12)))
    return random.randbytes(random.randrange(9))


def random_keys():
    trie = Trie(secured=False, default=b"")
    way = random.randrange(4)
    for _ in range(size()):
        trie_set(trie, key(way), value())
    return line("keys", root(trie), [f"{k.hex()}={v.hex()}" for k, v in trie._data.items()])


def random_changes():
    trie = Trie(secured=False, default=b"")
    start = random.randbytes(random.choice([0, 0, 0, 1, 2, 16, 31]))
    way = random.randrange(3)
    pool = []
    for _ in range(random.choice([1, 2, 4, 5, 6, 20, 100, 300])):
        if way == 0:  # hashes, or keys that part after `start`
            rest = random.randbytes(32 - len(start))
        elif way == 1:  # few nibbles, so that keys part late
            rest = bytes(random.choice([0, 1, 0x10]) for _ in range(32 - len(start)))
        else:  # like another key up to some byte
            old = random.choice(pool)[len(start):] if pool else random.randbytes(32 - len(start))
            keep = random.randrange(len(old) + 1)
            rest = old[:keep] + random.randbytes(len(old) - keep)
        pool.append(start + rest)
    items = []
    removes, steps = random.choice([0, 0.1, 0.5, 0.8]), random.randrange(3 * len(pool) + 1)
    roots = random.choice([1, 5, 20]) / (steps + 1)
    for _ in range(steps):
        it = random.choice(pool)
        given = b"" if random.random() < removes else value()
        trie_set(trie, it, given)
        items.append(f"{it.hex()}={given.hex()}")
        if random.random() < roots:
            items.append(f"?{bytes(root(trie)).hex()}")
    return line("changes", root(trie), items)


def random_ordered():
    values = [value() for _ in range(size())]
    trie = Trie(secured=False, default=b"")
    for i, it in enumerate(values):
        trie_set(trie, rlp.encode(Uint(i)), it)
    return line("ordered", root(trie), [it.hex() for it in values])


def invented(group):
    """A group of random tries of each kind. They depend on the group's seed alone, and not on which process makes
    them."""
    seed, at, count = group
    random.seed(f"{seed} {at}")
    return [make() for _ in range(count) for make in (random_keys, random_ordered, random_changes)]


GROUP = 50

if __name__ == "__main__":
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(path for folder in sys.argv[4:] for path in Path(folder).rglob("*.json"))
    files = [path for path in files if ".meta" not in path.parts]
    groups = [(seed, at, min(GROUP, count - at)) for at in range(0, count, GROUP)]
    with Pool() as pool, open(out, "w") as file:
        cases = sorted(set().union(*pool.imap_unordered(in_file, files, 16))) if files else []
        for case in chain(cases, chain.from_iterable(pool.imap(invented, groups))):
            print(case, file=file)
    print(f"{len(cases)} lists of official blocks, {3 * count} random tries")
