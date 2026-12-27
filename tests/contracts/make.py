"""Writes inputs for the precompiled contracts, and what Ethereum's own specification answers.

    python make.py OUT SPECS [COUNT [SEED]]

It runs the Osaka fork of https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with
its dependencies installed. SPECS is that repository's folder, where the official inputs are: all of those are used, and
then COUNT random ones for each contract, and a tenth as many from `hostile.py`, which are made to be hostile. Each line
is ADDRESS GAS INPUT RESULT, where RESULT is `fails`, or the gas that is left and the output.
"""

import json
import random
import sys
from hashlib import sha256
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from ethereum.forks.osaka.vm.exceptions import ExceptionalHalt
from ethereum.forks.osaka.vm.precompiled_contracts.mapping import PRE_COMPILED_CONTRACTS
from ethereum_types.bytes import Bytes
from ethereum_types.numeric import Uint

import hostile

out, specs = sys.argv[1], Path(sys.argv[2])
count = int(sys.argv[3]) if len(sys.argv) > 3 else 100
random.seed(int(sys.argv[4]) if len(sys.argv) > 4 else 1)

CONTRACTS = {int.from_bytes(place, "big"): contract for place, contract in PRE_COMPILED_CONTRACTS.items()}
PLENTY = 2**40


def run(address, gas, data):
    """What the specification says: the gas that is left and the output, or nothing"""
    evm = SimpleNamespace(message=SimpleNamespace(data=Bytes(data)), gas_left=Uint(gas), output=b"")
    try:
        CONTRACTS[address](evm)
    except ExceptionalHalt:
        return None
    return int(evm.gas_left), bytes(evm.output)


cases = []


def add(address, data, always=False):
    """Plans a case with enough gas, and now and then also with just enough and too little."""
    cases.append((address, bytes(data), always or random.random() < 0.2))


def answers(case):
    """The lines of a case"""
    address, data, exact = case
    found = run(address, PLENTY, data)
    gases = [PLENTY]
    if found is not None and exact:
        cost = PLENTY - found[0]
        gases += [cost] + ([cost - 1] if cost > 0 else [])
    lines = []
    for gas in gases:
        got = found if gas == PLENTY else run(address, gas, data)
        text = "fails" if got is None else f"{got[0]:x} {got[1].hex() or '-'}"
        lines.append((address, got is not None, f"{address:x} {gas:x} {data.hex() or '-'} {text}\n"))
    return lines


def word(n, size=32):
    return (n % 256**size).to_bytes(size, "big")


def cut(data):
    """Sometimes a little shorter or longer"""
    kind = random.randrange(12)
    if kind == 0:
        return data[: random.randrange(len(data) + 1)]
    if kind == 1:
        return data + random.randbytes(random.randrange(1, 40))
    return data


def spoil(data):
    """Sometimes with another byte somewhere"""
    if data and random.random() < 0.15:
        i = random.randrange(len(data))
        return data[:i] + random.randbytes(1) + data[i + 1 :]
    return data


# ---- Official inputs

OFFICIAL = {
    "eip7883_modexp_gas_increase": lambda _: 5,
    "eip7951_p256verify_precompiles": lambda _: 0x100,
    "eip4844_blobs": lambda _: 0x0A,
}
BLS = {"add_G1": 0x0B, "mul_G1": 0x0C, "msm_G1": 0x0C, "add_G2": 0x0D, "mul_G2": 0x0E, "msm_G2": 0x0E}
BLS |= {"pairing": 0x0F, "map_fp_": 0x10, "map_fp2_": 0x11}

kzg = []
for file in sorted((specs / "tests").glob("**/*.json")):
    folder = next((part for part in file.parts if part in OFFICIAL or part.startswith("eip2537")), None)
    if folder is None:
        continue
    if folder in OFFICIAL:
        address = OFFICIAL[folder](file)
    else:
        address = next(place for name, place in BLS.items() if name in file.name)
    for case in json.loads(file.read_text()):
        if address == 0x0A:
            given = case["input"]
            parts = [bytes.fromhex(given[name][2:]) for name in ("z", "y", "commitment", "proof")]
            data = b"\x01" + sha256(parts[2]).digest()[1:] + b"".join(parts)
            kzg.append(data)
        else:
            data = bytes.fromhex(case["Input"].removeprefix("0x"))
        add(address, data, always=True)
official = len(cases)

# ---- Random inputs

N1 = 2**256 - 0x14551231950B75FC4402DA1732FC9BEBF
P_BN = 21888242871839275222246405745257275088696311157297823662689037894645226208583
N_BN = 21888242871839275222246405745257275088548364400416034343698204186575808495617
P_BLS = int(
    "1a0111ea397fe69a4b1ba7b6434bacd764774b84f38512bf6730d2a0f6b0f6241eabfffeb153ffffb9feffffffffaaab", 16
)


def sometimes(often, *rare):
    return random.choice(rare) if random.random() < 0.15 else often


