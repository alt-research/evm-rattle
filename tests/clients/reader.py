"""Reads expressions out of the sources of other clients, in C++, C#, Go, Java, JavaScript, Python and Rust, as far as
they make bytes: strings of digits, lists of opcodes and numbers, and what the clients' own helpers build from those.

Nothing is run. The text is split into tokens, `Parser` finds the expressions that all these languages have in common,
and `Reader` works them out with the few helpers that it knows. Anything else is `Unknown`, and left out."""

import re

import lines

OPCODES = {op.name: op.value for op in lines.Ops}
OPCODES |= {"KECCAK256": 0x20, "SHA3": 0x20, "DIFFICULTY": 0x44, "PREVRANDAO": 0x44, "RANDOM": 0x44, "INVALID": 0xFE}
OPCODES |= {"SUICIDE": 0xFF, "SELFDESTRUCT": 0xFF, "SUB": 0x03, "BLOBBASEFEE": 0x4A, "BLOBFEE": 0x4A, "CLZ": 0x1E}
OPCODES |= {"SLOTNUM": 0x4B, "DUPN": 0xE6, "SWAPN": 0xE7, "EXCHANGE": 0xE8, "MCOPY": 0x5E, "PUSH0": 0x5F}

TOKEN = r"""
  (?P<space>\s+ | //[^\n]* | /\*.*?\*/ {comment})
 |(?P<string>"(?:\\.|[^"\\\n])*" | `[^`]*` {quote})
 |(?P<number>0[xX][0-9a-fA-F][0-9a-fA-F{digit}]* | \d[\d{digit}]*(?:\.\d+)?)
 |(?P<name>[A-Za-z_]\w*(?:!(?!=))?)
 |(?P<mark>::|->|=>|\.\.\.|\.\.|<<=?|>>=?|:=|\+=|-=|==|!=|<=|>=|&&|\|\||\?\.|\?\?|.)
"""
SHORT = r"| '(?:\\.|[^'\\])'"  # one character
LONG = r"| '(?:\\.|[^'\\\n])*'"
LANGUAGES = {
    ".cpp": ("", SHORT, "'"), ".hpp": ("", SHORT, "'"), ".cs": ("", SHORT, "_"), ".go": ("", SHORT, "_"),
    ".java": ("", SHORT, "_"), ".rs": ("", SHORT, "_"), ".ts": ("", LONG, "_"), ".py": (r"| \#[^\n]*", LONG, "_"),
}
SUFFIXES = {"u8", "u16", "u32", "u64", "u128", "usize", "i32", "i64", "i128", "u", "U", "l", "L", "ul", "UL", "ull"}
SUFFIXES |= {"ULL", "uL", "n", "z", "uz", "UZ", "e", "_U256", "_u8", "_u64", "_usize", "_u256"}
CASTS = {"byte", "int", "long", "ulong", "uint", "char", "short", "ushort", "UInt256", "uint8_t", "size_t", "double"}
ORDER = {"|": 1, "^": 2, "&": 3, "<<": 4, ">>": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}


class Unknown(Exception):
    """Something that this doesn't know"""


class Op(int):
    """An opcode, which is more than a number"""


class Value(bytes):
    """A number of fixed length, such as an address or a hash"""


class Code(bytes):
    """Bytes that came from opcodes"""


def tokens(text, suffix):
    comment, quote, digit = LANGUAGES[suffix]
    pattern = re.compile(TOKEN.format(comment=comment, quote=quote, digit=digit), re.X | re.S)
    return [(it.lastgroup, it.group(), it.start()) for it in pattern.finditer(text) if it.lastgroup != "space"]


