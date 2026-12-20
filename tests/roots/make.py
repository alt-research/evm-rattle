"""Writes tries, and their roots.

    python make.py OUT COUNT SEED [FIXTURES..]

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. Each line is KIND ROOT ITEMS. For the kind `keys`, the items are KEY=VALUE, and for `ordered` they are the
values of the keys 0, 1, 2 and so on. `-` stands for no items.

First come the transactions and the withdrawals of every valid block of the official tests in the folders FIXTURES, with the
roots that the block's header names. Then there are COUNT random tries of each kind, with the roots that
execution-specs gives them.
"""

import json
import random
import sys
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


def random_ordered():
    values = [value() for _ in range(size())]
    trie = Trie(secured=False, default=b"")
    for i, it in enumerate(values):
        trie_set(trie, rlp.encode(Uint(i)), it)
    return line("ordered", root(trie), [it.hex() for it in values])



if __name__ == "__main__":
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(path for folder in sys.argv[4:] for path in Path(folder).rglob("*.json"))
    files = [path for path in files if ".meta" not in path.parts]
    with Pool() as pool:
        cases = sorted(set().union(*pool.imap_unordered(in_file, files, 16))) if files else []
    official = len(cases)
    random.seed(seed)
    for _ in range(count):
        cases += [random_keys(), random_ordered()]
    with open(out, "w") as file:
        for case in cases:
            print(case, file=file)
    print(f"{official} lists of official blocks, {len(cases) - official} random tries")
