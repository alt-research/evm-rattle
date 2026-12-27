"""Writes random contracts that call and create each other, and what Ethereum's own specification says that they do.

    python make.py [--amsterdam] OUT [COUNT [SEED]]

It runs the Osaka or the Amsterdam fork of https://github.com/ethereum/execution-specs, whose `src` folder has to be on
PYTHONPATH, with its dependencies installed.
"""

import random
import sys
import threading
from importlib import import_module

from ethereum.crypto.hash import Hash32, keccak256
from ethereum.state import Account
from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32
from ethereum_types.numeric import U8, U64, U256, Uint

IS_AMSTERDAM = "--amsterdam" in sys.argv
FORK = "amsterdam" if IS_AMSTERDAM else "osaka"


def part(name):
    """A module of the fork"""
    return import_module(f"ethereum.forks.{FORK}.{name}")


tracker, vm, interpreter, stack = (
    part("state_tracker"), part("vm"), part("vm.interpreter"), part("vm.instructions.stack")
)
Revert = part("vm.exceptions").Revert
calculate_blob_gas_price = part("vm.gas").calculate_blob_gas_price
compute_contract_address = part("utils.address").compute_contract_address
Ops, op_implementation = part("vm.instructions").Ops, part("vm.instructions").op_implementation

given = [it for it in sys.argv[1:] if it != "--amsterdam"]
out = given[0]
messages = int(given[1]) if len(given) > 1 else 2000
random.seed(int(given[2]) if len(given) > 2 else 1)

# The largest code that a contract can have, and the largest first code
LARGEST, LARGEST_FIRST = (65536, 131072) if IS_AMSTERDAM else (24576, 49152)

# Three contracts, accounts that delegate to one of them, to a precompiled contract and to another such account, one with
# only a balance, one that isn't there, the sender, some precompiled contracts, and where the first contract creates
A, B, C = 0xAA << 152, 0xBB, 0xCC << 40
TO_B, TO_COPY, TO_TO_B = 0xD1, 0xD2 << 100, 0xD3
RICH, ABSENT, ORIGIN, COPY = 2**160 - 1, 0xDD << 80, 0xEE, 4
PRECOMPILED = [1, 2, 3, COPY, 5, 6, 8, 9, 0x100]
NUMBER, EXCESS, SLOT = 1000, 90_000_000, 123_456
BLOBS = tuple(Hash32((1 << 248 | n).to_bytes(32, "big")) for n in (5, 6))
KEYS = range(8)


def address(n):
    return Bytes20(n.to_bytes(20, "big"))


def word(n):
    return Bytes32(n.to_bytes(32, "big"))


NEXT = [int.from_bytes(compute_contract_address(address(A), Uint(n)), "big") for n in (1, 2)]
KNOWN = [A, B, C, TO_B, TO_COPY, TO_TO_B, RICH, ABSENT, ORIGIN, *PRECOMPILED, *NEXT]


class Before:
    """The state before the transaction"""

    def __init__(self, accounts):
        self.codes, self.accounts, self.slots = {}, {}, {}
        for name, (nonce, balance, code, slots) in accounts.items():
            self.codes[keccak256(code)] = Bytes(code)
            self.accounts[address(name)] = Account(
                nonce=Uint(nonce), balance=U256(balance), code_hash=keccak256(code)
            )
            self.slots[address(name)] = slots

    def get_account_optional(self, a):
        return self.accounts.get(a)

    def get_storage(self, a, key):
        return U256(self.slots.get(a, {}).get(int.from_bytes(key, "big"), 0))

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
if IS_AMSTERDAM:
    SHAPE["SLOTNUM"] = (0, 1)


def number():
    kind = random.randrange(6)
    if kind == 0:
        return random.choice([0, 1, 2, 31, 32, 255, 256, 2**64 - 1, 2**64, 2**255, 2**256 - 1, 2**256 - 2])
    if kind < 3:
        return random.randrange(300)
    return random.getrandbits(random.randrange(1, 257))


