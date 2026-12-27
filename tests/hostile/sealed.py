"""Writes random whole blocks as bytes for `tests/official`, and whether Ethereum's own specification accepts them.

    python sealed.py [--amsterdam] OUT COUNT SEED FIXTURES..

Each part of a block has a test of its own that compares it with execution-specs. These blocks test that the parts fit
together: signatures, transactions, receipts, requests, and all that a header names.

Each block starts from a valid one of the official blockchain tests in the folders FIXTURES. It has some of that block's
transactions, some of its withdrawals and some new ones, and up to six new transactions of all five types. They are
signed with the keys of three new accounts, and call or create contracts in that test's state. Then the specification
runs the block, and what it computes goes into the header. Where it refuses the block, the header stays as it was. In
one block of eight, something is changed after that.

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed.
"""

import dataclasses
import json
import os
import random
import sys
import threading
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__" and sys.argv[1] == "--amsterdam":
    # `lines.py` reads this, also in the other processes.
    os.environ["EVM_FORK"] = sys.argv.pop(1)[2:]
sys.path.insert(0, str(Path(__file__).parent.parent / "official"))

import fixtures  # noqa: E402
import lines  # noqa: E402
from ethereum.crypto.hash import keccak256  # noqa: E402
from ethereum.exceptions import EthereumException, InvalidBlock  # noqa: E402
from ethereum_rlp import rlp  # noqa: E402
from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32  # noqa: E402
from ethereum_types.numeric import U8, U64, U256, Uint  # noqa: E402

# ---- Signatures on secp256k1

P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def add(a, b):
    if a is None or b is None:
        return a or b
    if a[0] == b[0] and (a[1] + b[1]) % P == 0:
        return None
    slope = 3 * a[0] ** 2 * pow(2 * a[1], -1, P) if a == b else (b[1] - a[1]) * pow(b[0] - a[0], -1, P)
    x = (slope**2 - a[0] - b[0]) % P
    return x, (slope * (a[0] - x) - a[1]) % P


def multiple(n, point=G):
    found = None
    while n:
        found, point, n = add(found, point) if n & 1 else found, add(point, point), n >> 1
    return found


def address_of(key):
    x, y = multiple(key)
    return Bytes20(keccak256(x.to_bytes(32, "big") + y.to_bytes(32, "big"))[12:])


def signature(key, digest):
    """The parity, r and s"""
    k = random.randrange(1, N)
    x, y = multiple(k)
    r = x % N
    s = pow(k, -1, N) * (int.from_bytes(digest, "big") + r * key) % N
    return (y & 1, r, s) if s <= N // 2 else (1 - (y & 1), r, N - s)


# ---- New transactions


def often(chance):
    return random.random() < chance


def data():
    size = random.choice([0, 0, 1, 4, 32, 56, 56, 96, random.randrange(400)])
    return Bytes(random.randbytes(size) if often(0.6) else bytes(size))


def first_code():
    """Code that creates a contract, or random bytes"""
    code = random.choice([b"", b"\x00", b"\xef", random.randbytes(30), b"\x5f\x54\x60\x01\x01\x5f\x55"])
    return Bytes(random.choice([b"\x60" + bytes([len(code)]) + b"\x80\x60\x09\x5f\x39\x5f\xf3" + code, random.randbytes(20)]))


def access_list(its, places):
    keys = lambda: tuple(Bytes32(random.choice([0, 1, 2, 2**256 - 1]).to_bytes(32, "big")) for _ in range(random.randrange(4)))
    return tuple(its.Access(random.choice(places), keys()) for _ in range(random.choice([0, 0, 1, 2, 5])))


def authorization(its_fork, chain_id, accounts, nonces, places):
    key = random.choice(list(accounts))
    whose = random.choice([chain_id, chain_id, chain_id, 0, chain_id + 1])
    nonce = max(nonces[key] + random.choice([0, 0, 0, 0, 1, -1]), 0)
    to = random.choice([*places, Bytes20(bytes(20))])
    digest = keccak256(b"\x05" + rlp.encode((U256(whose), to, U64(nonce))))
    parity, r, s = signature(key, digest)
    if often(0.1):
        parity, r, s = random.choice([(parity + 2, r, s), (1 - parity, r, N - s), (parity, 0, s), (parity, r, 0)])
    elif whose in (0, chain_id) and nonce == nonces[key]:
        nonces[key] += 1
    return its_fork.Authorization(U256(whose), to, U64(nonce), U8(parity), U256(r), U256(s))