def signature():
    r = sometimes(random.getrandbits(256), 0, 1, N1 - 1, N1, 2**256 - 1)
    s = sometimes(random.getrandbits(256), 0, 1, N1 - 1, N1, N1 // 2, 2**256 - 1)
    v = sometimes(random.choice([27, 28]), 0, 1, 26, 29, 27 + 2**8, 28 + 2**255, random.getrandbits(256))
    return cut(random.randbytes(32) + word(v) + word(r) + word(s))


def text():
    return random.randbytes(random.choice([0, 1, 55, 56, 63, 64, 65, 119, 120, random.randrange(600)]))


def length():
    return random.choice([0, 1, 8, 31, 32, 33, random.randrange(70), random.randrange(70), random.randrange(300)])


def power():
    sizes = [length(), random.choice([0, 1, 2, 3, 32, random.randrange(50)]), length()]
    parts = [random.randbytes(size) for size in sizes]
    for i in range(3):
        kind = random.randrange(8)
        if kind == 0:
            parts[i] = bytes(sizes[i])
        elif kind == 1:
            parts[i] = word(random.randrange(4), sizes[i]) if sizes[i] else b""
        elif kind == 2:
            parts[i] = b"\xff" * sizes[i]
        elif kind == 3:
            zeros = random.randrange(sizes[i] + 1)
            parts[i] = parts[i][:zeros] + bytes(sizes[i] - zeros)
    if random.random() < 0.05:
        sizes[random.randrange(3)] = random.choice([1024, 1025, 2**64, 2**256 - 1])
    return cut(b"".join(word(size) for size in sizes) + b"".join(parts))


def compress():
    rounds = random.choice([0, 1, 9, 10, 11, 12, 13, random.randrange(60)])
    flag = sometimes(random.choice([0, 1]), 2, 255)
    data = word(rounds, 4) + random.randbytes(208) + bytes([flag])
    return cut(data) if random.random() < 0.3 else data


from py_ecc.optimized_bn128 import G1, G2, multiply, normalize  # noqa: E402


def bn1(k=None):
    if random.random() < 0.06:
        return sometimes(bytes(64), word(1) + word(1), word(P_BN) + word(2), word(1) + word(P_BN + 2))
    x, y = normalize(multiply(G1, k or random.randrange(1, N_BN)))
    return word(int(x)) + word(int(y))


def bn2(k=None):
    if random.random() < 0.04:
        return sometimes(bytes(128), random.randbytes(128))
    x, y = normalize(multiply(G2, k or random.randrange(1, N_BN)))
    return b"".join(word(int(n)) for point in (x, y) for n in (point.coeffs[1], point.coeffs[0]))


def bn_pairs():
    a, b = random.randrange(1, N_BN), random.randrange(1, N_BN)
    kind = random.randrange(4)
    if kind == 0:
        return cut(b"")
    if kind == 1:
        return cut(bn1() + bn2())
    return cut(bn1(a) + bn2(b) + bn1(N_BN - a * b % N_BN) + bn2(1))


def field():
    return bytes(16) + word(random.getrandbits(384) % P_BLS, 48)


def g1():
    if random.random() < 0.05:
        return bytes(128)
    if random.random() < 0.05:  # on the curve, and most likely not in the subgroup
        while True:
            x = random.randrange(P_BLS)
            y = pow(x**3 + 4, (P_BLS + 1) // 4, P_BLS)
            if y * y % P_BLS == (x**3 + 4) % P_BLS:
                return word(x, 64) + word(y, 64)
    return random.choice(G1S)


def g2():
    return bytes(256) if random.random() < 0.05 else random.choice(G2S)


def bls_negative(point):
    return point[:64] + word(-int.from_bytes(point[64:128], "big") % P_BLS, 64)


def bls_pairs():
    if random.random() < 0.5:
        return spoil(g1() + g2())
    a, b = g1(), g2()
    return spoil(a + b + bls_negative(a) + b)


def p256():
    key = ec.generate_private_key(ec.SECP256R1())
    message = random.randbytes(20)
    r, s = decode_dss_signature(key.sign(message, ec.ECDSA(hashes.SHA256())))
    digest = hashes.Hash(hashes.SHA256())
    digest.update(message)
    point = key.public_key().public_numbers()
    data = digest.finalize() + word(r) + word(s) + word(point.x) + word(point.y)
    return cut(spoil(data))


few = max(count // 10, 4)
G1S = [run(0x10, PLENTY, field())[1] for _ in range(few)]
G2S = [run(0x11, PLENTY, field() + field())[1] for _ in range(few)]
for address, make, times in [
    (0x01, signature, count),
    (0x02, text, count),
    (0x03, text, count),
    (0x04, text, count),
    (0x05, power, 5 * count),
    (0x06, lambda: cut(spoil(bn1() + bn1())), count),
    (0x07, lambda: cut(spoil(bn1() + word(sometimes(random.getrandbits(256), 0, 1, N_BN, 2**256 - 1)))), count),
    (0x08, bn_pairs, few),
    (0x09, compress, count),
    (0x0A, lambda: cut(spoil(random.choice(kzg))), few),
    (0x0B, lambda: cut(spoil(g1() + g1())), few),
    (0x0C, lambda: cut(spoil(b"".join(g1() + random.randbytes(32) for _ in range(random.randrange(4))))), few),
    (0x0D, lambda: cut(spoil(g2() + g2())), few),
    (0x0E, lambda: cut(spoil(b"".join(g2() + random.randbytes(32) for _ in range(random.randrange(4))))), few),
    (0x0F, bls_pairs, few),
    (0x10, lambda: cut(spoil(field())), few),
    (0x11, lambda: cut(spoil(field() + field())), few),
    (0x100, p256, count),
]:
    for _ in range(times):
        add(address, make())
for address, make in hostile.MAKERS.items():
    for _ in range(few):
        add(address, make())

kinds = {}
with Pool() as pool, open(out, "w") as file:
    for lines in pool.imap(answers, cases):
        for address, works, line in lines:
            file.write(line)
            kinds[address, works] = kinds.get((address, works), 0) + 1
print(f"{official} official inputs and {len(cases) - official} random ones, {sum(kinds.values())} cases with their gas")
for address in sorted(CONTRACTS):
    print(f"{address:#x}: {kinds.get((address, True), 0)} work, {kinds.get((address, False), 0)} fail")