def start():
    """A place in memory or in some bytes, now and then far past their end"""
    if random.random() < 0.003:
        return number()
    return random.choice([0, 1, 31, 32, 64, random.randrange(200), random.randrange(200), random.randrange(5000)])


def size():
    return number() if random.random() < 0.003 else random.choice([0, 1, 32, 33, random.randrange(100)])


def account():
    """A known address, sometimes with higher bytes that don't count"""
    return random.choice([A, B, C, *KNOWN]) + (random.getrandbits(96) << 160 if random.random() < 0.2 else 0)


class Program:
    """A random contract. `nested` counts the contracts whose first code contains this one."""

    def __init__(self, nested=0):
        self.bytes = bytearray()
        self.depth = 0
        self.nested = nested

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
        kind = random.randrange(124 if IS_AMSTERDAM else 121)
        if kind >= 121:
            self.reach_far()
        elif kind >= 118:
            self.call_precompiled()
        elif kind >= 106:
            self.call()
        elif kind >= 100:
            self.create()
        elif kind < 34:
            name = random.choice(list(SHAPE))
            takes, gives = SHAPE[name]
            while self.depth < takes or (takes and self.depth < 900 and random.random() < 0.5):
                self.push(number())
            if name in ("SDIV", "SMOD") and random.random() < 0.1:
                # The one quotient that doesn't fit
                self.push(2**256 - 1)
                self.push(2**255)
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
            if random.random() < 0.5:
                self.run("RETURNDATACOPY", start(), 0, random.choice([0] * 9 + [1, 32]))
            else:
                self.op("RETURNDATASIZE", 0, 1)
                self.push(random.choice([0] * 15 + [1]))
                self.push(start())
                self.op("RETURNDATACOPY", 3)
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

    def reach_far(self):
        """Copies or swaps a word that is far down. EIP-8024"""
        name = random.choice(["DUPN", "SWAPN", "EXCHANGE"])
        immediate = random.randrange(256)
        try:
            if name == "EXCHANGE":
                needed = max(int(n) for n in stack.decode_pair(U8(immediate))) + 1
            else:
                needed = int(stack.decode_single(U8(immediate))) + (name == "SWAPN")
        except Exception:
            # This stops the frame, which shall be rare.
            if random.random() < 0.9:
                return
            needed = 0
        if random.random() < 0.95:
            while self.depth < needed:
                self.push(random.randrange(256))
        self.op(name, 0, name == "DUPN")
        self.bytes.append(immediate)

    def call(self, created=False):
        """A call, of the contract whose address is on top of the stack if `created` is set"""
        name = random.choice(["CALL", "CALL", "CALL", "CALLCODE", "DELEGATECALL", "STATICCALL", "STATICCALL"])
        places = [start(), size(), start(), size()]
        for n in reversed(places):
            self.push(n)
        has_value = name in ("CALL", "CALLCODE")
        if has_value:
            self.push(random.choice([0, 0, 0, 1, 5, 900, 2000, number()]))
        if created:
            self.bytes.append(0x80 + 4 + has_value)
            self.depth += 1
        else:
            self.push(account())
        if random.random() < 0.25:
            self.op("GAS", 0, 1)
        else:
            self.push(random.choice([0, 2300, random.randrange(5000), *[random.randrange(200_000)] * 3, number()]))
        self.op(name, 6 + has_value, 1)

    def call_precompiled(self):
        """A call of a precompiled contract with an input that it can work with"""
        place = random.choice(PRECOMPILED)
        data = random.randbytes(random.choice([0, 1, 64, random.randrange(150)]))
        if place == 1:
            data = random.randbytes(32) + random.choice([27, 28]).to_bytes(32, "big") + random.randbytes(64)
        elif place == 5:
            sizes = [random.randrange(40) for _ in range(3)]
            data = b"".join(size.to_bytes(32, "big") for size in sizes) + random.randbytes(sum(sizes))
        elif place == 6:
            point = (1).to_bytes(32, "big") + (2).to_bytes(32, "big")
            data = random.choice([point, point + point, bytes(64) + point])
        elif place == 8:
            data = b""
        elif place == 9:
            data = random.randrange(15).to_bytes(4, "big") + random.randbytes(208) + random.choice([b"\0", b"\1"])
        self.write(data)
        for n in (random.choice([0, 32, 64]), 0, len(data), 0, place):
            self.push(n)
        self.push(random.choice([500, 3000, 6900, 100_000]))
        self.op("STATICCALL", 6, 1)

    def write(self, code):
        """Puts some bytes at the start of memory."""
        for place in range(0, len(code), 32):
            self.push(int.from_bytes(code[place : place + 32].ljust(32, b"\0"), "big"), 32)
            self.push(place, 2)
            self.op("MSTORE", 2)

    def create(self):
        kind = random.random()
        if kind < 0.08:
            # Around the largest first code, and the largest code that a contract can have
            length = random.choice([LARGEST_FIRST, LARGEST_FIRST + 1])
        elif kind < 0.15:
            length = random.choice([0, 0, 1, 1, 33, number()])
        elif kind < 0.3 or self.nested > 1:
            length = len(FIRST)
            self.write(FIRST)
        else:
            code = first_code(self.nested + 1)
            length = len(code)
            self.write(code)
        salted = random.random() < 0.5
        if salted:
            self.push(random.choice([0, 1]))
        self.push(length)
        self.push(0)
        self.push(random.choice([0, 0, 0, 1, 5, 2000]))
        self.op("CREATE2" if salted else "CREATE", 3 + salted, 1)
        if random.random() < 0.6:
            self.call(created=True)

    def jump(self):
        """A jump forward, with a condition or over some random bytes, and rarely to a wrong place"""
        conditional = random.random() < 0.5
        skipped = b"" if conditional else random.randbytes(random.randrange(6))
        if conditional:
            self.push(random.choice([0, 1, number()]))
        self.push(len(self.bytes) + 4 + len(skipped) + (random.random() < 0.01), 2)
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
        kind = random.randrange(23)
        if kind >= 20:
            # What calls have left in memory
            self.run("RETURN" if kind < 22 else "REVERT", 0, random.choice([64, 320]))
        elif kind < 14:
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