def transaction(spec, header, chain_id, accounts, nonces, places):
    """One of the five types. Now and then it isn't valid."""
    its, kind, key = spec.transactions, random.randrange(5), random.choice(list(accounts))
    creates = kind < 3 and often(0.25)
    to = Bytes0() if creates else random.choice(places)
    fee = int(header.base_fee_per_gas)
    tip = random.choice([0, 0, 1, 10**9])
    fields = {
        "nonce": U256(nonces[key]), "gas": Uint(random.choice([60_000, 200_000, 1_000_000, random.randrange(21_000, 400_000)])),
        "to": to, "value": U256(random.choice([0, 0, 1, 10**9, 32 * 10**18])), "data": first_code() if creates else data(),
    }  # fmt: skip
    if often(0.02):
        fields["nonce"] = U256(max(nonces[key] + random.choice([-1, 1]), 0))
    if often(0.02):
        fields["gas"] = Uint(random.choice([0, 20_999, 21_000, 2**24, 2**24 + 1, 2**32]))
    if kind < 2:
        fields["gas_price"] = Uint(fee + (tip if often(0.98) else -1))
    else:
        fields["max_fee_per_gas"] = Uint(fee + tip + random.choice([0, 0, 1, 10**9]) - (often(0.02)))
        fields["max_priority_fee_per_gas"] = Uint(tip)
    if kind:
        fields |= {"chain_id": U64(chain_id + often(0.01)), "access_list": access_list(its, places)}
    if kind == 3:
        versions = [1] * 40 + [0, 2]
        hashes = [bytes([random.choice(versions)]) + random.randbytes(31) for _ in range(random.choice([1, 1, 2, 6]))]
        fields |= {"max_fee_per_blob_gas": U256(10**9), "blob_versioned_hashes": tuple(map(Bytes32, hashes))}
    # The sender's nonce goes up before the authorizations are looked at.
    nonces[key] += 1
    if kind == 4:
        count = random.choice([1, 1, 2, 4]) if often(0.98) else 0
        some = (authorization(spec.fork_types, chain_id, accounts, nonces, places) for _ in range(count))
        fields["authorizations"] = tuple(some)
    if creates and often(0.5):
        fields["value"] = U256(0)
    kinds = (its.LegacyTransaction, its.AccessListTransaction, its.FeeMarketTransaction, its.BlobTransaction, its.SetCodeTransaction)
    is_old = kind == 0 and often(0.5)
    tx = kinds[kind](**fields, **{"y_parity" if kind else "v": U256(0)}, r=U256(0), s=U256(0))
    if kind == 0:
        digest = its.signing_hash_pre155(tx) if is_old else its.signing_hash_155(tx, U64(chain_id))
    else:
        digest = getattr(its, f"signing_hash_{('2930', '1559', '4844', '7702')[kind - 1]}")(tx)
    parity, r, s = signature(key, digest)
    if often(0.01):
        parity, s = 1 - parity, N - s
    v = parity if kind else parity + (27 if is_old else 35 + 2 * chain_id)
    tx = dataclasses.replace(tx, **{"y_parity" if kind else "v": U256(v)}, r=U256(r), s=U256(s))
    encoded = rlp.encode(tx)
    return bytes([kind]) + encoded if kind else rlp.decode(encoded)


# ---- Sealing: the specification compares each value with the header's, and here the header takes note of it

SEALED = {
    "gas_used", "transactions_root", "state_root", "receipt_root", "bloom", "withdrawals_root", "blob_gas_used",
    "requests_hash", "block_access_list_hash",
}  # fmt: skip


class Blank:
    """Takes any value for its own"""

    __hash__ = None

    def __ne__(self, other):
        self.value = other
        return False

    def __eq__(self, other):
        return not self != other

    def __gt__(self, other):
        return False


