"""Finds the contracts within the sources of other clients' unit tests, with `reader.py`, and runs each a few times."""

import random
import re
from collections import Counter
from functools import cache

import common
from reader import OPCODES, Code, Op, Parser, Reader, Unknown, Value, digits, push, tokens

# ---- The clients' helpers

PLAIN = """add mul sub div sdiv mod smod addmod mulmod exp signextend lt gt slt sgt eq iszero and or xor not shl shr sar
clz mload mstore mstore8 mcopy sload sstore tload tstore jump jumpi revert return selfdestruct keccak256 calldataload
calldatasize calldatacopy codesize codecopy returndatasize returndatacopy extcodesize extcodehash extcodecopy balance
blockhash blobhash address origin caller callvalue gasprice coinbase timestamp number prevrandao gaslimit chainid
selfbalance basefee blobbasefee pop pc msize gas jumpdest stop invalid push0 slotnum log0 log1 log2 log3 log4""".split()
CALLS = {"call": 7, "callcode": 7, "delegatecall": 6, "staticcall": 6, "create": 3, "create2": 4}


def operation(name, args):
    """The operands, the last first, and then the opcode"""
    return Code(b"".join(reversed(args)) + bytes([OPCODES[name.upper()]]))


class CallHelper:
    """evmone's `call(..)`, `create()` and so on, whose parts are named one by one"""

    def __init__(self, kind, place=b"\x60\x00"):
        self.kind = kind
        self.parts = {it: b"\x60\x00" for it in ("gas", "value", "in", "in_size", "out", "out_size", "salt")}
        self.parts["place"] = place

    def finish(self):
        order = ["out_size", "out", "in_size", "in", "value", "place", "gas"]
        if self.kind.startswith("create"):
            order = ["salt"] * (self.kind == "create2") + ["in_size", "in", "value"]
        elif self.kind in ("delegatecall", "staticcall"):
            order.remove("value")
        return Code(b"".join(self.parts[it] for it in order) + bytes([OPCODES[self.kind.upper()]]))


class Evmone(Reader):
    """The language for bytecode in evmone's `bytecode.hpp`"""

    pushes = True

    def finish(self, it):
        if isinstance(it, CallHelper):
            return it.finish()
        raise Unknown

    def call(self, path, args, named):
        name = path.split(".")[-1]
        if name in ("bytecode", "bytes"):
            if name == "bytes" and len(args) == 2 and all(type(it) is int for it in args):
                return bytes([args[1]]) * args[0] if args[0] < 100_000 and args[1] < 256 else self.nothing()
            if len(args) == 1 and (name == "bytecode" or not isinstance(args[0], int)):
                return self.code(args[0])
            return Code(b"".join(self.plain(it) for it in args))
        if name == "push":
            if len(args) == 2:
                size, data = int(args[0]) - 0x5F, self.plain(args[1]) if type(args[1]) is int else self.code(args[1])
                return Code(bytes([args[0]]) + data.rjust(size, b"\0")) if len(data) <= size else self.nothing()
            return push(args[0])
        if name == "hex":
            return self.plain(args[0]).hex() if type(args[0]) is int else bytes(self.code(args[0])).hex()
        if name in ("to_address", "to_evmc_address", "to_bytes32", "to_evmc_bytes32", "bit_cast", "move"):
            return args[0]
        if name == "compute_create_address":
            its = int.from_bytes(self.code_of(args[0]), "big")
            return Value(common.created(its, args[1]).to_bytes(20, "big"))
        if name == "compute_create2_address":
            at, salt = (int.from_bytes(self.code_of(it), "big") if isinstance(it, bytes) else 0 for it in args[:2])
            return Value(common.created2(at, salt, bytes(self.code(args[2]))).to_bytes(20, "big"))
        parts = [self.code(it) for it in args]
        plain = {"not_": "not", "ret": "return", "return_": "return"}.get(name, name)
        top = bytes.fromhex("60005260206000f3")
        if name == "ret_top":
            return Code(top)
        if name == "ret" and len(args) == 1:
            return Code(parts[0] + top)
        if name == "byte":
            return Code(b"".join(parts) + b"\x1a")
        if name == "dup1":
            return Code(b"".join(parts) + b"\x80")
        if name in CALLS:
            return CallHelper(name, *parts)
        if plain in PLAIN:
            return operation(plain, parts)
        return super().call(path, args, named)

    def nothing(self):
        raise Unknown

    def code_of(self, it):
        return bytes(it) if isinstance(it, bytes) else self.nothing()

    def method(self, it, name, args, named):
        if isinstance(it, CallHelper):
            parts = [self.code(arg) for arg in args]
            if name in ("input", "output"):
                kind = "in" if name == "input" else "out"
                it.parts[kind], it.parts[f"{kind}_size"] = parts
            elif name in it.parts:
                it.parts[name], = parts
            else:
                raise Unknown
            return it
        if name == "substr" and args and isinstance(it, bytes):
            return Code(it[args[0] :][: args[1] if len(args) > 1 else None])
        return super().method(it, name, args, named)