def returns(code, length=None):
    """First code that gives this code, with zeros up to a length"""
    program = Program()
    program.write(code)
    program.run("RETURN", 0, len(code) if length is None else length)
    return bytes(program.bytes)


# Stores 5 at 3, and gives code that adds 1 to what is there.
FIRST = bytes.fromhex("6005600355") + returns(bytes.fromhex("60035460010160035560035460005260206000f3"))


def first_code(nested):
    """The code that runs when a contract is created"""
    kind = random.random()
    if kind < 0.4:
        return returns(contract(nested)[:300])
    if kind < 0.45:
        return returns(b"\xef" + random.randbytes(random.randrange(3)))
    if kind < 0.5:
        return returns(b"", random.choice([LARGEST, LARGEST + 1]))
    return contract(nested)


def deep():
    """Calls itself until that fails, and then creates a contract at each depth. It counts both."""
    program = Program()
    for key, name in [(0, "CALL"), (1, "CREATE")]:
        for n in [0] * (5 if name == "CALL" else 3):
            program.push(n)
        if name == "CALL":
            program.op("ADDRESS", 0, 1)
            program.op("GAS", 0, 1)
        program.op(name, 7 if name == "CALL" else 3, 1)
        program.op("ISZERO", 1, 1)
        program.run("SLOAD", key, gives=1)
        program.push(3)
        program.op("MUL", 2, 1)
        program.op("ADD", 2, 1)
        program.push(key)
        program.op("SSTORE", 2)
    program.run("RETURN", 0, 32)
    return bytes(program.bytes)