class Parser:
    """The expression that starts at a token, as a tuple with its kind first"""

    def __init__(self, found):
        self.all = [*found, ("end", "", 0)]
        self.seen = {}

    def is_mark(self, i, *marks):
        return self.all[i][1] in marks and self.all[i][0] == "mark"

    def expression(self, i, least=0):
        if (i, least) in self.seen:
            found = self.seen[i, least]
            if found is None:
                raise Unknown
            return found
        self.seen[i, least] = None
        left, i_next = self.single(i)
        while self.all[i_next][0] == "mark" and ORDER.get(self.all[i_next][1], -1) >= max(least, 1):
            mark = self.all[i_next][1]
            right, i_next = self.expression(i_next + 1, ORDER[mark] + 1)
            left = ("two", mark, left, right)
        if least == 0 and self.is_mark(i_next, "?"):
            # One of two, of which the first will do
            first, i_next = self.expression(i_next + 1)
            if not self.is_mark(i_next, ":"):
                raise Unknown
            second, i_next = self.expression(i_next + 1)
            left = ("either", first, second)
        self.seen[i, least] = left, i_next
        return left, i_next

    def items(self, i, end):
        """The items up to `end`, each perhaps with a name"""
        found = []
        while not self.is_mark(i, end):
            name = None
            if self.is_mark(i, "."):
                # A field in C++
                name, i = self.all[i + 1][1], i + 2
                if not self.is_mark(i, "="):
                    raise Unknown
                i += 1
            elif self.all[i][0] == "name" and self.is_mark(i + 1, ":", "=") and not self.is_mark(i + 2, ":"):
                name, i = self.all[i][1], i + 2
            elif self.is_mark(i, "...", ".."):
                i += 1
            it, i = self.expression(i)
            if self.is_mark(i, ";") and end == "]":
                times, i = self.expression(i + 1)
                it = ("times", it, times)
            elif self.is_mark(i, "..."):
                i += 1
            elif self.is_mark(i, ":"):
                # An entry of a map
                value, i = self.expression(i + 1)
                it = ("pair", it, value)
            found.append((name, it))
            if self.is_mark(i, ","):
                i += 1
            elif not self.is_mark(i, end):
                raise Unknown
        return found, i + 1

    def single(self, i):
        kind, text, _ = self.all[i]
        if kind == "string":
            its = ""
            while self.all[i][0] == "string":
                its += re.sub(r"\\\n\s*", "", self.all[i][1][1:-1])
                i += 1
            if self.all[i][0] == "name" and self.all[i][1].startswith("_"):
                i += 1
            node = ("text", its)
        elif kind == "number":
            node, i = self.number(i)
        elif kind == "name":
            node, i = self.name(i)
        elif text == "(":
            its, i = self.items(i + 1, ")")
            if len(its) == 1 and its[0][1][0] == "name" and its[0][1][1].split(".")[-1] in CASTS:
                return self.expression(i, 7)
            node = its[0][1] if len(its) == 1 else ("list", its)
        elif text == "{":
            its, i = self.items(i + 1, "}")
            node = ("list", its)
        elif text == "[":
            node, i = self.square(i)
        elif text in ("&", "*", "+", "$", "@"):
            i += 1
            if self.all[i][1] == "mut":
                i += 1
            return self.expression(i, 7)
        elif text in ("-", "~"):
            its, i = self.expression(i + 1, 7)
            return ("one", text, its), i
        else:
            raise Unknown
        return self.after(node, i)

    def number(self, i):
        text = self.all[i][1].replace("_", "").replace("'", "")
        end, i = self.all[i][2] + len(self.all[i][1]), i + 1
        suffix = ""
        if self.all[i][0] == "name" and self.all[i][2] == end:
            suffix, i = self.all[i][1], i + 1
            if suffix in ("address", "_address"):
                return ("value", int(text, 16), 20), i
            if suffix in ("_bytes32", "_hash"):
                return ("value", int(text, 16), 32), i
            if suffix not in SUFFIXES:
                raise Unknown
        if "." in text:
            raise Unknown
        return ("number", int(text, 16 if text[:2] in ("0x", "0X") else 10)), i

    def name(self, i):
        text, i = self.all[i][1], i + 1
        if text in ("new", "mut", "ref", "in", "await", "const", "move", "stackalloc", "b", "r", "hex") and (
            self.all[i][0] in ("name", "string") or self.is_mark(i, "[", "&")
        ):
            return self.single(i)
        while self.is_mark(i, "::") and self.all[i + 1][0] == "name":
            text, i = f"{text}.{self.all[i + 1][1]}", i + 2
        if self.is_mark(i, "::") and self.is_mark(i + 1, "<"):
            i += 1
        if self.is_mark(i, "<"):
            # The types in `name<A, B>(`
            end = i + 1
            while end < i + 9 and (self.all[end][0] == "name" or self.is_mark(end, ",", "::", "<", "&")):
                end += 1
            if self.is_mark(end, ">") and (self.is_mark(end + 1, "(", "{", "[") or self.is_mark(end + 1, "::")):
                i = end + 1
                while self.is_mark(i, "::") and self.all[i + 1][0] == "name":
                    text, i = f"{text}.{self.all[i + 1][1]}", i + 2
        if text.endswith("!"):
            if self.is_mark(i, "[", "(", "{"):
                its, i = self.items(i + 1, {"[": "]", "(": ")", "{": "}"}[self.all[i][1]])
                return ("call", ("name", text), its), i
            raise Unknown
        return ("name", text), i

    def square(self, i):
        """A list, or the type of one in Go, with or without its items"""
        if self.is_mark(i + 1, "]") or (self.is_mark(i + 2, "]") and self.all[i + 1][0] in ("number", "mark")):
            end = i + (2 if self.is_mark(i + 1, "]") else 3)
            start = end
            while self.all[end][0] == "name" or self.is_mark(end, ".", "*"):
                end += 1
            if end > start and self.is_mark(end, "{", "("):
                its, after = self.items(end + 1, "}" if self.is_mark(end, "{") else ")")
                if self.is_mark(end, "(") and len(its) == 1:
                    return ("call", ("name", "bytes"), its), after
                return ("bytes", its) if self.all[end - 1][1] in ("byte", "OpCode", "uint8") else ("list", its), after
        its, i = self.items(i + 1, "]")
        return ("list", its), i

    def after(self, node, i):
        """What can follow: calls, members, indices and casts"""
        while True:
            if self.is_mark(i, "("):
                its, i = self.items(i + 1, ")")
                node = ("call", node, its)
            elif self.is_mark(i, ".", "->", "?.") and self.all[i + 1][0] == "name":
                name, i = self.all[i + 1][1], i + 2
                node = ("name", f"{node[1]}.{name}") if node[0] == "name" else ("member", node, name)
                if self.is_mark(i, "::") and self.is_mark(i + 1, "<"):
                    while not self.is_mark(i, "("):
                        i += 1
            elif self.is_mark(i, "{") and node[0] == "name":
                its, i = self.items(i + 1, "}")
                node = ("make", node[1], its)
            elif self.is_mark(i, "[") and node[0] == "name" and self.is_mark(i + 1, "]"):
                # A list in C# and Java
                if not self.is_mark(i + 2, "{"):
                    raise Unknown
                its, i = self.items(i + 3, "}")
                node = ("bytes" if node[1] in ("byte", "Byte") else "list", its)
            elif self.is_mark(i, "["):
                start = end = None
                if not self.is_mark(i + 1, ":", ".."):
                    start, i = self.expression(i + 1)
                else:
                    i += 1
                is_part = self.is_mark(i, ":", "..")
                if is_part:
                    i += 1
                    if not self.is_mark(i, "]"):
                        end, i = self.expression(i)
                if not self.is_mark(i, "]"):
                    raise Unknown
                node, i = ("part", node, start, end) if is_part else ("index", node, start), i + 1
            elif self.all[i][1] == "as" and self.all[i + 1][0] == "name":
                i += 2
            elif self.is_mark(i, "?", "!") and self.is_mark(i + 1, ")", ",", ";", ".", "]"):
                i += 1
            else:
                return node, i


