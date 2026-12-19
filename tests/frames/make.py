"""Writes random contracts, and what Ethereum's own specification says that each one does.

    python make.py OUT [COUNT [SEED]]

It runs the Osaka fork of https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with
its dependencies installed. No contract here calls or creates another, since `evm` can't do that yet.
"""

import random
import sys

from ethereum.crypto.hash import Hash32, keccak256
from ethereum.forks.osaka.state_tracker import (
    BlockState,
    TransactionState,
    destroy_storage,
    get_account,
    get_storage,
    mark_account_created,
)
from ethereum.forks.osaka.vm import BlockEnvironment, Message, TransactionEnvironment
from ethereum.forks.osaka.vm.exceptions import Revert
from ethereum.forks.osaka.vm.gas import calculate_blob_gas_price
from ethereum.forks.osaka.vm.instructions import Ops
from ethereum.forks.osaka.vm.interpreter import process_message
from ethereum.state import Account
from ethereum_types.bytes import Bytes, Bytes20, Bytes32
from ethereum_types.numeric import U64, U256, Uint

out = sys.argv[1]
count = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
random.seed(int(sys.argv[3]) if len(sys.argv) > 3 else 1)

# The accounts: the contract, one with code, one with only a balance, one that isn't there, and the sender
SELF, CODED, RICH, ABSENT, ORIGIN = 0xAA << 152, 0xBB, 2**160 - 1, 0xDD << 80, 0xEE
KNOWN = [SELF, CODED, RICH, ABSENT, ORIGIN]
OTHER_CODE = bytes.fromhex("6001600055600a60005260206000f3fe5b")
NUMBER, EXCESS = 1000, 90_000_000
KEYS = range(8)
CALLS = {0xF0, 0xF1, 0xF2, 0xF4, 0xF5, 0xFA}


def address(n):
    return Bytes20(n.to_bytes(20, "big"))


def word(n):
    return Bytes32(n.to_bytes(32, "big"))


class Before:
    """The state before the transaction"""

    def __init__(self, code, storage):
        self.codes, self.accounts, self.storage = {}, {}, storage
        for name, nonce, balance, its in [
            (SELF, 1, 1000, code),
            (CODED, 1, 5, OTHER_CODE),
            (RICH, 0, 7, b""),
            (ORIGIN, 3, 10**18, b""),
        ]:
            self.codes[keccak256(its)] = Bytes(its)
            self.accounts[address(name)] = Account(
                nonce=Uint(nonce), balance=U256(balance), code_hash=keccak256(its)
            )

    def get_account_optional(self, a):
        return self.accounts.get(a)

    def get_storage(self, a, key):
        return U256(self.storage.get(int.from_bytes(key, "big"), 0) if a == address(SELF) else 0)

    def get_code(self, code_hash):
        return self.codes[code_hash]


# ---- Random contracts

# How many words an opcode takes and gives
SHAPE = {}
for names, takes, gives in [
    ("ADD MUL SUB DIV SDIV MOD SMOD EXP SIGNEXTEND LT GT SLT SGT EQ AND OR XOR BYTE SHL SHR SAR", 2, 1),
    ("ADDMOD MULMOD", 3, 1),
    ("ISZERO NOT CLZ", 1, 1),
    ("ADDRESS ORIGIN CALLER CALLVALUE CALLDATASIZE CODESIZE GASPRICE RETURNDATASIZE COINBASE TIMESTAMP", 0, 1),
    ("NUMBER PREVRANDAO GASLIMIT CHAINID SELFBALANCE BASEFEE BLOBBASEFEE PC GAS MSIZE PUSH0", 0, 1),
    ("POP", 1, 0),
    ("JUMPDEST", 0, 0),
]:
    for name in names.split():
        SHAPE[name] = (takes, gives)


def number():
    kind = random.randrange(6)
    if kind == 0:
        return random.choice([0, 1, 2, 31, 32, 255, 256, 2**64 - 1, 2**64, 2**255, 2**256 - 1, 2**256 - 2])
    if kind < 3:
        return random.randrange(300)
    return random.getrandbits(random.randrange(1, 257))


def start():
    """A place in memory or in some bytes, now and then far past their end"""
    if random.random() < 0.03:
        return number()
    return random.choice([0, 1, 31, 32, 64, random.randrange(200), random.randrange(200), random.randrange(5000)])


def size():
    return number() if random.random() < 0.03 else random.choice([0, 1, 32, 33, random.randrange(100)])


def account():
    """A known address, sometimes with higher bytes that don't count"""
    return random.choice(KNOWN) + (random.getrandbits(96) << 160 if random.random() < 0.2 else 0)