def contract(nested=0):
    kind = random.random()
    if kind < 0.03:
        return random.randbytes(random.randrange(1, 60))
    if kind < 0.04:
        # A full stack, or one word too many
        return bytes([0x5F] * random.choice([1023, 1024, 1025]) + [0x80, 0x00])
    program = Program(nested)
    for _ in range(random.randrange(1, 12 if nested else 45)):
        program.step()
    program.end()
    return bytes(program.bytes)


def slots(chance=0.4):
    found = {k: random.choice([1, 2, number()]) for k in KEYS if random.random() < chance}
    return {k: v for k, v in found.items() if v}


def accounts(is_deep):
    """The nonce, balance, code and storage of each account before a case"""
    delegates = lambda to: b"\xef\x01\x00" + address(to)  # noqa: E731
    found = {
        A: (1, 1000, deep() if is_deep else contract(), {} if is_deep else slots()),
        B: (random.choice([1, 1, 1, 2**64 - 2, 2**64 - 1]), random.choice([0, 5]), contract(), slots()),
        C: (1, 2**90, contract(), slots(0.1)),
        TO_B: (7, 50, delegates(B), slots(0.1)),
        TO_COPY: (1, 0, delegates(COPY), {}),
        TO_TO_B: (1, 3, delegates(TO_B), {}),
        RICH: (0, 7, b"", {}),
        ORIGIN: (3, 10**18, b"", {}),
    }
    # What is already where the first contract creates others
    for place in NEXT:
        kind = random.random()
        if kind < 0.1:
            found[place] = (1, 0, b"", {})
        elif kind < 0.2:
            found[place] = (0, 3, contract(), {})
        elif kind < 0.4:
            found[place] = (0, 3, b"", slots())
    return found


# ---- What the specification makes of them


def hexes(b):
    return bytes(b).hex() or "-"


class End:
    """What a message comes to. `gas` is what is left, and in Amsterdam also what is left for new state, and how much
    went there from the rest."""

    def __init__(self, error, gas, output, refund, logs, deleted, warm, warm_slots):
        self.error, self.gas, self.output, self.refund = error, gas, output, refund
        self.logs, self.deleted, self.warm, self.warm_slots = logs, deleted, warm, warm_slots


def run_osaka(state, block, before, to, creates, data, gas, value):
    me = address(to)
    transaction = vm.TransactionEnvironment(
        origin=address(ORIGIN),
        gas_price=Uint(12),
        gas=Uint(gas[0]),
        access_list_addresses=set(),
        access_list_storage_keys=set(),
        state=state,
        blob_versioned_hashes=BLOBS,
        authorizations=(),
        index_in_block=None,
        tx_hash=None,
    )
    warm, warm_slots = {me, address(ORIGIN)}, set()
    end = interpreter.process_message_call(
        vm.Message(
            block_env=vm.BlockEnvironment(**block),
            tx_env=transaction,
            caller=address(ORIGIN),
            target=Bytes0(b"") if creates else me,
            current_target=me,
            gas=Uint(gas[0]),
            value=U256(value),
            data=Bytes(b"" if creates else data),
            code_address=None if creates else me,
            code=Bytes(data if creates else before[to][2] if to in before else b""),
            depth=Uint(0),
            should_transfer_value=True,
            is_static=False,
            accessed_addresses=warm,
            accessed_storage_keys=warm_slots,
            disable_precompiles=False,
            parent_evm=None,
        )
    )
    return End(
        end.error, [end.gas_left], end.return_data, end.refund_counter, end.logs, end.accounts_to_delete, warm, warm_slots
    )


