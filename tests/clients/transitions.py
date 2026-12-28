"""evmone's tests of a whole transaction, `test/unittests/state_transition_*_test.cpp`. Each says what is there before,
the transaction, and some of what has to be there afterwards. This reads their C++ statement by statement; a test with
a loop or something else that this doesn't know is left out."""

import common
from common import lines
from fixtures import authority
from lines import Transaction
from reader import Code, Parser, Unknown, Value, tokens
from sources import Evmone

from ethereum_types.numeric import U8, U64, U256

# What the tests' common part says, `state_transition.hpp`
SENDER, COINBASE = 0xE100713FC15400D1E94096A545879E7C6407001E, 0xC014BACE
NAMES = {
    "Sender": SENDER, "To": 0xC0DE, "AUTHORITY": 0x1D694D5AD94F32132FF5C14C901D3DDBEE90A550, "Coinbase": COINBASE,
    "SYSTEM_ADDRESS": 2**160 - 2,
}
NUMBERS = {
    "MAX_NONCE": 2**64 - 1, "state.MAX_NONCE": 2**64 - 1, "GAS_PER_BLOB": 2**17, "EVMC_SUCCESS": "ok",
    "SUCCESS": None, "true": True, "false": False, "MAX_CODE_SIZE": 24576, "MAX_INITCODE_SIZE": 49152,
    "MAX_CODE_SIZE_AMSTERDAM": 65536, "MAX_INITCODE_SIZE_AMSTERDAM": 131072, "std.nullopt": None,
    "MAX_TX_GAS_LIMIT": 2**24, "state.MAX_TX_GAS_LIMIT": 2**24, "NEW_ACCOUNT_STATE_GAS": 120 * 1530,
}
QUALIFIERS = {"static", "constexpr", "const", "inline"}
FAULTS = (Unknown, KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, AssertionError)


def whole(it):
    """A number, whatever it is here"""
    if isinstance(it, bytes):
        return int.from_bytes(it, "big")
    if it is None or not isinstance(it, int):
        raise Unknown
    return int(it)


