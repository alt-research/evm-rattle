"""Writes contracts that try to make an EVM work as long as they can for their gas, for `worst`.

    python make.py OUT [GAS]

GAS is what each of them gets. By default that is the most that a transaction can have (EIP-7825).
"""

import sys

OUT = sys.argv[1]
GAS = int(sys.argv[2]) if len(sys.argv) > 2 else 1 << 24

NAMES = {
    "STOP": 0x00, "ADD": 0x01, "MUL": 0x02, "SUB": 0x03, "DIV": 0x04, "SDIV": 0x05, "MOD": 0x06, "SMOD": 0x07,
    "ADDMOD": 0x08, "MULMOD": 0x09, "EXP": 0x0A, "SIGNEXTEND": 0x0B, "LT": 0x10, "GT": 0x11, "SLT": 0x12, "SGT": 0x13,
    "EQ": 0x14, "ISZERO": 0x15, "AND": 0x16, "OR": 0x17, "XOR": 0x18, "NOT": 0x19, "BYTE": 0x1A, "SHL": 0x1B,
    "SHR": 0x1C, "SAR": 0x1D, "CLZ": 0x1E, "KECCAK256": 0x20, "ADDRESS": 0x30, "BALANCE": 0x31, "ORIGIN": 0x32,
    "CALLER": 0x33, "CALLVALUE": 0x34, "CALLDATALOAD": 0x35, "CALLDATASIZE": 0x36, "CALLDATACOPY": 0x37,
    "CODESIZE": 0x38, "CODECOPY": 0x39, "GASPRICE": 0x3A, "EXTCODESIZE": 0x3B, "EXTCODECOPY": 0x3C,
    "RETURNDATASIZE": 0x3D, "RETURNDATACOPY": 0x3E, "EXTCODEHASH": 0x3F, "BLOCKHASH": 0x40, "COINBASE": 0x41,
    "TIMESTAMP": 0x42, "NUMBER": 0x43, "PREVRANDAO": 0x44, "GASLIMIT": 0x45, "CHAINID": 0x46, "SELFBALANCE": 0x47,
    "BASEFEE": 0x48, "BLOBHASH": 0x49, "BLOBBASEFEE": 0x4A, "POP": 0x50, "MLOAD": 0x51, "MSTORE": 0x52,
    "MSTORE8": 0x53, "SLOAD": 0x54, "SSTORE": 0x55, "JUMP": 0x56, "JUMPI": 0x57, "PC": 0x58, "MSIZE": 0x59, "GAS": 0x5A,
    "JUMPDEST": 0x5B, "TLOAD": 0x5C, "TSTORE": 0x5D, "MCOPY": 0x5E, "PUSH0": 0x5F, "LOG0": 0xA0, "LOG1": 0xA1,
    "LOG2": 0xA2, "LOG3": 0xA3, "LOG4": 0xA4, "CREATE": 0xF0, "CALL": 0xF1, "CALLCODE": 0xF2, "RETURN": 0xF3,
    "DELEGATECALL": 0xF4, "CREATE2": 0xF5, "STATICCALL": 0xFA, "REVERT": 0xFD, "INVALID": 0xFE, "SELFDESTRUCT": 0xFF,
}
NAMES.update({f"DUP{n}": 0x7F + n for n in range(1, 17)})
NAMES.update({f"SWAP{n}": 0x8F + n for n in range(1, 17)})
ALL = 2**256 - 1