def run_amsterdam(state, block, before, to, creates, data, gas, value):
    """This starts the message itself, since `create_evm` also takes what the transaction pays at this point."""
    me = address(to)
    transaction = vm.TransactionEnvironment(
        origin=address(ORIGIN),
        recipient=me,
        is_create=creates,
        data=Bytes(data),
        value=U256(value),
        gas_limit=Uint(sum(gas)),
        effective_gas_price=Uint(12),
        execution_gas_grant=Uint(gas[0]),
        state_gas_reservoir=Uint(gas[1]),
        calldata_floor=Uint(0),
        access_list_addresses=set(),
        access_list_storage_keys=set(),
        accounts_with_paid_writes=set(),
        state=state,
        blob_versioned_hashes=BLOBS,
        authorizations=(),
        index_in_block=None,
        tx_hash=None,
    )
    warm, warm_slots = {me, address(ORIGIN)}, set()
    if creates and not tracker.account_deployable(state, me):
        return End(Exception("there is a contract"), [0], b"", 0, (), set(), warm, warm_slots)
    place, code = me, Bytes(data if creates else before[to][2] if to in before else b"")
    if not creates and len(code) == 23 and code[:3] == b"\xef\x01\x00":
        place = Bytes20(code[3:])
        name = int.from_bytes(place, "big")
        code = Bytes(before[name][2] if name in before else b"")
        warm.add(place)
    meter = vm.GasMeter(
        gas_left=Uint(gas[0]), state_gas_left=Uint(gas[1]), state_gas_baseline=Uint(gas[1])
    )
    end = vm.Evm(
        pc=Uint(0),
        stack=[],
        memory=bytearray(),
        code=code,
        gas_meter=meter,
        valid_jump_destinations=interpreter.get_valid_jump_destinations(code),
        logs=(),
        running=True,
        block_env=vm.BlockEnvironment(
            **block, block_access_list_builder=part("block_access_lists").BlockAccessListBuilder(), slot_number=U64(SLOT)
        ),
        tx_env=transaction,
        caller=address(ORIGIN),
        current_target=me,
        value=U256(value),
        call_data=Bytes(b"" if creates else data),
        code_address=None if creates else place,
        depth=Uint(0),
        should_transfer_value=True,
        is_static=False,
        disable_precompiles=place != me,
        parent_evm=None,
        output=b"",
        accounts_to_delete=set(),
        return_data=b"",
        error=None,
        accessed_addresses=warm,
        accessed_storage_keys=warm_slots,
    )
    (interpreter.process_create if creates else interpreter.process_call)(end)
    left = [meter.gas_left] if end.error else [meter.gas_left, meter.state_gas_left, meter.state_gas_spilled]
    return End(
        end.error, left, end.output, meter.refund_counter, end.logs, end.accounts_to_delete, warm, warm_slots
    )