class Built:
    """Code that methods add to"""

    def __init__(self):
        self.bytes, self.labels, self.places = bytearray(), {}, []

    def push(self, it):
        self.bytes += push(it)

    def finish(self):
        its = bytearray(self.bytes)
        for at, label in self.places:
            if label not in self.labels:
                raise Unknown
            its[at : at + 2] = self.labels[label].to_bytes(2, "big")
        return Code(its)


class Builder(Reader):
    """Nethermind's `Prepare`, go-ethereum's `Program` and Monad's `EvmBuilder`, which look much the same. A value that
    isn't known here is pushed as another one: what counts is only that all judge the same contract."""

    # An address that nobody knows, and any other value
    PLACE, OTHER = Value((0xADD << 140).to_bytes(20, "big")), 1

    def __init__(self, known):
        super().__init__(known)
        self.made = []

    def new(self):
        self.made.append(Built())
        return self.made[-1]

    def finish(self, it):
        if isinstance(it, Built):
            return it.finish()
        raise Unknown

    def look_up(self, path):
        if path in ("Prepare.EvmCode", "vm.program.New"):
            return self.new()
        return super().look_up(path)

    def call(self, path, args, named):
        if path in ("program.New", "New", "evm_as.EvmBuilder", "evm_as.latest", "EvmBuilder", "Prepare"):
            return self.new()
        return super().call(path, args, named)

    def arguments(self, of, given):
        if not isinstance(of, Built):
            return super().arguments(of, given)
        args = []
        for _, it in given:
            try:
                arg = self.read(it)
                args.append(self.finish(arg) if isinstance(arg, Built) else arg)
            except Unknown:
                shown = repr(it).lower()
                if "null" not in shown:
                    is_place = re.search("addr|recipient|contract|target|sender", shown)
                    args.append(self.PLACE if is_place else self.OTHER)
        return args, {}

    def member(self, it, name):
        if isinstance(it, Built):
            if name in ("Done", "Bytes", "code"):
                return self.finish(it)
            return self.build(it, name, [])
        return super().member(it, name)

    def store(self, to, at, data):
        """Puts bytes into memory, 32 at a time"""
        for i in range(0, len(data), 32):
            to.push(bytes(data[i : i + 32]).ljust(32, b"\0"))
            to.push(at + i)
            to.bytes.append(OPCODES["MSTORE"])

    def build(self, to, method, args):
        name = method.lower()
        if name in ("done", "bytes", "hex", "size"):
            return self.finish(to)
        if name in ("push", "pushdata", "pushx", "pushsingle", "spush"):
            if len(args) == 2:
                size, n = args
                to.bytes += bytes([0x5F + size]) + (n % 256**size).to_bytes(size, "big") if size else b"\x5f"
            elif isinstance(args[0], str) and args[0].startswith("."):
                to.bytes += b"\x61\0\0"
                to.places.append((len(to.bytes) - 2, args[0]))
            else:
                to.push(args[0])
        elif name in ("op", "ins", "data", "fromcode", "append", "raw"):
            to.bytes += b"".join(self.plain(it) for it in args)
        elif name == "comment":
            pass
        elif name == "jumpdest" and args and isinstance(args[0], str):
            to.labels[args[0]] = len(to.bytes)
            to.bytes.append(0x5B)
        elif name in ("jump", "jumpi") and args and isinstance(args[0], str) and args[0].startswith("."):
            self.build(to, "push", args)
            to.bytes.append(OPCODES[name.upper()])
        elif name in ("dup", "swap", "dupx", "swapx", "logx") and args:
            to.bytes.append(OPCODES[f"{name.removesuffix('x').upper()}{args[0]}"])
        elif name == "jumpdest" and args:
            to.bytes.append(0x5B)
        elif name in ("create", "create2", "forinitof", "forcreate2of") and args and isinstance(args[0], bytes):
            # In Nethermind's order: the code, the salt, the value
            self.store(to, 0, args[0])
            if name == "create2":
                to.push(args[1])
            if name == "forcreate2of":
                to.push(0)
            to.push(len(args[0]))
            to.push(0)
            if name == "forinitof":
                to.bytes.append(OPCODES["RETURN"])
            elif name == "forcreate2of":
                to.bytes += bytes([OPCODES["CALLVALUE"], OPCODES["CREATE2"]])
            else:
                to.push(args[-1])
                to.bytes.append(OPCODES[name.upper()])
        elif name in ("callwithinput", "dynamiccallwithinput", "callwithvalue", "delegatecall", "staticcall",
                      "callcode", "call") and 1 < len(args) < 5 and not method.isupper():
            kind = name.replace("withinput", "").replace("withvalue", "").removeprefix("dynamic").upper()
            if name.startswith("dynamic"):
                kind = next((it for it, n in OPCODES.items() if n == args[0]), "CALL")
                args = args[1:]
            data = args[2] if "input" in name and len(args) > 2 else b""
            data = digits(data) if isinstance(data, str) else data
            if "input" in name and not data:
                to.push(0)
                to.bytes.append(OPCODES["MSTORE"])
            self.store(to, 0, data if isinstance(data, bytes) else b"")
            value = args[2] if "value" in name and len(args) > 2 else 0
            for it in (0, 0, len(data) if data and isinstance(data, bytes) else 32 if "input" in name else 0, 0):
                to.push(it)
            if kind in ("CALL", "CALLCODE"):
                to.push(value)
            to.push(args[0])
            to.push(args[1])
            to.bytes.append(OPCODES[kind])
        elif name in ("persistdata", "storedataintransientstorage"):
            to.push(args[1])
            to.push(args[0])
            to.bytes.append(OPCODES["SSTORE" if name == "persistdata" else "TSTORE"])
        elif name == "loaddatafromtransientstorage":
            to.push(args[0])
            to.bytes.append(OPCODES["TLOAD"])
        elif name == "storedatainmemory":
            self.store(to, args[0], digits(args[1]) if isinstance(args[1], str) else bytes(args[1]))
        elif name == "dataonstacktomemory":
            to.push(args[0])
            to.bytes.append(OPCODES["MSTORE"])
        elif name == "returninnercallresult":
            to.bytes += bytes.fromhex("6020600060003e60206000f3")
        elif name in ("return", "revert", "log") and not method.isupper() and len(args) > 1:
            # The size comes first in these.
            topics = args[2] if len(args) > 2 and isinstance(args[2], list) else []
            for it in (*topics, args[0], args[1]):
                to.push(it)
            to.bytes.append(OPCODES[name.upper()] if name != "log" else 0xA0 + len(topics))
        elif name in CALLS or name in PLAIN or method.upper() in OPCODES:
            for it in reversed(args):
                to.push(it)
            to.bytes.append(OPCODES[name.upper()])
        elif name in ("delegatecode",):
            for it in reversed(args):
                to.push(it)
            to.bytes.append(OPCODES["DELEGATECALL"])
        else:
            raise Unknown
        return to

    def method(self, it, name, args, named):
        if isinstance(it, Built):
            return self.build(it, name, args)
        return super().method(it, name, args, named)