# ---- Working them out

# Helpers that give back what they get, by the last part of their names in small letters
SAME = """from into to_vec tovec clone bytes toarray unwrap done touint256 to_be_bytes_trimmed asspan slice
copy_from_slice of to_owned as_slice tobytes toarrayunsafe span to_bytes toopcodes unwrap_or_default expect build
concat asmemory bytecode view bytes_view wrap copyof ofunsigned new new_raw new_legacy new_raw_checked analyze
legacy_analyzed to_analysed new_legacy_raw code tosimple as_ref collect iter copied chain_code encode readonlymemory
opcode byte uint8 u8 op bytes! vec! static_cast to_underlying uint256 uint256_t uint64 int uint64_t bigint u256
biginteger newint setuint64 common tobigendian int64
""".split()
# Helpers that read digits
DIGITS = """fromhexstring hex2bytes fromhex hextobytes hexdecode decode decodestring unhexlify from_hex
from_hex_string decode_hex hex! hex bytes! mustfromhex mustdecode from_hexstring fromhexstringlenient from_spaced_hex
unprefixedhextobytes hex_to_bytes hextobigint hextohash hextoaddress hexstringtobytes parse from_str parse_str
from_str_hex keccakless createaddressfromstring fromhexorplaintext
""".split()
ADDRESSES = """address address! createaddressfromstring hextoaddress bytestoaddress byteslastaddress fromslice
with_last_byte from_low_u64_be from_word fromnumber""".split()
WORDS = "b256 b256! hash hash256 bytes32 hextohash bytestohash valuehash256 h256 pad_to_bytes32 bigtohash".split()


