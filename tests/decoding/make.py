"""Writes signed transactions, and what Ethereum's own specification reads in them.

    python make.py OUT COUNT SEED [FIXTURES..]

It runs the Osaka fork of https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with
its dependencies installed. Each line is BYTES TRANSACTION, where TRANSACTION is `none`, or the five fields that
`tests/official/lines.py` describes.

All transactions of the official tests in the folders FIXTURES are there, valid or not. Then there are COUNT random
ones, and COUNT more with a small mistake, in a byte or in how something is encoded.
"""

import json
import random
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "official"))

from fixtures import decode, its_types

from ethereum.exceptions import EthereumException
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import RLPException
from ethereum_types.bytes import Bytes

N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


def answer(encoded):
    """The line of a transaction"""
    shown = "none"
    try:
        if encoded[:1] >= b"\xc0":
            tx = rlp.decode_to(its_types.LegacyTransaction, encoded)
        else:
            tx = its_types.decode_transaction(Bytes(encoded))
        # `signed` takes no more, and no valid transaction has more.
        fees = [getattr(tx, name, 0) for name in ("gas_price", "max_fee_per_gas", "max_priority_fee_per_gas")]
        fees.append(getattr(tx, "max_fee_per_blob_gas", 0))
        if int(tx.nonce) < 2**64 and int(tx.gas) < 2**64 and all(int(fee) < 2**256 for fee in fees):
            shown = " ".join(decode(encoded).show())
    except (EthereumException, RLPException):
        pass
    return f"{encoded.hex() or '-'} {shown}"


# ---- The official ones


def in_file(path):
    """The bytes of every transaction in a file"""
    found = set()
    for test in json.loads(path.read_text()).values():
        if "txbytes" in test:
            found.add(bytes.fromhex(test["txbytes"][2:]))
        for entries in test.get("post", {}).values() if isinstance(test.get("post"), dict) else []:
            for entry in entries if isinstance(entries, list) else []:
                if "txbytes" in entry:
                    found.add(bytes.fromhex(entry["txbytes"][2:]))
        for block in test.get("blocks", []):
            try:
                items = rlp.decode(bytes.fromhex(block["rlp"][2:]))[1]
                found.update(rlp.encode(it) if isinstance(it, list) else bytes(it) for it in items)
            except (RLPException, IndexError, TypeError):
                continue
    return found


# ---- Random ones


def data(most):
    return random.randbytes(random.choice([0, 1, 2, random.randrange(most)]))


def some(most):
    """A number below 2 ** (8 * most), often at an edge, as RLP writes it"""
    edges = [0, 1, 127, 128, 255, 256, 2 ** (8 * most) - 1]
    return least(random.choice([*edges, random.randrange(2 ** random.randrange(8 * most))]))