@cache
def nethermind_names():
    """What Nethermind's tests call the first few addresses and hashes"""
    found = {"UInt256.Zero": 0, "UInt256.One": 1, "UInt256.MaxValue": 2**256 - 1, "Address.Zero": Value(bytes(20))}
    found |= {"int.MaxValue": 2**31 - 1, "uint.MaxValue": 2**32 - 1, "ulong.MaxValue": 2**64 - 1}
    found |= {"long.MaxValue": 2**63 - 1, "Address.MaxValue": Value(b"\xff" * 20)}
    for i, letter in enumerate("ABCDEFGH"):
        found[f"TestItem.Address{letter}"] = Value(common.address_of(i + 1).to_bytes(20, "big"))
    return found | {"Sender": found["TestItem.AddressA"], "Recipient": found["TestItem.AddressB"]} | {
        "Contract": found["TestItem.AddressC"], "Miner": found["TestItem.AddressD"]
    }


# ---- Finding them

STARTS = {"(", ",", "=", "{", "[", ":=", "+=", "=>", ":", "return", ";", "}"}
TESTS = {"fn", "func", "def", "void", "Task", "function", "IEnumerable"}
# Longer texts of digits than this are values, and those of these lengths may be: addresses, hashes and words
VALUES = {20, 32}


def is_program(it, node):
    """Whether a value may be a contract: what came from opcodes, or some digits that aren't an address or a hash"""
    if isinstance(it, Code):
        return len(it) > 0 and node[0] != "name"
    if isinstance(it, (str, bytes)) and not isinstance(it, Value):
        data = digits(it) if isinstance(it, str) else it
        return len(data) > 2 and len(data) not in VALUES
    if isinstance(it, list):
        return any(isinstance(part, Op) for part in it)
    return False