class Scene(Evmone):
    """Runs the statements of one test"""

    # Whether all that the test wants could be read, and the statement that couldn't
    is_whole, failed = True, ""

    def __init__(self, known):
        super().__init__(dict(known))
        named = {name: Value(bytes(lines.address(n))) for name, n in NAMES.items()}
        self.known |= named | NUMBERS
        self.known |= {
            "rev": "SHANGHAI",
            "block": {"number": 1, "gas_limit": 1_000_000, "coinbase": named["Coinbase"], "base_fee": 999},
            "pre": {}, "expect": {"post": {}}, "block_reward": 0, "block_hashes": {},
        }
        price, gas = 1000, 1_000_000
        self.known["tx"] = {
            "type": "eip1559", "gas_limit": gas, "max_gas_price": price, "max_priority_gas_price": price,
            "sender": named["Sender"], "chain_id": 1, "nonce": 1, "value": 0, "data": b"", "blob_hashes": [],
        }
        self.known["pre"][SENDER] = {"nonce": 1, "balance": gas * price + 1}

    # ---- Places that can be written to

    def place(self, node):
        """The table and the key that an expression stands for"""
        if node[0] == "name":
            if node[1] in self.known or "." not in node[1]:
                return self.known, node[1]
            of, _, name = node[1].rpartition(".")
            return self.table(("name", of)), name
        if node[0] == "member":
            return self.table(node[1]), node[2]
        if node[0] == "index":
            it = self.table(node[1])
            key = self.read(node[2])
            return it, key if isinstance(it, list) else whole(key)
        if node[0] == "call" and node[1][1].endswith(".at"):
            return self.table(("name", node[1][1][:-3])), whole(self.read(node[2][0][1]))
        raise Unknown

    def table(self, node):
        it, key = self.place(node)
        if isinstance(it, list):
            return it[key]
        found = it.setdefault(key, {})
        if isinstance(found, list) and key == "storage":
            found = it[key] = {whole(a): b for a, b in found}
        return found

    def look_up(self, path):
        for prefix in ("Revision.", "Transaction.Type.", "state.Transaction.Type.", "EVMC_"):
            if path.startswith(prefix):
                name = path.removeprefix(prefix)
                return "ok" if name == "SUCCESS" else name if prefix != "EVMC_" else "fails"
        root = path.split(".")[0]
        if root in ("tx", "block", "expect", "pre") or isinstance(self.known.get(root), dict):
            it, key = self.place(("name", path))
            return it[key] if key in it else {"nonce": 0, "balance": 0, "code": b""}[key]
        return super().look_up(path)

    def read(self, node):
        if node[0] in ("list", "make") and node[-1] and all(name for name, _ in node[-1]):
            return {name: self.read(it) for name, it in node[-1]}
        if node[0] == "list":
            return [self.read(it) for name, it in node[1] if self.has_no(name)]
        is_at = node[0] == "call" and node[1][0] == "name" and node[1][1].endswith(".at")
        if node[0] in ("index", "member") or is_at:
            try:
                it, key = self.place(node)
                if isinstance(it, dict):
                    return it[key] if key in it else {"nonce": 0, "balance": 0, "code": b""}[key]
            except Unknown:
                pass
        return super().read(node)

    # ---- Statements

    def run(self, all_of_it, i, last):
        """The statements from a token to another"""
        parser = Parser(all_of_it)
        while i < last:
            if all_of_it[i][1] in (";", "using"):
                while all_of_it[i][1] != ";":
                    i += 1
                i += 1
                continue
            start = i
            try:
                i = self.statement(parser, all_of_it, i)
                if all_of_it[i][1] != ";":
                    raise Unknown
            except FAULTS:
                self.failed = " ".join(it[1] for it in all_of_it[start : start + 25])
                if not self.failed.startswith(("expect", "EXPECT", "ASSERT", "static_assert", "assert")):
                    raise
                # The test wants something that this can't read. The rest of it counts.
                self.is_whole = False
                i = start
                while all_of_it[i][1] != ";":
                    i += 1
            i += 1

    def statement(self, parser, its, i):
        kind, word, _ = its[i]
        if kind != "name" or word in ("for", "if", "while", "do", "switch", "return", "struct"):
            raise Unknown
        is_new = word in QUALIFIERS
        while its[i][1] in QUALIFIERS:
            i += 1
        start = i
        # The end of a type and a name: `bytecode code{`, `const auto x =`, `std::vector<int> y =`
        while its[i][0] == "name" or its[i][1] in ("::", "<", ">", "&", "*"):
            i += 1
        if (is_new or i - start > 1) and its[i][1] in ("=", "{", "(") and its[i - 1][0] == "name" and (
            its[i - 2][1] not in ("::", "=") and i - start > 1
        ):
            name, kind = its[i - 1][1], its[i - 2][1]
            if its[i][1] == "=":
                node, i = parser.expression(i + 1)
                self.known[name] = self.read(node)
                return i
            node, i = parser.expression(i)
            value = self.read(node)
            if isinstance(value, list) and len(value) == 1:
                value, = value
            self.known[name] = self.code(value) if kind in ("bytecode", "bytes") else value
            return i
        node, i = parser.single(start)
        mark = its[i][1]
        if mark in ("=", "+=", "-="):
            right, i = parser.expression(i + 1)
            if node[0] == "index" and mark == "=" and node[1][0] == "name":
                it, key = self.place(node[1])
                if isinstance(it.get(key), bytes):
                    # One byte of some code
                    at, byte = self.read(node[2]), self.read(right)
                    it[key] = Code(it[key][:at] + bytes([byte]) + it[key][at + 1 :])
                    return i
            it, key = self.place(node)
            # An error is only a name.
            value = right[1] if key == "tx_error" else self.read(right)
            if mark != "=":
                old = it.get(key, 0)
                value = self.two(mark[0], old, value)
            # `{}` for an account has nothing but what an account has by itself.
            it[key] = {} if value == [] and isinstance(key, int) else value
            return i
        if node[0] == "call" and node[1][0] == "name":
            of, _, method = node[1][1].rpartition(".")
            args = [self.read(it) for _, it in node[2]]
            target = self.table(("name", of))
            if method == "erase":
                target.pop(whole(args[0]), None)
                return i
            if method in ("emplace_back", "push_back") and isinstance(target, list):
                target.append(args[0])
                return i
            if method in ("insert", "emplace", "try_emplace") and len(args) == 2:
                target[whole(args[0])] = args[1]
                return i
        raise Unknown

    # ---- What comes of it

    def accounts(self):
        found = {}
        for name, it in self.known["pre"].items():
            if isinstance(it, list) and not it:
                it = {}
            slots = it.get("storage", {})
            slots = {whole(a): whole(b) for a, b in (slots.items() if isinstance(slots, dict) else slots)}
            code = it.get("code", b"")
            found[name] = (
                # The field has 64 bits, so `~uint64_t{0}` is the highest nonce.
                whole(it.get("nonce", 0)) % 2**64, whole(it.get("balance", 0)),
                bytes(self.code(code) if code else b""), slots,
            )
        return found

    def transaction(self):
        tx = self.known["tx"]
        blobs = authorizations = None
        if tx["type"] == "blob":
            blobs = (whole(tx.get("max_blob_gas_price", 0)), [whole(it) for it in tx["blob_hashes"]])
        if tx["type"] == "set_code":
            authorizations = [self.signed(it) for it in tx.get("authorization_list", [])]
        to, given = tx.get("to"), tx["data"]
        return Transaction(
            sender=whole(tx["sender"]), nonce=whole(tx["nonce"]), gas=whole(tx["gas_limit"]),
            to=None if to is None else whole(to), value=whole(tx["value"]), max_fee=whole(tx["max_gas_price"]),
            max_tip=whole(tx["max_priority_gas_price"]), input=bytes(self.code(given) if given else b""),
            chain=None if tx["type"] == "legacy" and not tx["chain_id"] and "v" not in tx else whole(tx["chain_id"]),
            access=[(whole(a), [whole(key) for key in keys]) for a, keys in tx.get("access_list", [])],
            blobs=blobs, authorizations=authorizations,
        )

    def signed(self, it):
        numbers = {name: whole(it.get(name, 0)) for name in ("chain_id", "nonce", "y_parity", "r", "s")}
        place = whole(it["addr"])
        its = common.part("fork_types").Authorization(
            chain_id=U256(numbers["chain_id"]), address=lines.address(place), nonce=U64(numbers["nonce"]),
            y_parity=U8(numbers["y_parity"]), r=U256(numbers["r"]), s=U256(numbers["s"]),
        )
        return numbers["chain_id"], place, numbers["nonce"], authority(its)

    def block(self):
        its = self.known["block"]
        return common.BLOCK | {
            "number": whole(its["number"]), "gas_limit": whole(its["gas_limit"]), "base_fee": whole(its["base_fee"]),
            "coinbase": whole(its["coinbase"]), "timestamp": whole(its.get("timestamp", 0)), "slot": 0,
            "randao": whole(its.get("prev_randao", 0)), "excess_blob_gas": whole(its.get("excess_blob_gas", 0)),
        }

    def hashes(self):
        given = self.known["block_hashes"]
        return {whole(n): whole(it) for n, it in (given.items() if isinstance(given, dict) else given)}

    def differences(self, result, after, _):
        """What the test wants and the specification doesn't give"""
        wanted = self.known["expect"]
        if wanted.get("tx_error"):
            return [] if result == "invalid" else [f"wants the error {wanted['tx_error']}"]
        if result == "invalid":
            return ["wants the transaction to be valid"]
        wrong = []
        if result.split(":")[0] != wanted.get("status", "ok"):
            wrong.append(f"wants the status {wanted.get('status', 'ok')}")
        if "gas_used" in wanted and whole(wanted["gas_used"]) != common.used(result):
            wrong.append(f"wants the gas {whole(wanted['gas_used'])} and not {common.used(result)}")
        parts = result.split(":")[1].split(",")
        if "state_gas" in wanted and len(parts) > 2 and whole(wanted["state_gas"]) != int(parts[2], 16):
            wrong.append(f"wants the gas {whole(wanted['state_gas'])} for state and not {int(parts[2], 16)}")
        if wanted.get("output") is not None and bytes(self.code(wanted["output"])) != common.output(result):
            wrong.append("wants another output")
        post = {SENDER: {"exists": True}, COINBASE: {}} | wanted["post"]
        for place, it in post.items():
            if place not in after:
                if it.get("exists", True) and place != COINBASE:
                    wrong.append(f"wants the account {place:x}")
                continue
            nonce, balance, code, slots = after[place]
            if not it.get("exists", True):
                wrong.append(f"doesn't want the account {place:x}")
            if "nonce" in it and whole(it["nonce"]) != nonce:
                wrong.append(f"wants another nonce of {place:x}")
            if "balance" in it and whole(it["balance"]) != balance:
                wrong.append(f"wants another balance of {place:x}")
            if "code" in it and bytes(self.code(it["code"]) if it["code"] else b"") != code:
                wrong.append(f"wants another code of {place:x}")
            stored = {whole(a): whole(b) for a, b in it.get("storage", {}).items()}
            if {a: b for a, b in stored.items() if b} != slots:
                wrong.append(f"wants another storage of {place:x}")
        if self.is_whole:
            wrong += [f"doesn't want the account {place:x}" for place in after if place not in post]
        return wrong