def run(before, to, creates, data, gas, value, created):
    """The result as `frames` prints it"""
    state = tracker.TransactionState(parent=tracker.BlockState(pre_state=Before(before)))
    me = address(to)
    if created:
        tracker.destroy_storage(state, me)
        tracker.mark_account_created(state, me)
    block = dict(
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
    run_message = run_amsterdam if IS_AMSTERDAM else run_osaka
    end = run_message(state, block, before, to, creates, data, gas, value)
    failed = end.error is not None
    logs = []
    # What a failed message has logged doesn't count.
    for log in () if failed else end.logs:
        topics = ",".join(f"{int.from_bytes(topic, 'big'):x}" for topic in log.topics)
        logs.append(f"{int.from_bytes(log.address, 'big'):x}:{topics}:{hexes(log.data)}")
    touched = {int.from_bytes(a, "big") for a in {*state.account_writes, *end.warm}}
    seen = []
    for name in sorted({*KNOWN, to, *touched}):
        a = address(name)
        account = tracker.get_account(state, a)
        flags = [a in end.warm, a in end.deleted]
        flags += [(a, word(k)) in end.warm_slots for k in KEYS]
        seen.append(
            ":".join(
                [
                    f"{name:x}",
                    f"{int(account.nonce):x}",
                    f"{int(account.balance):x}",
                    hexes(tracker.get_code(state, account.code_hash)),
                    ",".join(f"{int(tracker.get_storage(state, a, word(k))):x}" for k in KEYS),
                    "-" if failed else "".join(str(int(flag)) for flag in flags),
                ]
            )
        )
    return [
        "revert" if isinstance(end.error, Revert) else "halt" if failed else "ok",
        ",".join(f"{int(it):x}" for it in end.gas),
        hexes(end.output),
        "-" if failed else f"{int(end.refund):x}",
        ";".join(logs) or "-",
        ";".join(seen),
    ]


def main():
    ends = {"ok": 0, "revert": 0, "halt": 0}
    blob_base_fee = int(calculate_blob_gas_price(U64(EXCESS)))
    with open(out, "w") as file:
        env = [ORIGIN, 12, NUMBER, 0xC0FFEE, 1_700_000_000, 2**255 + 12345, 60_000_000, 1, 9, blob_base_fee, SLOT]
        file.write(" ".join([FORK] + [f"{n:x}" for n in env]) + "\n")
        for _ in range(messages):
            is_deep = random.random() < 0.002
            before = accounts(is_deep)
            creates = not is_deep and random.random() < 0.1
            others = [B, *NEXT] if creates else KNOWN
            to = NEW if creates else A
            if not is_deep and random.random() < 0.08:
                to = random.choice(others)
            data = first_code(1) if creates else random.randbytes(random.choice([0, 4, 36, random.randrange(200)]))
            gas = [random.choice([random.randrange(60_000), *[1_000_000] * 5, 12_000_000, 12_000_000]), 0]
            if IS_AMSTERDAM:
                gas[1] = random.choice([0, 0, 0, random.randrange(200_000), random.randrange(2_000_000), 2**31])
            if is_deep:
                gas[0] = 10**13
            value = random.choice([0, 1, 300])
            created = not creates and random.random() < 0.15
            answer = run(before, to, creates, data, gas, value, created)
            ends[answer[0]] += 1
            state = ";".join(
                f"{name:x}:{nonce:x}:{balance:x}:{hexes(code)}:" + ",".join(f"{k:x}={v:x}" for k, v in its.items())
                for name, (nonce, balance, code, its) in before.items()
            )
            how = "creates" if creates else "created" if created else "calls"
            case = [f"{to:x}", hexes(data), f"{gas[0]:x},{gas[1]:x}", f"{value:x}", how, state, "|"]
            file.write(" ".join(case + answer) + "\n")
    missing = [op.name for op in Ops if op not in COUNTS]
    print(f"{messages} messages: {ends}. Opcodes run: {sum(COUNTS.values())}. Never run: {missing or 'none'}")
    for name in ENTERING:
        print(f"  {name}: {COUNTS.get(Ops[name], 0)}, of which {WELL.get(Ops[name], 0)} ended well")
    print("  errors: " + ", ".join(f"{n} {name}" for name, n in sorted(ERRORS.items(), key=lambda it: -it[1])))


# Where the first message creates a contract
NEW = 0xF1 << 120

# How often each opcode ran, how often a call or a creation ended well, and the errors
ENTERING = ("CALL", "CALLCODE", "DELEGATECALL", "STATICCALL", "CREATE", "CREATE2")
COUNTS, WELL, ERRORS = {}, {}, {}


def count(counts, key):
    counts[key] = counts.get(key, 0) + 1


def counting(op, run_op):
    def counted(evm):
        count(COUNTS, op)
        try:
            run_op(evm)
        except Exception as error:
            count(ERRORS, type(error).__name__)
            raise
        if op.name in ENTERING and evm.stack[-1] != 0:
            count(WELL, op)

    return counted


for op, run_op in list(op_implementation.items()):
    op_implementation[op] = counting(op, run_op)

# EELS runs a call from within another, up to 1024 of them.
sys.setrecursionlimit(50_000)
threading.stack_size(512 * 2**20)
problems = []


def guarded():
    try:
        main()
    except BaseException as problem:
        problems.append(problem)
        raise


thread = threading.Thread(target=guarded)
thread.start()
thread.join()
if problems:
    # A thread's exception alone would leave a short file and status 0.
    sys.exit(1)