# The methods that add one byte
ONE_BY_ONE = {"push", "push_back", "Add", "add"}


class Finder:
    """Goes through a source from its start to its end, as if all of it ran once, and loops a few times"""

    # How often a loop runs at most, and all loops of a file together
    TIMES, ALL_TIMES = 40, 3000
    ADDING = {"push", "push_back", "extend", "extend_from_slice", "append", "Add", "AddRange", "add", "addAll"}

    def __init__(self, text, suffix, reader):
        self.all, self.suffix, self.reader = tokens(text, suffix), suffix, reader
        self.last = len(self.all)
        self.parser = Parser(self.all)
        # So that nothing has to ask whether the end is near
        self.all += [("end", "", 0)] * 20
        # The contracts with the test that each is in, the test now, what is in contracts, and what grows step by step
        self.found, self.test, self.seen, self.grown = [], "", set(), set()
        self.times = 0

    def words(self, i, count):
        return [it[1] for it in self.all[i : i + count]]

    def close(self, test=""):
        """Takes what was built step by step in the test that ends"""
        for it in getattr(self.reader, "made", []):
            try:
                self.found.append((self.test, bytes(it.finish())))
            except Unknown:
                pass
        if hasattr(self.reader, "made"):
            self.reader.made.clear()
        for name in self.grown:
            self.take(self.reader.known.get(name))
        self.grown.clear()
        self.test = test

    def take(self, value):
        try:
            self.found.append((self.test, bytes(self.reader.code(value))))
        except Unknown:
            pass

    def work_out(self, i):
        """The value of the expression at a token, the expression, and where it ends"""
        try:
            node, end = self.parser.expression(i)
            return self.reader.read(node), node, end
        except (ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError, AssertionError) as error:
            raise Unknown from error

    def loop(self, i, last):
        """What a loop goes through, its variable, and where its body starts and ends"""
        its = self.words(i, 12)
        at = next((n for n in range(1, len(its) - 1) if its[n] in (":", "in", "of", "range", "=", ":=")), None)
        if at is None:
            raise Unknown
        if its[at] == ":=" and its[at + 1] == "range":
            name, start = its[at - 1], i + at + 2
        else:
            name, start = its[at - 1], i + at + 1
        if its[at] in ("=", ":="):
            value, _, end = (None, None, start) if its[at + 1] == "range" else self.work_out(start)
            if value is None:
                value, _, end = self.work_out(start)
            elif its[at + 1] != "range" and self.all[end][1] == ";" and self.words(end + 1, 1) == [name]:
                most, _, after = self.work_out(end + 3)
                mark = self.all[end + 2][1]
                if mark not in ("<", "<=") or not isinstance(most, int):
                    raise Unknown
                value, end = list(range(value, most + (mark == "<="))[: self.TIMES]), after
        else:
            value, _, end = self.work_out(start)
            if self.all[end][1] in ("..", "..=") and isinstance(value, int):
                is_whole = self.all[end][1] == "..=" or self.all[end + 1][1] == "="
                most, _, end = self.work_out(end + (2 if self.all[end + 1][1] == "=" else 1))
                value = list(range(value, most + is_whole)[: self.TIMES])
        if not isinstance(value, (list, bytes)) or self.suffix == ".py":
            raise Unknown
        while end < last and self.all[end][1] not in ("{", ";"):
            end += 1
        start, depth = end, 0
        while end < last:
            depth += {"{": 1, "}": -1}.get(self.all[end][1], 0)
            end += 1
            if depth == 0:
                break
        return list(value)[: self.TIMES], name, start, end

    def scan(self, i, last):
        reader = self.reader
        while i < last:
            kind, word, _ = self.all[i]
            after = self.words(i + 1, 4)
            if word in TESTS and self.all[i + 1][0] == "name":
                self.close(after[0])
            elif word.startswith("TEST") and after[0] == "(":
                self.close(after[3])
            elif word in ("it", "test") and after[0] == "(" and self.all[i + 2][0] == "string":
                self.close(after[1][1:-1])
            if word in ("for", "foreach") and self.times < self.ALL_TIMES:
                try:
                    values, name, start, end = self.loop(i, last)
                    for value in values:
                        self.times += 1
                        reader.known[name] = value
                        self.scan(start, end)
                    i = end
                    continue
                except Unknown:
                    pass
            if word not in STARTS:
                i += 1
                continue
            start = i + 1
            while self.all[start][1] in ("yield", "return", "auto", "await") and start + 1 < last:
                start += 1
            if self.grow(start):
                i += 1
                continue
            name = self.assigned(i) if word in ("=", ":=", "+=") else None
            try:
                value, node, end = self.work_out(start)
                if name and word == "+=":
                    value = reader.two("+", reader.known.get(name, Code()), value)
                    self.grown.add(name)
            except Unknown:
                if name:
                    reader.known.pop(name, None)
                i += 1
                continue
            if name:
                reader.known[name] = value
            i = self.keep(i, start, end, value, node, word) or i + 1

    def keep(self, i, start, end, value, node, word):
        """Takes a value if it may be a contract, and says where to go on then"""
        if isinstance(value, Built):
            self.seen.update(range(start, end))
            return max(end - 1, i + 1)
        try:
            if isinstance(value, (int, str, bytes, list)):
                if word == "+=" or isinstance(value, int) or not is_program(value, node):
                    return None
                self.found.append((self.test, bytes(self.reader.code(value))))
            else:
                self.found.append((self.test, bytes(self.reader.finish(value))))
        except Unknown:
            return None
        self.seen.update(range(start, end))
        return max(end - 1, i + 1)

    def assigned(self, i):
        """The name before `=`, which may have its type in between"""
        back = i - 1
        for step in range(1, min(9, i)):
            if self.all[i - step][1] == ":" and self.suffix in (".rs", ".ts", ".py"):
                back = i - step - 1
        is_plain = self.all[back][0] == "name" and self.all[back - 1][1] not in (".", "->")
        return self.all[back][1] if is_plain else None

    def grow(self, i):
        """Whether a statement adds something to code that is known, as in `code.push(..)`"""
        name, dot, method, bracket = self.words(i, 4)
        if dot != "." or bracket != "(" or method not in self.ADDING or name not in self.reader.known:
            return False
        held = self.reader.known[name]
        if not isinstance(held, (bytes, list)):
            return False
        try:
            its, end = self.parser.items(i + 4, ")")
            code = self.reader.code(held)
        except (Unknown, ValueError, TypeError, IndexError, AttributeError, KeyError):
            return False
        for _, it in its:
            try:
                code += self.reader.plain(self.reader.read(it))
            except (Unknown, ValueError, TypeError, IndexError, AttributeError, KeyError, OverflowError):
                # A value that isn't known: a 1 with the length that the opcode before wants
                size = code[-1] - 0x5F if code and 0x60 <= code[-1] < 0x80 and method not in ONE_BY_ONE else 1
                code += (1).to_bytes(size, "big")
        self.reader.known[name] = Code(code)
        self.grown.add(name)
        self.seen.update(range(i, end))
        return True