def bodies(its):
    """Where the body of each test starts and ends, with the test's name"""
    i = 0
    while i < len(its):
        if its[i][1] == "TEST_F" and its[i + 2][1] == "state_transition":
            name, i = its[i + 4][1], i + 6
            start, depth = i + 1, 0
            while True:
                depth += {"{": 1, "}": -1}.get(its[i][1], 0)
                i += 1
                if depth == 0:
                    break
            yield name, start, i - 1
        else:
            i += 1


def constants(its, known):
    """What the file names before and between its tests"""
    scene, parser, i = Scene(known), Parser(its), 0
    while i < len(its) - 1:
        if its[i][1] == "constexpr":
            try:
                i = scene.statement(parser, its, i)
                continue
            except FAULTS:
                pass
        elif its[i][1] == "TEST_F":
            depth = 0
            while its[i][1] != "{":
                i += 1
            while True:
                depth += {"{": 1, "}": -1}.get(its[i][1], 0)
                i += 1
                if depth == 0:
                    break
            continue
        i += 1
    own = ("rev", "block", "pre", "expect", "tx", "block_reward", "block_hashes")
    return {name: it for name, it in scene.known.items() if name not in own}


def scenes(path):
    """For each test in a file its name and what it has said, or None"""
    its = tokens(path.read_text(), ".cpp")
    its += [("end", "", 0)] * 20
    known = constants(its, {})
    for name, start, end in bodies(its):
        scene = Scene(known)
        try:
            scene.run(its, start, end)
            yield name, scene, (scene.accounts(), scene.block(), scene.transaction(), scene.hashes())
        except FAULTS as error:
            yield name, None, scene.failed or repr(error)
