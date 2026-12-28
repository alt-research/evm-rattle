"""Nimbus's tests of single opcodes, the blocks `assembler:` in `tests/test_op_*.nim`. Each has some code and what the
stack, the memory, the storage, the logs and the output have to be at its end.

A line for `tests/official` shows neither the stack nor the memory. So the code also runs with some more at its end that
gives them back as output, once with one more item than the stack should have, which has to fail."""

import re

import common
from common import FORK
from lines import whole
from reader import OPCODES

# From `macro_assembler.nim`
ADDRESS, COINBASE = 0x460121576CC7DF020759730751F92BD62FD78DD6, 0xBB7B8287F3F0A933474A79EAE42CBCA977791171
KEY = 0x7A28B5BA57C53603B0B07B56BBA752F7784BF506FA95EDC395F5CF6C7514FE9D
# The forks that came after the one here
LATER = {"osaka": ("amsterdam", "bogota"), "amsterdam": ("bogota",)}[FORK]
NAMES = OPCODES | {"SLOTNUMBER": 0x4B, "BLOBBASEFEE": 0x4A}


class Unread(Exception):
    """A test that says something that this doesn't know"""


def data(text):
    return bytes.fromhex(text.removeprefix("0x"))


def texts(rows):
    return [it for row in rows for it in re.findall(r'"([^"]*)"', row)]


def words(rows):
    """Numbers as texts, or as a list"""
    listed = re.fullmatch(r"\s*\[([\d,\s]*)\]\s*", " ".join(rows))
    if listed:
        return [int(it) for it in listed[1].split(",") if it.strip()]
    return [int(it, 16) for it in texts(rows)]


def sections(text):
    """The parts of each test, by their names, as rows"""
    rows = [re.sub(r'(#(?=(?:[^"]*"[^"]*")*[^"]*$)).*', "", row).rstrip() for row in text.splitlines()]
    i = 0
    while i < len(rows):
        if rows[i].strip() != "assembler:":
            i += 1
            continue
        deep = len(rows[i]) - len(rows[i].lstrip())
        found, own, i = {}, None, i + 1
        while i < len(rows) and (not rows[i].strip() or len(rows[i]) - len(rows[i].lstrip()) > deep):
            row, inside = rows[i].strip(), len(rows[i]) - len(rows[i].lstrip())
            i += 1
            if not row:
                continue
            own = inside if own is None else own
            if inside == own:
                name, _, rest = row.partition(":")
                its = found[name.lower()] = [rest.strip()] if rest.strip() else []
            else:
                its.append(row)
        yield found


def code_of(rows):
    code = b""
    for row in rows:
        if row.startswith('"'):
            code += data(texts([row])[0])
            continue
        name, *rest = row.split(None, 1)
        if name.upper() not in NAMES:
            raise Unread(f"an opcode {name}")
        code += bytes([NAMES[name.upper()]]) + b"".join(map(data, texts(rest)))
    return code