def find(text, suffix, reader_of, names):
    """The contracts in a source with the test that each is in, how many opcodes the source names, and where those are
    that are in none of the contracts"""
    finder = Finder(text, suffix, reader_of(dict(names)))
    finder.scan(0, finder.last)
    finder.close()
    fixed = re.compile(r"(PUSH|DUP|SWAP|LOG)\d+")
    named = [
        i for i, (kind, word, _) in enumerate(finder.all)
        if kind == "name" and (word.startswith("OP_") or word in OPCODES or fixed.fullmatch(word))
    ]
    missed = [finder.all[i][2] for i in named if i not in finder.seen]
    return [(test, code) for test, code in finder.found if code], len(named), missed


WHERE = {
    "geth": (["core/vm/**/*_test.go", "eth/tracers/**/*_test.go"], Builder),
    "erigon": (["execution/vm/**/*_test.go"], Builder),
    "besu": (["evm/src/test/java/**/*.java"], Reader),
    "nethermind": (["src/Nethermind/Nethermind.Evm.Test/**/*.cs"], Builder),
    "evmone": (["test/unittests/*.cpp"], Evmone),
    "revm": (["crates/**/*.rs"], Reader),
    "ethrex": (["test/tests/**/*.rs", "test/difffuzz/**/*.rs"], Reader),
    "ethereumjs": (["packages/*/test/**/*.ts"], Reader),
    "pyevm": (["tests/core/**/*.py"], Reader),
    "monad": (["test/vm/**/*.cpp", "test/vm/**/*.hpp", "category/vm/fuzzing/**/*.cpp"], Builder),
    "goevmlab": (["examples/**/*.go"], Builder),
}