def digits(text):
    text = re.sub(r"[\s_]", "", text)
    text = text[2:] if text[:2] in ("0x", "0X") else text
    if not re.fullmatch("([0-9a-fA-F]{2})*", text):
        raise Unknown
    return bytes.fromhex(text)


def small(n):
    """A number in as few bytes as it needs, and at least one"""
    if not 0 <= n < 2**256:
        raise Unknown
    return n.to_bytes(max(1, (n.bit_length() + 7) // 8), "big")


def push(it):
    """The code that pushes a value"""
    if isinstance(it, Op):
        raise Unknown
    if isinstance(it, str):
        it = digits(it)
    data = small(int(it)) if isinstance(it, int) else bytes(it)
    if not 0 < len(data) <= 32:
        raise Unknown
    return Code([0x5F + len(data), *data])


class Reader:
    """Works out expressions. `known` has what the source has named so far."""

    # Whether a number within code is pushed, as in evmone, or stands for itself
    pushes = False

    def __init__(self, known):
        self.known = known

    def code(self, it):
        """A value as code"""
        if isinstance(it, Op):
            return Code([it])
        if isinstance(it, bool) or it is None:
            raise Unknown
        if isinstance(it, int):
            if self.pushes:
                return push(it)
            if not 0 <= it < 256:
                raise Unknown
            return Code([it])
        if isinstance(it, Value) and self.pushes:
            return push(it)
        if isinstance(it, str):
            return Code(digits(it))
        if isinstance(it, list):
            return Code(b"".join(self.plain(item) for item in it))
        return Code(it) if isinstance(it, bytes) else self.finish(it)

    def plain(self, it):
        """An item of a list, where a number is always a byte"""
        if isinstance(it, int):
            if not 0 <= it < 256:
                raise Unknown
            return bytes([it])
        return self.code(it)

    def finish(self, it):
        raise Unknown

    def read(self, node):
        kind = node[0]
        if kind == "number":
            return node[1]
        if kind == "text":
            return node[1]
        if kind == "value":
            return Value(node[1].to_bytes(node[2], "big"))
        if kind == "name":
            return self.look_up(node[1])
        if kind == "list":
            return self.items(node[1])
        if kind == "bytes":
            return self.code(self.items([(None, it) for _, it in node[1]]))
        if kind == "either":
            try:
                return self.read(node[1])
            except Unknown:
                return self.read(node[2])
        if kind == "times":
            it, times = self.read(node[1]), self.read(node[2])
            if not isinstance(times, int) or times > 100_000:
                raise Unknown
            return bytes([it]) * times if type(it) is int and it < 256 else [it] * times
        if kind == "one":
            it = self.read(node[2])
            if not isinstance(it, int):
                raise Unknown
            return (-it if node[1] == "-" else ~it) % 2**256
        if kind == "two":
            return self.two(node[1], self.read(node[2]), self.read(node[3]))
        if kind == "make":
            return self.call(node[1], [self.read(it) for name, it in node[2] if self.has_no(name)], {})
        if kind == "call":
            return self.start_call(node)
        if kind == "member":
            return self.member(self.read(node[1]), node[2])
        if kind == "index":
            it, at = self.read(node[1]), self.read(node[2])
            if isinstance(it, (list, bytes)) and isinstance(at, int) and at < len(it):
                return it[at]
        if kind == "part":
            it, start, end = self.read(node[1]), *(it and self.read(it) for it in node[2:])
            if isinstance(it, (list, bytes)):
                return type(it)(it[start:end])
        raise Unknown

    def has_no(self, name):
        if name is not None:
            raise Unknown
        return True

    def items(self, its):
        """The items of a list. Among opcodes, one that isn't known becomes a 1: it is a contract all the same."""
        found, is_all = [], True
        for name, it in its:
            self.has_no(name)
            try:
                found.append(self.read(it))
            except Unknown:
                is_all = False
                found.append(1)
        if not is_all and not any(isinstance(it, Op) for it in found):
            raise Unknown
        return found

    def start_call(self, node):
        """A call of a method on something that is known, or of a function by its name"""
        target, given = node[1], node[2]
        it = None
        if target[0] == "name":
            of, _, method = target[1].rpartition(".")
            try:
                it = self.look_up(of) if of else None
            except Unknown:
                pass
        elif target[0] == "member":
            it, method = self.read(target[1]), target[2]
        else:
            raise Unknown
        args, named = self.arguments(it, given)
        return self.call(target[1], args, named) if it is None else self.method(it, method, args, named)

    def arguments(self, of, given):
        args = self.items([(None, it) for name, it in given if name is None])
        return args, {name: self.read(it) for name, it in given if name is not None}

    def look_up(self, path):
        if path in self.known:
            return self.known[path]
        name = path.split(".")[-1].removeprefix("OP_").removeprefix("op_")
        if name in OPCODES and (path != name or name.isupper()):
            return Op(OPCODES[name])
        fixed = re.fullmatch(r"(?:.*\.)?(PUSH|DUP|SWAP|LOG)_?(\d+)", path)
        if fixed and f"{fixed[1]}{fixed[2]}" in OPCODES:
            return Op(OPCODES[f"{fixed[1]}{fixed[2]}"])
        of, _, last = path.rpartition(".")
        if of and of in self.known:
            return self.member(self.known[of], last)
        raise Unknown

    def two(self, mark, a, b):
        if isinstance(a, int) and isinstance(b, int) and not (self.pushes and Op in (type(a), type(b))):
            if mark in ("<<", ">>") and b > 256 or (mark in "/%" and b == 0):
                raise Unknown
            n = {
                "+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a // b, "%": lambda: a % b,
                "<<": lambda: a << b, ">>": lambda: a >> b, "|": lambda: a | b, "&": lambda: a & b, "^": lambda: a ^ b,
            }[mark]()
            return Op(n) if Op in (type(a), type(b)) and mark in "+-" and 0 <= n < 256 else n
        if mark == "+":
            if isinstance(a, str) and isinstance(b, str):
                return a + b
            if isinstance(a, list) and isinstance(b, list):
                return a + b
            return Code(self.code(a) + self.code(b))
        if mark == "*" and isinstance(a, int) and 0 <= a <= 100_000:
            return Code(self.code(b) * a)
        raise Unknown

    def member(self, it, name):
        if name.lower() in SAME:
            return it
        if name.lower() in ("length", "size", "len"):
            return len(self.code(it))
        raise Unknown

    def call(self, path, args, named):
        name = path.split(".")[-1].lower()
        if name in ("uint256", "u256") and not args:
            return 0
        if path.lower() in ("vec.new", "vec.with_capacity", "list", "arraylist"):
            return Code(b"")
        if len(args) == 1 and isinstance(args[0], str) and (name in DIGITS or name in SAME):
            return digits(args[0])
        if name in ADDRESSES or name in WORDS:
            size = 20 if name in ADDRESSES else 32
            if len(args) != 1:
                raise Unknown
            it = digits(args[0]) if isinstance(args[0], str) else args[0]
            data = small(int(it)) if isinstance(it, int) else self.code(it)
            return Value(data[-size:].rjust(size, b"\0"))
        if name in ("append", "concat", "assemble", "combine", "concatbytes", "concatenate", "asm", "make_intercode"):
            parts = [Code(self.plain(it)) for it in args]
            return Code(b"".join(parts))
        if name in ("len", "size"):
            return len(self.code(args[0]))
        if name in ("max", "min") and args and all(isinstance(it, int) for it in args):
            return {"max": max, "min": min}[name](args)
        if name in ("repeat",) and len(args) == 2 and isinstance(args[1], int) and args[1] < 100_000:
            return args[0] * args[1] if isinstance(args[0], (bytes, str)) else Code(self.plain(args[0]) * args[1])
        if name in ("rightpadbytes", "leftpadbytes") and len(args) == 2:
            return (bytes.ljust if name[0] == "r" else bytes.rjust)(bytes(self.code(args[0])), args[1], b"\0")
        if name in SAME and len(args) == 1:
            return args[0]
        if name in SAME and args and all(isinstance(it, int) and it < 256 for it in args):
            return Code(bytes(args))
        raise Unknown

    def method(self, it, name, args, named):
        name = name.lower()
        if name in SAME and not args:
            return it
        if name in ("length", "size", "len", "count") and not args:
            return len(self.code(it))
        if name in ("concat", "append", "extend") and args:
            return Code(self.code(it) + b"".join(self.plain(arg) for arg in args))
        if name in ("repeat", "pow") and len(args) == 1 and isinstance(args[0], int) and args[0] < 100_000:
            if name == "repeat":
                return it * args[0] if isinstance(it, (str, bytes, list)) else Code(self.plain(it) * args[0])
        raise Unknown