class Program:
    def __init__(self):
        self.bytes = bytearray()
        self.depth = 0

    def op(self, name, takes=0, gives=0):
        self.bytes.append(Ops[name].value)
        self.depth += gives - takes

    def push(self, n, width=None):
        length = width or max(1, (n.bit_length() + 7) // 8)
        self.bytes.append(0x5F + length)
        self.bytes += n.to_bytes(length, "big")
        self.depth += 1

    def run(self, name, *operands, gives=0):
        for n in reversed(operands):
            self.push(n)
        self.op(name, len(operands), gives)

    def step(self):
        kind = random.randrange(100)
        if kind < 34:
            name = random.choice(list(SHAPE))
            takes, gives = SHAPE[name]
            while self.depth < takes or (takes and self.depth < 900 and random.random() < 0.5):
                self.push(number())
            self.op(name, takes, gives)
        elif kind < 42:
            self.push(number(), random.choice([None, 32]))
        elif kind < 50:
            if self.depth:
                self.bytes.append(0x7F + random.randrange(1, min(16, self.depth) + 1))
                self.depth += 1
        elif kind < 56:
            if self.depth > 1:
                self.bytes.append(0x8F + random.randrange(1, min(16, self.depth - 1) + 1))
        elif kind < 62:
            self.run(random.choice(["MSTORE", "MSTORE8"]), start(), number())
        elif kind < 65:
            self.run(random.choice(["MLOAD", "CALLDATALOAD"]), start(), gives=1)
        elif kind < 69:
            self.run(random.choice(["CALLDATACOPY", "CODECOPY", "MCOPY"]), start(), start(), size())
        elif kind < 70:
            self.run("RETURNDATACOPY", start(), random.choice([0, 0, 0, 1]), 0)
        elif kind < 73:
            self.run("KECCAK", start(), size(), gives=1)
        elif kind < 77:
            self.run("SLOAD", random.choice(KEYS), gives=1)
        elif kind < 84:
            self.run("SSTORE", random.choice(KEYS), random.choice([0, 0, 1, 2, number()]))
        elif kind < 86:
            self.run("TLOAD", random.choice(KEYS), gives=1)
        elif kind < 88:
            self.run("TSTORE", random.choice(KEYS), number())
        elif kind < 92:
            self.run(random.choice(["BALANCE", "EXTCODESIZE", "EXTCODEHASH"]), account(), gives=1)
        elif kind < 93:
            self.run("EXTCODECOPY", account(), start(), start(), size())
        elif kind < 95:
            topics = [number() for _ in range(random.randrange(5))]
            self.run(f"LOG{len(topics)}", start(), size(), *topics)
        elif kind < 96:
            self.run("BLOCKHASH", random.choice([NUMBER, NUMBER - 1, NUMBER - 256, NUMBER - 257, number()]), gives=1)
        elif kind < 97:
            self.run("BLOBHASH", random.choice([0, 1, 2, number()]), gives=1)
        elif kind < 99:
            self.jump()
        else:
            self.loop()

    def jump(self):
        """A jump forward, with a condition or over some random bytes, and rarely to a wrong place"""
        conditional = random.random() < 0.5
        skipped = b"" if conditional else random.randbytes(random.randrange(6))
        if conditional:
            self.push(random.choice([0, 1, number()]))
        self.push(len(self.bytes) + 4 + len(skipped) + (random.random() < 0.03), 2)
        self.op("JUMPI" if conditional else "JUMP", 2 if conditional else 1)
        self.bytes += skipped
        self.op("JUMPDEST")

    def loop(self):
        """Counts down to zero."""
        self.push(random.randrange(1, 30))
        top = len(self.bytes)
        self.op("JUMPDEST")
        self.push(1)
        self.op("SWAP1")
        self.op("SUB", 2, 1)
        self.op("DUP1", 0, 1)
        self.push(top, 2)
        self.op("JUMPI", 2)

    def end(self):
        kind = random.randrange(20)
        if kind < 14:
            # What is left on the stack goes into the output.
            kept = min(self.depth, 12)
            for i in range(kept):
                self.push(32 * i, 2)
                self.op("MSTORE", 2)
            self.run("RETURN" if kind < 12 else "REVERT", 0, 32 * kept)
        elif kind < 15:
            self.run(random.choice(["RETURN", "REVERT"]), start(), size())
        elif kind < 17:
            self.run("SELFDESTRUCT", account())
        elif kind < 18:
            self.bytes += random.randbytes(40)
        elif kind < 19:
            self.op("STOP")


def opcodes(code):
    """The places of the opcodes, without the bytes that PUSH1 to PUSH32 push"""
    place = 0
    while place < len(code):
        yield place
        place += code[place] - 0x5E if 0x60 <= code[place] <= 0x7F else 1


def contract():
    kind = random.random()
    if kind < 0.03:
        code = random.randbytes(random.randrange(1, 60))
    elif kind < 0.04:
        # A full stack, or one word too many
        code = bytes([0x5F] * random.choice([1023, 1024, 1025]) + [0x80, 0x00])
    else:
        program = Program()
        for _ in range(random.randrange(1, 60)):
            program.step()
        program.end()
        code = bytes(program.bytes)
    changed = bytearray(code)
    for place in opcodes(code):
        if code[place] in CALLS:
            changed[place] = 0xFE
    return bytes(changed)


# ---- What the specification makes of them


def hexes(b):
    return bytes(b).hex() or "-"


def run(code, data, gas, value, is_static, created, storage):
    """The result as `frames` prints it"""
    state = TransactionState(parent=BlockState(pre_state=Before(code, storage)))
    me = address(SELF)
    if created:
        destroy_storage(state, me)
        mark_account_created(state, me)
    block = BlockEnvironment(
        chain_id=U64(1),
        state=state.parent,
        block_gas_limit=Uint(60_000_000),
        block_hashes=[Hash32(word(0x123456789 * n)) for n in range(NUMBER - 256, NUMBER)],
        coinbase=address(0xC0FFEE),
        number=Uint(NUMBER),
        base_fee_per_gas=Uint(9),
        time=U256(1_700_000_000),
        prev_randao=word(2**255 + 12345),
        excess_blob_gas=U64(EXCESS),
        parent_beacon_block_root=Hash32(word(0)),
    )
    transaction = TransactionEnvironment(
        origin=address(ORIGIN),
        gas_price=Uint(12),
        gas=Uint(gas),
        access_list_addresses=set(),
        access_list_storage_keys=set(),
        state=state,
        blob_versioned_hashes=(Hash32(word(1 << 248 | 5)), Hash32(word(1 << 248 | 6))),
        authorizations=(),
        index_in_block=None,
        tx_hash=None,
    )
    evm = process_message(
        Message(
            block_env=block,
            tx_env=transaction,
            caller=address(ORIGIN),
            target=me,
            current_target=me,
            gas=Uint(gas),
            value=U256(value),
            data=Bytes(data),
            code_address=None,
            code=Bytes(code),
            depth=Uint(0),
            should_transfer_value=False,
            is_static=is_static,
            accessed_addresses={me, address(ORIGIN)},
            accessed_storage_keys=set(),
            disable_precompiles=False,
            parent_evm=None,
        )
    )
    if isinstance(evm.error, Revert):
        return ["revert", f"{int(evm.gas_left):x}", hexes(evm.output)]
    if evm.error is not None:
        return ["halt"]
    logs = []
    for log in evm.logs:
        topics = ",".join(f"{int.from_bytes(topic, 'big'):x}" for topic in log.topics)
        logs.append(f"{int.from_bytes(log.address, 'big'):x}:{topics}:{hexes(log.data)}")
    flags = [address(a) in evm.accessed_addresses for a in KNOWN]
    flags += [(me, word(k)) in evm.accessed_storage_keys for k in KEYS]
    flags += [address(a) in evm.accounts_to_delete for a in KNOWN]
    return [
        "ok",
        f"{int(evm.gas_left):x}",
        hexes(evm.output),
        f"{evm.refund_counter % 2**64:x}",
        ";".join(logs) or "-",
        ",".join(f"{int(get_storage(state, me, word(k))):x}" for k in KEYS),
        ",".join(f"{int(get_account(state, address(a)).balance):x}" for a in KNOWN),
        "".join(str(int(flag)) for flag in flags),
    ]


ends = {"ok": 0, "revert": 0, "halt": 0}
used = set()
blob_base_fee = int(calculate_blob_gas_price(U64(EXCESS)))
with open(out, "w") as file:
    env = [ORIGIN, 12, NUMBER, 0xC0FFEE, 1_700_000_000, 2**255 + 12345, 60_000_000, 1, 9, blob_base_fee]
    file.write(" ".join(f"{n:x}" for n in env) + "\n")
    for _ in range(count):
        code = contract()
        data = random.randbytes(random.choice([0, 4, 36, random.randrange(200)]))
        gas = random.choice([random.randrange(3000), random.randrange(60_000), 1_000_000, 1_000_000, 1_000_000])
        value = random.choice([0, 1, number()])
        is_static, created = random.random() < 0.08, random.random() < 0.15
        storage = {k: random.choice([1, 2, number()]) for k in KEYS if random.random() < 0.4}
        storage = {k: v for k, v in storage.items() if v}
        answer = run(code, data, gas, value, is_static, created, storage)
        ends[answer[0]] += 1
        used.update(code[place] for place in opcodes(code))
        slots = ",".join(f"{k:x}:{v:x}" for k, v in storage.items()) or "-"
        case = [hexes(code), hexes(data), f"{gas:x}", f"{value:x}", f"{int(is_static)}{int(created)}", slots, "|"]
        file.write(" ".join(case + answer) + "\n")

missing = [op.name for op in Ops if op.value not in used | CALLS]
print(f"{count} contracts: {ends}. Opcodes in none of them: {missing or 'only calls and creations'}")