def asm(text):
    """The code for opcodes by their names, and for numbers, which are pushed"""
    out = bytearray()
    for part in text.split():
        if part in NAMES:
            out.append(NAMES[part])
        else:
            n = int(part, 0)
            size = max(1, (n.bit_length() + 7) // 8)
            out += bytes([0x5F + size]) + n.to_bytes(size, "big")
    return bytes(out)


def loop(body, first="", times=1):
    """Does something at first, then the rest over and over until the gas is used up"""
    start = asm(first)
    return start + b"\x5b" + asm(body) * times + asm(f"{len(start)} JUMP")


def keep(body, first="", times=1, low=60000):
    """The same, but it stops in time, so that nothing is undone"""
    start = asm(first)
    return start + b"\x5b" + asm(body) * times + asm(f"{low} GAS GT {len(start)} JUMPI STOP")


lines = []


def case(name, code, data=b"", accounts=(), gas=GAS):
    others = ",".join(f"{address:064x}:{its.hex()}" for address, its in accounts) or "-"
    lines.append(f"{name} {gas} {code.hex()} {data.hex()} {others}\n")


# ---- Opcodes that leave the stack as it was but for a POP, with operands that make them work hard
A, B, C = ALL, ALL // 3, (1 << 255) - 19
for op in "ADD MUL SUB DIV SDIV MOD SMOD SIGNEXTEND LT GT SLT SGT EQ AND OR XOR BYTE SHL SHR SAR".split():
    small = {"SIGNEXTEND": 3, "BYTE": 3, "SHL": 77, "SHR": 77, "SAR": 77}.get(op)
    for name, x, y in [(op, A if small is None else small, B)] + (
        [(op + "-128", A, (1 << 130) + 12345), (op + "-65", ALL - 1, (1 << 64) + 1)]
        if op in "DIV MOD SDIV SMOD".split() else []
    ):
        case(f"op-{name}", loop("DUP2 DUP2 " + op + " POP", f"{y} {x}", 200))
for op in ("ADDMOD", "MULMOD"):
    for name, m in (("", C), ("-129", (1 << 128) + 1), ("-193", (1 << 192) + 1), ("-64", (1 << 64) - 59)):
        case(f"op-{op}{name}", loop(f"DUP3 DUP3 DUP3 {op} POP", f"{m} {A} {A - 1}", 200))
for op in "ISZERO NOT CLZ".split():
    case(f"op-{op}", loop(f"DUP1 {op} POP", f"{B}", 200))
for size in (1, 8, 32):
    case(f"op-EXP-{size}", loop("DUP2 DUP2 EXP POP", f"{(1 << 8 * size) - 1} {A}", 200))
for op in """ADDRESS ORIGIN CALLER CALLVALUE CALLDATASIZE CODESIZE GASPRICE RETURNDATASIZE COINBASE TIMESTAMP NUMBER
             PREVRANDAO GASLIMIT CHAINID SELFBALANCE BASEFEE BLOBBASEFEE PC MSIZE GAS PUSH0""".split():
    case(f"op-{op}", loop(f"{op} POP", "", 200))
case("op-JUMPDEST", loop("JUMPDEST", "", 2000))
case("op-JUMP", loop("", ""))
case("op-PUSH32", loop(f"{ALL} POP", "", 200))
case("op-DUP16-SWAP16", loop("DUP16 SWAP16 POP", "1 " * 17, 200))
case("op-CALLDATALOAD", loop("PUSH0 CALLDATALOAD POP", "", 200), b"\xff" * 64)
case("op-CALLDATALOAD-far", loop(f"{ALL} CALLDATALOAD POP", "", 200), b"\xff" * 64)
case("op-BLOCKHASH", loop("800 BLOCKHASH POP", "", 200))
case("op-BLOBHASH", loop("0 BLOBHASH POP", "", 200))
case("op-MLOAD", loop("7 MLOAD POP", "1 64 MSTORE", 200))
case("op-MSTORE", loop("7 7 MSTORE", "1 64 MSTORE", 200))
case("op-MSTORE8", loop("7 7 MSTORE8", "1 64 MSTORE", 200))

# ---- Memory
case("memory-by-word", loop("DUP1 DUP1 MSTORE 32 ADD", "0", 100))
case("memory-by-byte-32", loop("0 DUP2 MSTORE8 32 ADD", "0", 100))
case("memory-by-page", loop("0 DUP2 MSTORE8 4096 ADD", "0", 100))
case("memory-at-once", asm("0 90000 32 MUL MSTORE STOP"))
for size in (32, 1024, 24576, 1 << 20):
    case(f"copy-MCOPY-{size}", loop(f"{size} 1 0 MCOPY", f"0 {size} MSTORE", 100))
    case(f"copy-CALLDATACOPY-{size}", loop(f"{size} 0 0 CALLDATACOPY", f"0 {size} MSTORE", 100), b"\xff" * size)
    case(f"copy-CALLDATACOPY-none-{size}", loop(f"{size} {ALL} 0 CALLDATACOPY", f"0 {size} MSTORE", 100))
    case(f"copy-CODECOPY-{size}", loop(f"{size} 0 0 CODECOPY", f"0 {size} MSTORE", 100))
    case(f"copy-EXTCODECOPY-{size}", loop(f"{size} 0 0 48879 EXTCODECOPY", f"0 {size} MSTORE", 100), b"",
         [(0xBEEF, b"\xfe" * 24576)])
for size in (0, 1, 32, 135, 136, 1024, 1 << 20):
    case(f"hash-KECCAK256-{size}", loop(f"{size} 0 KECCAK256 POP", f"0 {size} MSTORE", 100))
for topics in range(5):
    for size in (0, 32, 1024, 65536):
        case(f"log-LOG{topics}-{size}", loop("7 " * topics + f"{size} 0 LOG{topics}", f"0 {size} MSTORE", 50))

# ---- Tables
ADD_WIDE = "0x100000000000000000000000000000001000000000000000000000001 ADD"
FAR = 0x9E3779B97F4A7C15F39CC0605CEDC8341082276BF3A27251F86C6A11D0C18E95
for name, step in (("next", "1 ADD"), ("far", f"{FAR} ADD")):
    case(f"slots-TSTORE-{name}", loop(f"DUP1 DUP1 TSTORE {step}", "1", 100))
    case(f"slots-TLOAD-{name}", loop(f"DUP1 TLOAD POP {step}", "1", 100))
    case(f"slots-SLOAD-{name}", loop(f"DUP1 SLOAD POP {step}", "1", 100))
    case(f"slots-SSTORE-{name}", loop(f"DUP1 DUP1 SSTORE {step}", "1", 100))
    case(f"accounts-BALANCE-{name}", loop(f"DUP1 BALANCE POP {step}", "1000", 100))
    case(f"accounts-EXTCODEHASH-{name}", loop(f"DUP1 EXTCODEHASH POP {step}", "1000", 100))
case("slots-SLOAD-warm", loop("7 SLOAD POP", "7 7 SSTORE", 200))
case("slots-SSTORE-same", loop("7 7 SSTORE", "7 7 SSTORE", 200))
case("slots-SSTORE-warm", loop("GAS 7 SSTORE", "7 7 SSTORE", 200))
case("slots-SSTORE-flip", loop("0 7 SSTORE 7 7 SSTORE", "7 7 SSTORE", 200))
case("slots-TSTORE-same", loop("7 7 TSTORE", "", 200))
case("slots-TLOAD-same", loop("7 TLOAD POP", "7 7 TSTORE", 200))
case("accounts-BALANCE-warm", loop("48879 BALANCE POP", "", 200))
case("accounts-EXTCODESIZE-none", loop("48879 EXTCODESIZE POP", "", 200))
case("accounts-EXTCODECOPY-none", loop("0 0 0 48879 EXTCODECOPY", "", 200))

# Keys with the same hash under the fixed seed of `std::hash::FoldHasher`. The lowest digit is anything, and the next
# one is what makes the hash 0 after it. A contract can work them out for about 60 gas each.
SEED, MULTIPLIER = 0x243F6A8885A308D3, 0x9E3779B97F4A7C15 ^ 16
SAME_HASH = f"DUP1 {SEED} XOR {MULTIPLIER} MUL DUP1 64 SHR XOR {2**64 - 1} AND 64 SHL DUP2 OR"
case("collide-TSTORE", loop(f"{SAME_HASH} DUP1 TSTORE 1 ADD", "1", 100))
case("collide-TSTORE-not", loop(f"{SAME_HASH} NOT DUP1 TSTORE 1 ADD", "1", 100))
case("collide-SLOAD", loop(f"{SAME_HASH} SLOAD POP 1 ADD", "1", 100))
case("collide-SLOAD-not", loop(f"{SAME_HASH} NOT SLOAD POP 1 ADD", "1", 100))
case("collide-BALANCE", loop(f"{SAME_HASH} BALANCE POP 1 ADD", "1", 100))
case("collide-BALANCE-not", loop(f"{SAME_HASH} NOT BALANCE POP 1 ADD", "1", 100))

# ---- Calls. 0xbeef stops at once, 0xdead isn't there, and 0xcafe gives back its memory.
STOPS, GIVES, SPENDS = (0xBEEF, b"\x00"), (0xCAFE, asm("CALLDATASIZE PUSH0 RETURN")), (0xFADE, asm("INVALID"))
for op, value in (("CALL", "0 "), ("STATICCALL", ""), ("DELEGATECALL", ""), ("CALLCODE", "0 ")):
    case(f"calls-{op}", loop(f"0 0 0 0 {value}48879 GAS {op} POP", "", 100), b"", [STOPS])
case("calls-CALL-absent", loop("0 0 0 0 0 57005 GAS CALL POP", "", 100))
case("calls-CALL-value", loop("0 0 0 0 1 48879 GAS CALL POP", "", 100), b"", [STOPS])
case("calls-CALL-fails", loop("0 0 0 0 0 64222 1 CALL POP", "", 100), b"", [SPENDS])
for size in (1024, 32768, 1 << 20, 1700000):
    grow = f"0 {size} MSTORE"
    case(f"calls-input-{size}", loop(f"0 0 {size} 0 0 48879 GAS CALL POP", grow, 100), b"", [STOPS])
    case(f"calls-input-poor-{size}", loop(f"0 0 {size} 0 {ALL} 48879 GAS CALL POP", grow, 100), b"", [STOPS])
    case(f"calls-input-ecrecover-{size}", loop(f"0 0 {size} 0 0 1 GAS CALL POP", grow, 100))
    case(f"calls-input-bn-add-{size}", loop(f"0 0 {size} 0 0 6 GAS CALL POP", grow, 100))
    case(f"calls-output-place-{size}", loop(f"{size} 0 0 0 0 48879 GAS CALL POP", grow, 100), b"", [STOPS])
    case(f"calls-give-back-{size}", loop(f"0 0 {size} 0 0 51966 GAS CALL POP", grow, 100), b"", [GIVES])
# Calls itself with all of its input until 1,024 frames wait, or the gas is used up
case("calls-deep", loop("0 0 0 0 0 ADDRESS GAS CALL POP", "", 1))
case("calls-deep-input", loop("0 0 CALLDATASIZE 0 0 ADDRESS GAS CALL POP", "CALLDATASIZE 0 0 CALLDATACOPY", 1),
     b"\xff" * 65536)
# Each of many frames holds memory while the ones above it run, or what they gave back.
for size in (16384, 65536):
    case(f"calls-deep-memory-{size}", loop("0 0 0 0 0 ADDRESS GAS CALL POP", f"0 {size} MSTORE", 1))
    case(f"calls-deep-returns-{size}", asm(f"0 0 0 0 0 ADDRESS GAS CALL POP {size} 0 RETURN"))
# Large code, all of it to be looked through for jumps
case("calls-large-code", loop("0 0 0 0 0 43690 GAS CALL POP", "", 100), b"",
     [(0xAAAA, asm("4 JUMP") + b"\x5b\x5b\0" + b"\x5b" * 24570)])
# What a transaction or its whole block has to remember, since nothing is undone
case("keeps-SSTORE", keep("GAS 7 SSTORE", "7 7 SSTORE", 200))
case("keeps-SSTORE-flip", keep("0 7 SSTORE 7 7 SSTORE", "7 7 SSTORE", 100))
case("keeps-TSTORE", keep("DUP1 DUP1 TSTORE 1 ADD", "1", 200))
case("keeps-SLOAD", keep("DUP1 SLOAD POP 1 ADD", "1", 20))
case("keeps-LOG0", keep("0 0 LOG0", "", 100))
case("keeps-CALL-value", keep("0 0 0 0 1 48879 GAS CALL POP", "", 5, 100000), b"", [STOPS])
for count in (10, 100, 1000):
    # A call that changes many places, and then undoes all of it
    body = loop(f"DUP1 DUP1 TSTORE 1 ADD DUP1 {count} LT ISZERO", "1", 1)
    undoes = asm("1") + b"\x5b" + asm(f"DUP1 DUP1 TSTORE 1 ADD DUP1 {count} GT 2 JUMPI 0 0 REVERT")
    case(f"calls-revert-{count}", loop("0 0 0 0 0 43981 GAS CALL POP", "", 100), b"", [(0xABCD, undoes)])

# ---- Creations
for size in (0, 1024, 49152):
    case(f"creates-stop-{size}", loop(f"{size} 0 0 CREATE POP", f"0 {size} MSTORE", 20))
    case(f"creates-jumpdests-{size}", loop(f"{size} 0 0 CREATE POP", f"{int('5b' * 32, 16)} {size} MSTORE", 20))
    case(f"creates-salted-{size}", loop(f"GAS {size} 0 0 CREATE2 POP", f"0 {size} MSTORE", 20))
for size in (1, 1024, 24576):
    first = asm(f"{size} 0 RETURN")
    word = int.from_bytes(first.ljust(32, b"\0"), "big")
    case(f"creates-code-{size}", loop("32 0 0 CREATE POP", f"{word} 0 MSTORE", 20))
    destroys = int.from_bytes(asm("ADDRESS SELFDESTRUCT").ljust(32, bytes(1)), "big")
    case(f"creates-code-{size}-destroyed", loop("32 0 0 CREATE POP", f"{destroys} 0 MSTORE", 20))
case("creates-then-poor", loop(f"0 0 {ALL} CREATE POP", "", 20))

with open(OUT, "w") as file:
    file.writelines(lines)
print(len(lines), "contracts")