def push(n):
    size = max(1, (n.bit_length() + 7) // 8)
    return bytes([0x5F + size]) + n.to_bytes(size, "big")


def logs_of(rows):
    """The address, the topics and the data of each log"""
    found = []
    for it in re.findall(r"\(([^()]*)\)", " ".join(rows)):
        topics = re.search(r"topics:\s*\[([^\]]*)\]", it)
        given = re.search(r'data:\s*"([^"]*)"', it)
        place = re.search(r'address:\s*"([^"]*)"', it)[1]
        found.append((int(place, 16), [int(n, 16) for n in texts([topics[1]] if topics else [])], data(given[1])))
    return found


def prepared(rows, constants):
    """What a test puts into the world before it runs"""
    found = {}
    for row in rows:
        if row == "vmState.mutateLedger:":
            continue
        code = re.fullmatch(r"ledger\.setCode\(acc, code\)", row)
        ether = re.fullmatch(r'ledger\.setBalance\(address"(0x\w+)", (0x\w+)\.u256\)', row)
        if code and constants:
            found[constants[0]] = (0, 0, constants[1], {})
        elif ether:
            found[int(ether[1], 16)] = (0, int(ether[2], 16), b"", {})
        else:
            raise Unread("a start in Nim")
    return found


def cases(text):
    """For each test its title and the runs of it, or why there are none. A run has a name, the world, the block, the
    transaction, and a function that says what isn't as the test wants."""
    held = re.search(r'acc = address"(0x\w+)"\s+code = hexToSeqByte\(((?:"\w+"(?:\s*&\s*)?)+)\)', text)
    constants = held and (int(held[1], 16), data("".join(texts([held[2]]))))
    block = common.BLOCK | {
        "number": 1, "timestamp": 0x1234, "coinbase": COINBASE, "gas_limit": 2**24, "base_fee": 1, "slot": 0,
        "randao": 1003,
    }
    sender = common.address_of(KEY)
    for its in sections(text):
        title = "".join(texts(its.get("title", []))) or "without a title"
        try:
            code, given = code_of(its.get("code", [])), b"".join(map(data, texts(its.get("data", []))))
            more = prepared(its.get("setup", []), constants)
        except Unread as left:
            yield title, None, str(left)
            continue
        is_later = "".join(its.get("fork", [])).lower() in LATER
        is_right = "".join(its.get("success", ["true"])) == "true"
        stack, memory = words(its.get("stack", [])), words(its.get("memory", []))
        base = 32 * len(memory) + 64

        def world(code):
            return {sender: (0, common.RICH, b"", {}), ADDRESS: (0, 1_000_000, code, {})} | more

        tx = common.call(ADDRESS, given, 5_000_000, 500, sender=sender, max_fee=1, max_tip=0)

        def end(result, after, logs, its=its, is_right=is_right):
            """What has to be after the code alone"""
            if is_right != result.startswith("ok"):
                return ["wants it to succeed" if is_right else "wants it to fail"]
            slots, wrong = after.get(ADDRESS, (0, 0, b"", {}))[3], []
            pairs = [int(it, 16) for it in texts(its.get("storage", []))]
            if any(slots.get(key, 0) != value for key, value in zip(pairs[::2], pairs[1::2])):
                wrong.append("wants another storage")
            if "output" in its and common.output(result) != b"".join(map(data, texts(its["output"]))):
                wrong.append("wants another output")
            shown = [(whole(it.address), [whole(topic) for topic in it.topics], bytes(it.data)) for it in logs]
            # Amsterdam also has one for the transaction's ether.
            shown = [it for it in shown if it[0] == ADDRESS]
            if "logs" in its and shown != logs_of(its["logs"]):
                wrong.append("wants other logs")
            return wrong

        def gives(what, wanted):
            def compare(result, after, logs):
                return [] if result.startswith("ok") and common.output(result) == wanted else [f"wants another {what}"]

            return compare

        def fails(result, after, logs):
            return ["wants fewer items on the stack"] if result.startswith("ok") else []

        in_memory = b"".join(it.to_bytes(32, "big") for it in memory)
        in_stack = b"".join(it.to_bytes(32, "big") for it in reversed(stack))
        runs = [("", code, end)]
        if is_right and not is_later:
            # The items one after the other, and what gives them back
            def store(count):
                return b"".join(push(base + 32 * i) + b"\x52" for i in range(count))

            stored = code + store(len(stack)) + push(32 * len(stack)) + push(base) + b"\xf3"
            runs.append(("/stack", stored, gives("stack", in_stack)))
            runs.append(("/over", code + store(len(stack) + 1), fails))
            runs.append(("/memory", code + b"\x59\x5f\xf3", gives("memory", in_memory)))
            _, [(result, _, _)] = common.run("end", world(code + b"\xfe"), [tx], block)
            if result.startswith("ok") or code[-1:] in (b"\xe6", b"\xe7", b"\xe8"):
                # It stops before its end, so nothing that comes after it runs, or its last opcode takes the next byte.
                runs = runs[:1]
        yield title, [(kind, world(it), block, tx, None if is_later else wanted) for kind, it, wanted in runs], ""