def least(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def signature():
    """About half of the first numbers are on the curve."""
    r = random.choice([0, 1, N - 1, N, *[random.randrange(N)] * 16])
    s = random.choice([0, 1, N // 2, N // 2 + 1, N - 1, *[random.randrange(N // 2 + 1)] * 16])
    return [least(r), least(s)]


def chain():
    return some(8)


def receiver():
    return random.choice([b"", *[random.randbytes(20)] * 5])


def accesses():
    return [
        [random.randbytes(20), [random.randbytes(32) for _ in range(random.choice([0, 1, 3]))]]
        for _ in range(random.choice([0, 1, 1, 4]))
    ]


def approval():
    parity = least(random.choice([0, 1, 0, 1, 0, 1, 2, 255]))
    return [random.choice([b"", b"\x01", some(32)]), random.randbytes(20), some(8), parity, *signature()]


def fields(kind):
    """The fields of a random transaction"""
    call = [receiver(), some(32), data(300)]
    if kind == 0:
        chosen = [27, 28, *range(35, 39), 29, 34, 0, 1, 2**65 + 34, 2**65 + 35, random.randrange(35, 2**65 + 35)]
        return [some(8), some(32), some(8), *call, least(random.choice(chosen)), *signature()]
    ending = [least(random.choice([0, 1, 0, 1, 0, 1, 0, 1, 2, 27])), *signature()]
    fees = [some(32)] if kind == 1 else [some(32), some(32)]
    extra = []
    if kind == 3:
        extra = [some(32), [random.randbytes(32) for _ in range(random.choice([0, 1, 6]))]]
    if kind == 4:
        extra = [[approval() for _ in range(random.choice([0, 1, 3]))]]
    return [chain(), some(8), *fees, some(8), *call, accesses(), *extra, *ending]


def encode(kind, items):
    return (bytes([kind]) if kind else b"") + rlp.encode(items)


# ---- With a mistake


def clumsy(item, target):
    """RLP in which one item is written in another way than it has to be. `target` counts down to that item."""
    target[0] -= 1
    is_it = target[0] == 0
    if isinstance(item, (list, tuple)):
        body, short, long = b"".join(clumsy(it, target) for it in item), 0xC0, 0xF7
    else:
        body, short, long = bytes(item), 0x80, 0xB7
    size = least(len(body))
    if is_it:
        ways = [bytes([long + len(size) + 1]) + b"\0" + size, bytes([long + 1]) + least(len(body) or 1)[-1:]]
        ways += [bytes([min(short + len(body) + 1, 255)]), bytes([max(short + len(body) % 56 - 1, 0)])]
        return random.choice(ways) + body
    if short == 0x80 and len(body) == 1 and body[0] < 0x80:
        return body
    return (bytes([short + len(body)]) if len(body) < 56 else bytes([long + len(size)]) + size) + body


def places(item, way=()):
    """The way to each item"""
    yield way
    if isinstance(item, list):
        for k, it in enumerate(item):
            yield from places(it, (*way, k))


def copied(item):
    return [copied(it) for it in item] if isinstance(item, list) else item


def changed(items):
    """The fields with one of them changed"""
    items = copied(items)
    *way, last = random.choice([way for way in places(items) if way])
    within = items
    for k in way:
        within = within[k]
    it = within[last]
    what = random.randrange(7)
    if what == 0:
        del within[last]
    elif what == 1:
        within.insert(last, it)
    elif what == 2:
        within[last] = [] if isinstance(it, bytes) else b""
    elif what == 3:
        within[last] = [it]
    elif what == 4 and isinstance(it, bytes):
        within[last] = b"\0" + it
    elif what == 5 and isinstance(it, bytes):
        within[last] = it[1:]
    else:
        within[last] = random.randbytes(random.choice([1, 8, 9, 20, 21, 32, 33]))
    return items


def mistaken(kind, items):
    whole = encode(kind, items)
    what = random.randrange(6)
    if what == 0:
        place = random.choice([random.randrange(len(whole)), random.randrange(min(len(whole), 8))])
        return whole[:place] + bytes([whole[place] ^ (1 << random.randrange(8))]) + whole[place + 1 :]
    if what == 1:
        return whole[: random.randrange(len(whole))]
    if what == 2:
        return whole + random.randbytes(random.randrange(1, 4))
    if what == 3:
        return (bytes([kind]) if kind else b"") + clumsy(items, [random.randrange(1, 2 + len(list(places(items))))])
    if what == 4:
        return bytes([random.choice([0, 5, 0x7F, 0x80, 0xBF, random.randrange(256)])]) + rlp.encode(items)
    return encode(kind, changed(items))


if __name__ == "__main__":
    out, count = sys.argv[1], int(sys.argv[2])
    random.seed(int(sys.argv[3]))
    files = sorted(path for folder in sys.argv[4:] for path in Path(folder).rglob("*.json"))
    files = [path for path in files if ".meta" not in path.parts]
    with Pool() as pool:
        cases = sorted(set().union(*pool.imap_unordered(in_file, files, 16))) if files else []
        official = len(cases)
        for _ in range(count):
            kind = random.randrange(5)
            items = fields(kind)
            cases += [encode(kind, items), mistaken(kind, items)]
        with open(out, "w") as file:
            for line in pool.imap(answer, cases, 256):
                print(line, file=file)
    print(f"{official} official transactions, {len(cases) - official} random ones")
