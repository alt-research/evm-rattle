"""Inputs for the precompiled contracts on curves, made to be hostile: edges of the ranges, points of small order, points
at infinity among others, equal and opposite points, products of pairings that are one or just miss it.

    python hostile.py OUT COUNT [SEED]

writes COUNT of them for each contract as lines ADDRESS GAS INPUT, without answers, for a program that works those out.
`make.py` takes some of them too, and answers them by execution-specs. Only the constants of the two isogenies come from
py_ecc.
"""

import random
import sys
from functools import cache
from hashlib import sha256

from py_ecc.optimized_bls12_381 import constants as iso

# ---- Numbers modulo a prime, and c0 + c1 u, where u u is minus one


class Prime:
    zero, one = 0, 1

    def __init__(self, p):
        self.p = p

    def add(self, a, b):
        return (a + b) % self.p

    def sub(self, a, b):
        return (a - b) % self.p

    def mul(self, a, b):
        return a * b % self.p

    def inv(self, a):
        return pow(a, -1, self.p)

    def of(self, n):
        return n % self.p

    def sqrt(self, a):
        root = pow(a, (self.p + 1) // 4, self.p)
        return root if root * root % self.p == a % self.p else None

    def any(self):
        return random.randrange(self.p)

    def is_odd(self, a):
        return a % 2 == 1


class Pairs:
    zero, one = (0, 0), (1, 0)

    def __init__(self, p):
        self.p, self.base = p, Prime(p)

    def add(self, a, b):
        return (a[0] + b[0]) % self.p, (a[1] + b[1]) % self.p

    def sub(self, a, b):
        return (a[0] - b[0]) % self.p, (a[1] - b[1]) % self.p

    def mul(self, a, b):
        return (a[0] * b[0] - a[1] * b[1]) % self.p, (a[0] * b[1] + a[1] * b[0]) % self.p

    def inv(self, a):
        norm = pow(a[0] * a[0] + a[1] * a[1], -1, self.p)
        return a[0] * norm % self.p, -a[1] * norm % self.p

    def of(self, n):
        return n % self.p, 0

    def sqrt(self, a):
        f, p = self.base, self.p
        if a[1] == 0:
            root = f.sqrt(a[0])
            return (root, 0) if root is not None else (0, f.sqrt(-a[0] % p))
        norm = f.sqrt((a[0] * a[0] + a[1] * a[1]) % p)
        if norm is None:
            return None
        half = pow(2, -1, p)
        for sign in (norm, -norm):
            c0 = f.sqrt((a[0] + sign) * half % p)
            if c0:
                root = c0, a[1] * half * pow(c0, -1, p) % p
                if self.mul(root, root) == a:
                    return root
        return None

    def any(self):
        return random.randrange(self.p), random.randrange(self.p)

    def is_odd(self, a):
        return a[0] % 2 == 1 if a[0] else a[1] % 2 == 1


# ---- Curves y^2 = x^3 + a x + b. None is infinity.


class Curve:
    def __init__(self, f, a, b, order, cofactor):
        self.f, self.a, self.b, self.order, self.cofactor = f, a, b, order, cofactor

    def right(self, x):
        f = self.f
        return f.add(f.mul(f.add(f.mul(x, x), self.a), x), self.b)

    def add(self, p, q):
        f = self.f
        if p is None or q is None:
            return q if p is None else p
        if p[0] == q[0]:
            if p[1] != q[1] or p[1] == f.zero:
                return None
            xx = f.mul(p[0], p[0])
            slope = f.mul(f.add(f.add(xx, f.add(xx, xx)), self.a), f.inv(f.add(p[1], p[1])))
        else:
            slope = f.mul(f.sub(q[1], p[1]), f.inv(f.sub(q[0], p[0])))
        x = f.sub(f.sub(f.mul(slope, slope), p[0]), q[0])
        return x, f.sub(f.mul(slope, f.sub(p[0], x)), p[1])

    def neg(self, p):
        return p and (p[0], self.f.sub(self.f.zero, p[1]))

    def mul(self, p, k):
        found = None
        for digit in bin(k)[2:]:
            found = self.add(found, found)
            if digit == "1":
                found = self.add(found, p)
        return found

    def any(self):
        """A point of the curve, most likely outside of the subgroup if there is a cofactor"""
        while True:
            x = self.f.any()
            y = self.f.sqrt(self.right(x))
            if y is not None:
                return x, random.choice([y, self.f.sub(self.f.zero, y)])

    @cache
    def small(self, i):
        """A few points of small order, or None where there is no cofactor"""
        k = self.cofactor
        if k == 1:
            return None
        state = random.getstate()
        random.seed(i)
        found = self.mul(self.any(), self.order)
        random.setstate(state)
        if i % 3 == 0:
            return found
        # Of the order of one of the small primes in the cofactor, or of its product with others
        for prime in (2, 3, 11, 13, 23, 2713, 10069, 10177, 11953):
            while k % prime == 0:
                k //= prime
                low = self.mul(found, k)
                if low is not None and i % 2:
                    return low
        return found


P_BN = 21888242871839275222246405745257275088696311157297823662689037894645226208583
N_BN = 21888242871839275222246405745257275088548364400416034343698204186575808495617
P = 0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFAAAB
R = 0x73EDA753299D7D483339D80809A1D80553BDA402FFFE5BFEFFFFFFFF00000001
X = -0xD201000000010000
H1 = (X - 1) ** 2 // 3
H2 = (X**8 - 4 * X**7 + 5 * X**6 - 4 * X**4 + 6 * X**3 - 4 * X**2 - 4 * X + 13) // 9

F1, F2 = Prime(P), Pairs(P)
B1, B2 = Prime(P_BN), Pairs(P_BN)
E1, E2 = Curve(F1, 0, 4, R, H1), Curve(F2, (0, 0), (4, 4), R, H2)
C1 = Curve(B1, 0, 3, N_BN, 1)
C2 = Curve(B2, (0, 0), B2.mul((3, 0), B2.inv((9, 1))), N_BN, 2 * P_BN - N_BN)
G1 = (
    0x17F1D3A73197D7942695638C4FA9AC0FC3688C4F9774B905A14E3A3F171BAC586C55E83FF97A1AEFFB3AF00ADB22C6BB,
    0x08B3F481E3AAA0F1A09E30ED741D8AE4FCF5E095D5D00AF600DB18CB2C04B3EDD03CC744A2888AE40CAA232946C5E7E1,
)
G2 = (
    (
        0x024AA2B2F08F0A91260805272DC51051C6E47AD4FA403B02B4510B647AE3D1770BAC0326A805BBEFD48056C8C121BDB8,
        0x13E02B6052719F607DACD3A088274F65596BD0D09920B61AB5DA61BBDC7F5049334CF11213945D57E5AC7D055D042B7E,
    ),
    (
        0x0CE5D527727D6E118CC9CDC6DA2E351AADFD9BAA8CBDD3A76D429A695160D12C923AC9CC3BACA289E193548608B82801,
        0x0606C4A02EA734CC32ACD2B02BC28B99CB3E287E85A763AF267492AB572E99AB3F370D275CEC1DA1AAA9075FF05F79BE,
    ),
)
Q1 = (1, 2)
Q2 = (
    (
        10857046999023057135944570762232829481370756359578518086990519993285655852781,
        11559732032986387107991004021392285783925812861821192530917403151452391805634,
    ),
    (
        8495653923123431417604973247489272438418190587263600148770280649306958101930,
        4082367875863433681332203403145435568316851327593401208105741076214120093531,
    ),
)


@cache
def multiple(curve, k):
    """k times the generator"""
    return curve.mul({E1: G1, E2: G2, C1: Q1, C2: Q2}[curve], k % curve.order)


KEYS = 24


def key(curve):
    """A number whose multiple of the generator is likely kept already, so that points are cheap and often meet"""
    return random.choice([1, 2, 3, curve.order - 1, curve.order - 2, *range(5, 5 + KEYS)]) * random.choice([1, 1, 7919])


# ---- Encodings


def number(n, size):
    return (n % 256**size).to_bytes(size, "big")


def flat(coordinate):
    return coordinate if isinstance(coordinate, tuple) else (coordinate,)


def written(curve, point):
    """A point's bytes. BN254 has 32 for each number and c1 first, and BLS12-381 64 and c0 first."""
    size, parts = (32, -1) if curve in (C1, C2) else (64, 1)
    if point is None:
        return bytes(size * (2 if curve in (C1, E1) else 4))
    return b"".join(number(n, size) for c in point for n in flat(c)[::parts])


def bent(curve, data):
    """The same numbers, with one of them changed so that it is no longer valid, or no longer the same point"""
    size, p = (32, P_BN) if curve in (C1, C2) else (64, P)
    at = random.randrange(len(data) // size) * size
    n = int.from_bytes(data[at : at + size], "big")
    n = random.choice(
        [n + p, n + 2 * p, p, p - 1, p + 1, 0, 1, n + 1, n - 1, p - n, n ^ 1, 256**size - 1, n + 2**381]
        + [n | 1 << (8 * size - 1), n + 2 ** (8 * size - 128), 2**256 - 1, 2**384 - 1, n ^ 1 << random.randrange(8 * size)]
    )
    return data[:at] + number(n, size) + data[at + size :]


def point(curve):
    kind = random.randrange(20)
    if kind < 3:
        return written(curve, None)
    if kind == 3:
        return written(curve, curve.any())
    if kind == 4 and curve.cofactor > 1:
        return written(curve, curve.small(random.randrange(40)))
    if kind == 5 and curve.cofactor > 1:
        return written(curve, curve.add(multiple(curve, key(curve)), curve.small(random.randrange(40))))
    if kind == 6:
        return bent(curve, written(curve, multiple(curve, key(curve))))
    if kind == 7:
        return bent(curve, written(curve, None))
    if kind == 8:
        # The coordinates the wrong way round
        data = written(curve, multiple(curve, key(curve)))
        half = len(data) // 2
        return data[half:] + data[:half]
    return written(curve, multiple(curve, key(curve)))


def sized(data):
    """Rarely with the wrong length"""
    kind = random.randrange(60)
    if kind == 0:
        return data[:-1]
    if kind == 1:
        return data + bytes(random.choice([1, 32, 64, 128]))
    if kind == 2:
        return data[: random.randrange(len(data) + 1)]
    return data


def factor(order):
    return random.choice(
        [0, 1, 2, 3, order - 1, order, order + 1, 2 * order, 2**256 - 1, 2**255, 2**128, (order + 1) // 2]
        + [random.getrandbits(256), random.getrandbits(256), random.getrandbits(64), 2**256 - order]
    ) % 2**256


# ---- Pairings


def pairing(one, two):
    """Pairs whose product is one, or is not, or that aren't all points"""
    n = one.order
    pairs = []
    total = 0
    for _ in range(random.choice([0, 1, 1, 2, 2, 3, 4])):
        kind = random.randrange(5)
        if kind == 0:
            pairs.append(random.choice([(0, key(two)), (key(one), 0), (0, 0)]))
        elif kind == 1:
            a, b = key(one), key(two)
            pairs += random.choice([[(a, b), (n - a % n, b)], [(a, b), (a, n - b % n)], [(a, b), (a, b)]])
        else:
            pairs.append((key(one), key(two)))
    total = sum(a * b for a, b in pairs) % n
    kind = random.randrange(4)
    if kind < 2 and total:
        pairs.append(random.choice([(n - total, 1), (total, n - 1)]))
    elif kind == 2:
        pairs.append(((1 - total) % n, 1))
    random.shuffle(pairs)
    parts = [[written(one, multiple(one, a)), written(two, multiple(two, b))] for a, b in pairs]
    if random.random() < 0.4:
        # One that may not be a point of the group, beside infinity or anything
        side = random.randrange(2)
        pair = [point(one) if random.random() < 0.3 else written(one, None), written(two, None)]
        pair[side] = point((one, two)[side])
        parts.insert(random.randrange(len(parts) + 1), pair)
    return sized(b"".join(a + b for a, b in parts))


# ---- Maps to BLS12-381: numbers that lead to a given point of the curve before the isogeny


def plain(value):
    return tuple(int(n) for n in value.coeffs) if hasattr(value, "coeffs") else int(value)


A1, A2 = Curve(F1, plain(iso.ISO_11_A), plain(iso.ISO_11_B), R, H1), Curve(F2, plain(iso.ISO_3_A), plain(iso.ISO_3_B), R, H2)
Z = {A1: plain(iso.ISO_11_Z), A2: plain(iso.ISO_3_Z)}


def leading_to(curve, target):
    """All numbers that the map of Shallue, van de Woestijne and Ulas sends to this point or its negative"""
    f, z = curve.f, Z[curve]
    half = f.inv(f.of(2))
    k = f.mul(f.sub(f.zero, f.mul(curve.a, target[0])), f.inv(curve.b))
    found = []
    # The first candidate: t^2 + t = 1 / (k - 1), and the second: t^2 + (1 - k) t + (1 - k) = 0, where t is z u^2
    equations = []
    if k != f.one:
        equations.append((f.one, f.sub(f.zero, f.inv(f.sub(k, f.one)))))
    equations.append((f.sub(f.one, k), f.sub(f.one, k)))
    for b, c in equations:
        root = f.sqrt(f.sub(f.mul(b, b), f.mul(f.of(4), c)))
        if root is None:
            continue
        for sign in (root, f.sub(f.zero, root)):
            t = f.mul(f.sub(sign, b), half)
            u = f.sqrt(f.mul(t, f.inv(z)))
            if u is not None:
                found += [u, f.sub(f.zero, u)]
    return found


@cache
def special(which):
    """Numbers for which a step of the map is out of the ordinary"""
    state = random.getstate()
    random.seed(which)
    curve = (A1, A2)[which]
    f = curve.f
    found = [f.zero, f.one, f.sub(f.zero, f.one)]
    root = f.sqrt(f.sub(f.zero, f.inv(Z[curve])))
    if root is not None:  # z u^2 is minus one
        found += [root, f.sub(f.zero, root)]
    # Points that clearing the cofactor sends to infinity, and those in the isogeny's kernel among them
    torsion = [curve.mul(curve.any(), R) for _ in range(12)]
    if which == 0:
        bases = [curve.mul(t, H1 // 121) for t in torsion]
        bases = [b if curve.mul(b, 11) is None else curve.mul(b, 11) for b in bases if b is not None]
        for i in range(11):
            for j in range(11):
                torsion.append(curve.add(curve.mul(bases[0], i), curve.mul(bases[1], j)))
    for t in torsion:
        if t is not None:
            found += leading_to(curve, t)
    random.setstate(state)
    return found


def mapped(which):
    f = (F1, F2)[which]
    kind = random.randrange(8)
    if kind < 3:
        u = flat(random.choice(special(which)))
    elif kind == 3:
        u = tuple(random.choice([0, 1, 2, P - 1, P - 2, (P - 1) // 2, (P + 1) // 2, F1.any()]) for _ in range(which + 1))
    elif kind == 4:
        return sized(bent(E1, b"".join(number(n, 64) for n in flat(f.any()))))
    else:
        u = flat(f.any())
    return sized(b"".join(number(n, 64) for n in u))


# ---- The value of a blob's polynomial

# The secret of the setup times the generator of G1, for polynomials a X + b
TAU_G1 = bytes.fromhex(
    "ad3eb50121139aa34db1d545093ac9374ab7bca2c0f3bf28e27c8dcd8fc7cb42d25926fc0c97b336e9f0fb35e5a04c81"
)


def compressed(p):
    if p is None:
        return b"\xc0" + bytes(47)
    return bytes([(p[0] >> 376) | 0x80 | (0x20 if p[1] > (P - 1) // 2 else 0)]) + number(p[0], 47)


def expanded(data):
    x = int.from_bytes(data, "big") % 2**381
    y = F1.sqrt(E1.right(x))
    return x, y if (y > (P - 1) // 2) == bool(data[0] & 0x20) else P - y


@cache
def of_tau(a):
    return E1.mul(expanded(TAU_G1), a)


def bent_point(data):
    """Another encoding, mostly one that isn't allowed"""
    kind = random.randrange(8)
    if kind == 0:
        return bytes([data[0] & 0x1F | random.randrange(8) << 5]) + data[1:]
    if kind == 1:
        return bytes([random.randrange(8) << 5]) + bytes(47)
    if kind == 2:
        return bytes([random.randrange(8) << 5]) + bytes(46) + b"\x01"
    if kind == 3:  # below 2^381, but not below P
        n = random.randrange(2**381 - P)
        return bytes([(n + P) >> 376 | random.choice([0x80, 0xA0])]) + number(n + P, 47)
    if kind == 4:  # not in the subgroup, or of small order
        return compressed(random.choice([(0, 2), (0, P - 2), E1.any(), E1.small(random.randrange(40))]))
    if kind == 5:
        i = random.randrange(48)
        return data[:i] + bytes([data[i] ^ 1 << random.randrange(8)]) + data[i + 1 :]
    if kind == 6:
        return compressed(E1.neg(expanded(data))) if data[0] & 0x40 == 0 else data
    return compressed(multiple(E1, key(E1)))


def evaluation():
    # The polynomial a X + b: its value is a z + b, and the proof is a G1 for any z.
    a, b = random.choice([0, 1, R - 1, *range(2, 12)]), random.choice([0, 1, R - 1, *range(2, 12)])
    z = random.choice([0, 1, R - 1, random.randrange(R)])
    commitment = compressed(E1.add(of_tau(a), multiple(E1, b)))
    parts = [number(z, 32), number((a * z + b) % R, 32), commitment, compressed(multiple(E1, a))]
    if random.random() < 0.5:
        i = random.randrange(4)
        if i < 2:
            n = int.from_bytes(parts[i], "big")
            parts[i] = number(random.choice([n + R, R, R + 1, R - 1, n + 1, 0, 2**256 - 1, R - n]), 32)
        else:
            parts[i] = bent_point(parts[i])
    digest = b"\x01" + sha256(parts[2]).digest()[1:]
    if random.random() < 0.06:
        digest = random.choice([b"\x00" + digest[1:], b"\x02" + digest[1:], digest[:-1] + bytes([digest[-1] ^ 1]), bytes(32)])
    return sized(digest + b"".join(parts))


# ---- Sums


def sums(curve):
    """Two points, which are often equal or opposite"""
    a = point(curve)
    kind = random.randrange(6)
    if kind == 0:
        return sized(a + a)
    if kind == 1:
        k = key(curve)
        return sized(written(curve, multiple(curve, k)) + written(curve, curve.neg(multiple(curve, k))))
    if kind == 2 and curve.cofactor > 1:
        t = curve.small(random.randrange(40))
        return sized(written(curve, t) + written(curve, random.choice([t, curve.neg(t), curve.add(t, t)])))
    return sized(a + point(curve))


def products(curve):
    parts = []
    for _ in range(random.choice([0, 1, 1, 2, 3, 5])):
        k, n = key(curve), factor(curve.order)
        kind = random.randrange(6)
        p = written(curve, multiple(curve, k))
        if kind == 0:
            p = point(curve)
        parts.append(p + number(n, 32))
        if kind == 1:  # the same with the opposite point, or the opposite number
            parts.append(written(curve, curve.neg(multiple(curve, k))) + number(n, 32))
        if kind == 2:
            parts.append(p + number(curve.order - n % curve.order, 32))
    random.shuffle(parts)
    return sized(b"".join(parts))


# ---- Signatures on P-256 whose sum has an x between the order and the prime, and others at the edges

P_R1 = 2**256 - 2**224 + 2**192 + 2**96 - 1
N_R1 = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
B_R1 = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
R1 = Curve(Prime(P_R1), P_R1 - 3, B_R1, N_R1, 1)
G_R1 = (
    0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
    0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
)


def p256():
    u1, u2 = random.choice([0, 1, random.randrange(N_R1)]), random.randrange(1, N_R1)
    kind = random.randrange(6)
    if kind < 2:  # x is n + j, so r is the small j
        while True:
            x = N_R1 + random.randrange(1, 2**100) if kind else random.randrange(1, 2**100)
            y = R1.f.sqrt(R1.right(x))
            if y is not None:
                break
        target = x, y
    elif kind == 2:
        target = None
    else:
        target = R1.any()
    # u1 G + u2 Q is the target
    q = R1.mul(R1.add(target, R1.neg(R1.mul(G_R1, u1) if u1 else None)), pow(u2, -1, N_R1))
    if q is None:
        q = 0, 0
    r = target[0] % N_R1 if target else random.randrange(N_R1)
    s = r * pow(u2, -1, N_R1) % N_R1
    parts = [u1 * s % N_R1, r, s, *q]
    if random.random() < 0.35:
        i = random.randrange(5)
        n = parts[i]
        parts[i] = random.choice([0, 1, N_R1, N_R1 - 1, N_R1 - n % N_R1, n + N_R1, n + P_R1, P_R1, P_R1 - n, 2**256 - 1, n + 1])
    return sized(b"".join(number(n, 32) for n in parts))


# ---- Recovery on secp256k1

P_K1 = 2**256 - 2**32 - 977
N_K1 = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
K1 = Curve(Prime(P_K1), 0, 7, N_K1, 1)


def recovery():
    kind = random.randrange(5)
    r = random.choice([0, 1, N_K1 - 1, N_K1, P_K1, 2**256 - 1, K1.any()[0], K1.any()[0], K1.any()[0]])
    s = random.choice([0, 1, N_K1 // 2, N_K1 // 2 + 1, N_K1 - 1, N_K1, 2**256 - 1, random.getrandbits(256), random.getrandbits(256)])
    v = random.choice([27, 28, 27, 28, 27, 28, 0, 1, 26, 29, 30, 27 + 2**8, 28 + 2**248, 27 + 2**64])
    digest = random.choice([0, N_K1, N_K1 - 1, 2**256 - 1, random.getrandbits(256), random.getrandbits(256)])
    if kind == 0:  # R is the generator, up to its sign, and s is the hash or its negative, so the key may be infinity
        r = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
        s = random.choice([digest % N_K1, -digest % N_K1])
    data = number(digest, 32) + number(v, 32) + number(r, 32) + number(s, 32)
    return data[: random.randrange(129)] if random.random() < 0.05 else data + bytes(random.choice([0, 0, 0, 7]))


# ---- Modular exponentiation


def power():
    def size():
        return random.choice([0, 1, 2, 7, 8, 9, 31, 32, 33, 40, 63, 64, 65, 127, 128, 129, 255, 256, 257, random.randrange(400)])

    def shaped(n):
        if n == 0:
            return b""
        kind = random.randrange(10)
        if kind == 0:
            return bytes(n)
        if kind == 1:
            return number(1, n)
        if kind == 2:
            return b"\xff" * n
        if kind == 3:
            return number(1 << random.randrange(8 * n), n)
        if kind == 4:
            return number((1 << random.randrange(8 * n)) - 1, n)
        if kind == 5:
            zeros = random.randrange(n)
            return bytes(zeros) + random.randbytes(n - zeros)
        if kind == 6:
            zeros = random.randrange(n)
            return random.randbytes(n - zeros) + bytes(zeros)
        return random.randbytes(n)

    base, modulus = shaped(size()), shaped(size())
    exponent = shaped(random.choice([0, 1, 2, 31, 32, 33, 34, 40, 64]))
    kind = random.randrange(10)
    if kind == 0:  # the base is the modulus, next to it, or a multiple
        n = int.from_bytes(modulus, "big")
        n = random.choice([n, n - 1 if n else 0, n + 1, 2 * n])
        base = number(n, len(modulus) + 1)
    lengths = [len(base), len(exponent), len(modulus)]
    data = base + exponent + modulus
    if kind == 1:
        lengths[random.randrange(3)] = random.choice([1023, 1024, 1025, 2**16, 2**32, 2**64 - 1, 2**64, 2**255, 2**256 - 1])
        if max(lengths) <= 1024:
            data = data[: random.randrange(len(data) + 1)]
    head = b"".join(number(n, 32) for n in lengths)
    if kind == 2:
        whole = head + data
        return whole[: random.randrange(len(whole) + 1)]
    return head + data


MAKERS = {
    0x01: recovery,
    0x05: power,
    0x06: lambda: sums(C1),
    0x07: lambda: sized(point(C1) + number(factor(N_BN), 32)),
    0x08: lambda: pairing(C1, C2),
    0x0A: evaluation,
    0x0B: lambda: sums(E1),
    0x0C: lambda: products(E1),
    0x0D: lambda: sums(E2),
    0x0E: lambda: products(E2),
    0x0F: lambda: pairing(E1, E2),
    0x10: lambda: mapped(0),
    0x11: lambda: mapped(1),
    0x100: p256,
}


def lines(job):
    address, count, seed = job
    random.seed(f"{seed} {address}")
    return "".join(f"{address:x} 10000000000 {MAKERS[address]().hex() or '-'}\n" for _ in range(count))


if __name__ == "__main__":
    from multiprocessing import Pool

    out, count = sys.argv[1], int(sys.argv[2])
    seed = sys.argv[3] if len(sys.argv) > 3 else "1"
    chosen = [int(a, 16) for a in sys.argv[4:]] or list(MAKERS)
    jobs = [(address, count // 16, f"{seed} {i}") for address in chosen for i in range(16)]
    with Pool() as pool, open(out, "w") as file:
        for text in pool.imap(lines, jobs):
            file.write(text)
