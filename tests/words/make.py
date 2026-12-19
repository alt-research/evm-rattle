"""Writes random and extreme cases for the words' operations, with results from Python's integers."""

import random
import sys

M = 2**256
random.seed(int(sys.argv[2]) if len(sys.argv) > 2 else 1)


def signed(x):
    return x - M if x >> 255 else x


def word():
    kind = random.randrange(8)
    if kind == 0:
        return random.choice([0, 1, 2, 3, 2**64 - 1, 2**64, 2**128 - 1, 2**128, 2**192, 2**255 - 1, 2**255, M - 1, M - 2])
    if kind == 1:
        # Digits that are all zeros or all ones are the hard ones for long division.
        return sum(random.choice([0, 1, 2**63, 2**64 - 1, 2**64 - 2]) << (64 * i) for i in range(4))
    if kind == 2:
        return (M - random.getrandbits(random.randrange(1, 257))) % M
    return random.getrandbits(random.randrange(1, 257))


def truncated(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def small():
    return random.choice([random.randrange(0, 300), word()])


def extend(k, x):
    if k > 30:
        return x
    bits = 8 * k + 8
    low = x % 2**bits
    return (low - 2**bits) % M if low >> (bits - 1) else low


OPS = {
    "add": lambda a, b, c: (a + b) % M,
    "mul": lambda a, b, c: a * b % M,
    "sub": lambda a, b, c: (a - b) % M,
    "div": lambda a, b, c: a // b if b else 0,
    "sdiv": lambda a, b, c: truncated(signed(a), signed(b)) % M if b else 0,
    "mod": lambda a, b, c: a % b if b else 0,
    "smod": lambda a, b, c: (signed(a) - signed(b) * truncated(signed(a), signed(b))) % M if b else 0,
    "addmod": lambda a, b, c: (a + b) % c if c else 0,
    "mulmod": lambda a, b, c: a * b % c if c else 0,
    "exp": lambda a, b, c: pow(a, b, M),
    "signextend": lambda a, b, c: extend(a, b),
    "lt": lambda a, b, c: int(a < b),
    "slt": lambda a, b, c: int(signed(a) < signed(b)),
    "eq": lambda a, b, c: int(a == b),
    "iszero": lambda a, b, c: int(a == 0),
    "and": lambda a, b, c: a & b,
    "or": lambda a, b, c: a | b,
    "xor": lambda a, b, c: a ^ b,
    "not": lambda a, b, c: M - 1 - a,
    "byte": lambda a, b, c: (b >> (8 * (31 - a))) & 255 if a < 32 else 0,
    "shl": lambda a, b, c: (b << a) % M if a < 256 else 0,
    "shr": lambda a, b, c: b >> a if a < 256 else 0,
    "sar": lambda a, b, c: (signed(b) >> min(a, 256)) % M,
    "clz": lambda a, b, c: 256 - a.bit_length(),
}

for name, op in OPS.items():
    for _ in range(int(sys.argv[1])):
        a = small() if name in ("signextend", "byte", "shl", "shr", "sar") else word()
        b, c = word(), word()
        if name == "eq" and random.random() < 0.3:
            b = a
        print(name, *(f"{x:x}" for x in (a, b, c, op(a, b, c))))