class Open:
    """A header without the fields that say what the block does"""

    def __init__(self, header):
        self.header = header
        self.blanks = {it.name: Blank() for it in dataclasses.fields(header) if it.name in SEALED}

    def __getattr__(self, name):
        return self.blanks[name] if name in self.blanks else getattr(self.header, name)


class Encoder:
    """RLP, where an open block has no bytes"""

    def __init__(self, block):
        self.block = block

    def __getattr__(self, name):
        return getattr(rlp, name)

    def encode(self, it):
        return b"" if it is self.block else rlp.encode(it)


def digits(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def seal(spec, chain, parts):
    """The block with what the specification computes in its header, or nothing if it refuses the block"""
    block = rlp.decode_to(spec.Block, rlp.encode(parts))
    block = dataclasses.replace(block, header=Open(block.header))
    before, spec.fork.rlp = spec.fork.rlp, Encoder(block)
    try:
        with lines.unchanged():
            spec.fork.state_transition(chain, block)
    except (InvalidBlock, EthereumException, AssertionError, OverflowError):
        return None
    finally:
        spec.fork.rlp = before
    header = list(parts[0])
    for place, it in enumerate(dataclasses.fields(block.header.header)):
        if it.name in SEALED:
            value = block.header.blanks[it.name].value
            header[place] = bytes(value) if isinstance(value, bytes) else digits(int(value))
    return [header, *parts[1:]]


def spoil(spec, parts):
    """One thing is no longer as it was sealed."""
    header, sent, ommers, returned = list(parts[0]), list(parts[1]), parts[2], list(parts[3])
    what = random.randrange(5)
    if what == 0 and len(sent) > 1:
        a, b = random.sample(range(len(sent)), 2)
        sent[a], sent[b] = sent[b], sent[a]
    elif what == 1 and sent:
        sent.pop()
    elif what == 2 and returned:
        returned.pop()
    else:
        names = [it.name for it in dataclasses.fields(spec.blocks.Header)]
        place = names.index(random.choice([it for it in sorted(SEALED) if it in names]))
        old = header[place]
        spot = random.randrange(len(old)) if old else 0
        header[place] = old[:spot] + bytes([old[spot] ^ 1]) + old[spot + 1 :] if old else b"\x01"
    return [header, sent, ommers, returned]


# ---- Blocks


def specification(name):
    """What of the specification of a fork is used here"""
    names = ("fork", "blocks", "transactions", "fork_types")
    its = SimpleNamespace(**{part: lines.part(part, name) for part in names})
    its.Block = its.blocks.Block
    return its


def invented(base, seed):
    """The line of a block, and what to count"""
    name, test, spec, fork = base
    random.seed(f"{seed} {name}")
    accounts = {random.randrange(1, N): None for _ in range(3)}
    before = dict(test["pre"])
    for key in accounts:
        accounts[key] = address_of(key)
        ether = random.choice([10**20, 10**24, 10**24, 2**200])
        before["0x" + accounts[key].hex()] = {"nonce": "0x0", "balance": hex(ether), "code": "0x", "storage": {}}
    genesis = rlp.decode_to(spec.Block, bytes.fromhex(test["genesisRLP"][2:]))
    chain_id, state = fixtures.number(test["config"]["chainid"]), fixtures.accounts(before)

    def chain():
        return fixtures.fork.BlockChain(blocks=[genesis], state=fixtures.trie(state), chain_id=U64(chain_id))

    header, sent, ommers, returned = rlp.decode(bytes.fromhex(test["blocks"][0]["rlp"][2:]))
    its_header = rlp.decode_to(spec.blocks.Header, rlp.encode(header))
    places = [Bytes20(bytes.fromhex(it[2:].rjust(40, "0"))) for it in before]
    places += [Bytes20(n.to_bytes(20, "big")) for n in (1, 2, 3, 4, 5, 9, 0x100, random.getrandbits(160))]
    nonces = dict.fromkeys(accounts, 0)
    new = [transaction(spec, its_header, chain_id, accounts, nonces, places) for _ in range(random.randrange(7))]
    kept = [it for it in sent if often(0.8)]
    order = sorted(random.random() for _ in new)
    mixed = sorted([*zip(order, range(len(new)), new), *((n / max(len(kept), 1), -1 - n, it) for n, it in enumerate(kept))], key=lambda it: it[:2])
    returned = [it for it in returned if often(0.8)]
    for _ in range(random.choice([0, 0, 1, 3])):
        amount = random.choice([0, 1, 32 * 10**9, 2**64 - 1])
        returned.append([digits(random.getrandbits(20)), digits(random.getrandbits(64)), bytes(random.choice(places)), digits(amount)])
    parts = [header, [it[2] for it in mixed], ommers, returned]
    sealed = seal(spec, chain(), parts)
    seen = Counter({"blocks": 1, "sealed" if sealed else "not sealed, since execution-specs refuses it": 1})
    if sealed and often(1 / 8):
        sealed = spoil(spec, sealed)
        seen["changed after that"] += 1
    data = rlp.encode(sealed or parts)
    wanted, _ = fixtures.judge(spec, chain(), data)
    seen[wanted.split(":")[0]] += 1
    if wanted != "invalid":
        for it in new:
            seen[f"type {it[0] if isinstance(it, bytes) else 0} in a valid block"] += 1
        seen["a request in a valid block"] += sealed[0][20] != bytes.fromhex(EMPTY)
    hashes = fixtures.fork.get_last_256_block_hashes(chain())[-(int(genesis.header.number) + 1) :]
    first = int(genesis.header.number) + 1 - len(hashes)
    given = ",".join(f"{first + n:x}={fixtures.whole(it):x}" for n, it in enumerate(hashes)) or "-"
    is_new = fork == "amsterdam"
    rules = f"{'a' if is_new else 'o'}:{fixtures.SCHEDULES[fork]}:{chain_id:x}:{int(is_new)}"
    shown = lines.show_accounts(fixtures.read(fixtures.trie(state)))
    start = f"@ {rules} {rlp.encode(genesis.header).hex()} {given} {data.hex()} {wanted} {shown}"
    return f"{start} {name.replace(' ', '_')}~{seed}\n", seen


# What a test's own block may have used. execution-specs takes about two seconds for a million gas.
MOST_GAS = 5_000_000

# The hash of no requests
EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def in_file(task):
    """Lines from the tests of one file"""
    path, count, seed = task
    bases = []
    for name, test in json.loads(path.read_text()).items():
        forks = fixtures.NETWORKS.get(test.get("network"), ())
        if len(forks) != 1 or not test.get("blocks") or "expectException" in test["blocks"][0]:
            continue
        header = rlp.decode(bytes.fromhex(test["blocks"][0]["rlp"][2:]))[0]
        if int.from_bytes(header[10], "big") < MOST_GAS:
            bases.append((name, test, specification(forks[0]), forks[0]))
    found, seen = [], Counter()
    for n in range(count if bases else 0):
        random.seed(f"{seed} {path} {n}")
        line, counts = invented(random.choice(bases), f"{seed}.{n}")
        found.append(line)
        seen += counts
    return found, seen


def main():
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    files = sorted(path for folder in sys.argv[4:] for path in Path(folder).rglob("*.json"))
    # execution-specs takes long for the largest blocks, and for pairings on BLS12-381, which are Python there.
    slow = ("bls12", "point_evaluation")
    files = [path for path in files if not any(name in str(path) for name in (".meta", *slow))]
    files = [path for path in files if path.stat().st_size < 4_000_000]
    each = max(1, count // len(files))
    random.seed(seed)
    files = random.sample(files, min(len(files), count))
    seen = Counter()
    with Pool() as pool, open(out, "w") as file:
        for found, counts in pool.imap(in_file, [(path, each, seed) for path in files]):
            file.writelines(found)
            seen += counts
    for what, n in sorted(seen.items()):
        print(f"{n:7} {what}")


if __name__ == "__main__":
    sys.setrecursionlimit(50_000)
    threading.stack_size(512 * 2**20)
    work = threading.Thread(target=main)
    work.start()
    work.join()