def read_file(task):
    client, path, name = task
    reader_of = WHERE[client][1]
    names = nethermind_names() if client == "nethermind" else {}
    return name, *find(path.read_text(errors="replace"), path.suffix, reader_of, names)


# ---- Running them

# What stands at an address that a contract calls, if the test has nothing else: it counts, and returns the caller.
HELPER = bytes.fromhex("5f546001015f55335f5260205ff3")
USES_ADDRESS = {OPCODES[it] for it in "BALANCE EXTCODESIZE EXTCODECOPY EXTCODEHASH CALL CALLCODE DELEGATECALL".split()}
USES_ADDRESS |= {OPCODES["STATICCALL"], OPCODES["SELFDESTRUCT"]}
LARGEST = 65536 if common.IS_AMSTERDAM else 24576
# No contract gets more, so that a loop ends in good time
GAS = 1_000_000


def addresses(code):
    """The addresses that a contract seems to use: what is pushed shortly before such an opcode"""
    found, last, i = [], [], 0
    while i < len(code):
        op = code[i]
        if 0x60 <= op <= 0x7F:
            size = op - 0x5F
            last.append(int.from_bytes(code[i + 1 : i + 1 + size].ljust(size, b"\0"), "big"))
            i += size
        elif op in USES_ADDRESS:
            found += [it for it in last[-2:] if 0x11 < it < 2**160 and it not in (0x100, common.TARGET, common.SENDER)]
            last = []
        i += 1
    return list(dict.fromkeys(found))[:6]


def run_program(task):
    """The lines of a contract: called without data, with data, value and storage, with limits that may be too low, and
    as the first code of a contract"""
    name, code, others = task
    rng = random.Random(name)
    text, seen = [], Counter()
    plain = {common.SENDER: (0, common.RICH, b"", {}), common.TARGET: (1, 0, code[:LARGEST], {})}
    full = {common.SENDER: (0, common.RICH, b"", {})}
    for i, place in enumerate(addresses(code)):
        full[place] = (1, 1000, others[i % len(others)][:LARGEST] if others else HELPER, {1: 1})
    full[common.TARGET] = (1, 10**18, code[:LARGEST], {0: 1, 1: 2, 2: 0x100})
    data = bytes(range(1, 33)) + bytes(31) + b"\x01" + rng.randbytes(37)

    def run(what, before, tx):
        made, [(result, _, _)] = common.run(f"{name}/{what}", before, [tx])
        text.extend(it + "\n" for it in made)
        seen[result.split(":")[0]] += 1
        return common.used(result)

    def least(before, most, **more):
        """Runs it with one gas less than it took, and with some of it"""
        start = common.its_gas(common.call(gas=GAS, **more))
        for limit in {most - 1, rng.randrange(start, max(most, start + 5000))}:
            if limit >= start:
                run(f"gas-{limit}", before, common.call(gas=limit, **more))

    least(plain, run("plain", plain, common.call(gas=GAS)))
    more = {"data": data, "value": 1}
    least(full, run("full", full, common.call(gas=GAS, **more)), **more)
    run("created", plain, common.call(to=None, gas=GAS, data=code))
    return "".join(text), seen


def programs(folder, client):
    """For each file its name and the contracts in it"""
    return [
        (client, path, str(path.relative_to(folder)))
        for pattern in WHERE[client][0]
        for path in sorted(folder.glob(pattern))
    ]
