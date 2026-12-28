"""The vectors that other clients keep for the precompiled contracts and for the arithmetic, read from their files.

`contracts` gives lines for `tests/contracts`, `words` for `tests/words`, and `programs` runs each operation as a
contract, for `tests/official`."""

import csv
import json
import re
from collections import Counter
from dataclasses import dataclass
from hashlib import new, sha256
from types import SimpleNamespace

import common
import lines

from reader import tokens

from ethereum.crypto.hash import keccak256
from ethereum_types.bytes import Bytes
from ethereum_types.numeric import Uint

ExceptionalHalt = lines.part("vm.exceptions").ExceptionalHalt
PRE_COMPILED = lines.part("vm.precompiled_contracts.mapping").PRE_COMPILED_CONTRACTS
CONTRACTS = {int.from_bytes(place, "big"): contract for place, contract in PRE_COMPILED.items()}
PLENTY = 2**40
# In place of an output that a client doesn't tell
UNKNOWN = "unknown"
# Of the curve secp256k1
PRIME = 2**256 - 2**32 - 977
ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

# What the names of the files say about the contract, the first that fits
NAMES = [
    ("ecrec", 0x01), ("sha256", 0x02), ("ripemd", 0x03), ("identity", 0x04), ("modexp", 0x05), ("p256", 0x100),
    ("blake2", 0x09), ("point_?eval", 0x0A), ("kzg", 0x0A),
    ("map_?(fp2|g2)|fp2_to_g2", 0x11), ("map_?(fp|g1)|fp_to_g1", 0x10),
    ("g1_?add|add_g1", 0x0B), ("g1_?(mul|msm)|(mul|msm|multiexp)_g1", 0x0C),
    ("g2_?add|add_g2", 0x0D), ("g2_?(mul|msm)|(mul|msm|multiexp)_g2", 0x0E), ("pairing", 0x0F),
]
BN254 = [("add", 0x06), ("mul", 0x07), ("pairing", 0x08)]


@dataclass
class Vector:
    file: str
    name: str
    address: int
    data: bytes
    # What the client wants: some bytes, or None if the contract has to fail
    wanted: bytes | None
    # The gas that the client wants, which may be that of an older fork
    gas: int | None = None


def contract_of(name):
    """The address that a file is about"""
    name = name.lower()
    if re.search("bn25[46]", name) or re.fullmatch("pairing(_istanbul)?.json", name):
        return next(place for text, place in BN254 if text in name)
    return next(place for text, place in NAMES if re.search(text, name))


def hexes(text):
    return bytes.fromhex(text.removeprefix("0x"))


# ---- The files


def geth_json(path, name):
    """The form that go-ethereum uses, and Erigon, Nethermind, Nimbus and EthereumJS too"""
    text = path.read_text()
    # One of Nimbus's files has a comma too many.
    data = json.loads(re.sub(r",(\s*[\]}])", r"\1", text))
    for i, it in enumerate(data["data"] if isinstance(data, dict) else data):
        wanted = None if "ExpectedError" in it else hexes(it["Expected"])
        yield Vector(name, it.get("Name", str(i)), contract_of(path.name), hexes(it["Input"]), wanted, it.get("Gas"))


def besu_csv(path, name):
    """The form of Besu: a row that has to fail says why in its last column."""
    for i, row in enumerate(csv.DictReader(path.read_text().splitlines())):
        wanted = None if not row["result"] else hexes(row["result"])
        gas = int(row["gas"]) if row["gas"] else None
        title = f"{i} {row['notes'] or ''}".strip()
        yield Vector(name, title, contract_of(path.name), hexes(row["input"]), wanted, gas)


def besu_kzg(path, name):
    data = json.loads(path.read_text())
    for i, it in enumerate(data["TestCases"]):
        wanted = hexes(data["PrecompileReturnValue"]) if it["Valid"] else None
        yield Vector(name, f"{i} {it['FailureMode']}".strip(), 0x0A, hexes(it["Input"]), wanted)


def ethrex_table(path, name):
    """The input with the output, or `!` and maybe an error, and in one file also the contract and the gas"""
    for row in path.read_text().splitlines():
        if row.startswith("#"):
            continue
        what, *its = row.split("\t")
        if path.name == "precompiles.tsv":
            address, data, gas, wanted = its
            wanted = None if wanted.startswith("!") else hexes(wanted)
            yield Vector(name, what, int(address, 16), hexes(data), wanted, int(gas))
        elif path.name == "kzg.tsv":
            commitment, z, y, proof = (hexes(its[0])[a:b] for a, b in ((0, 48), (48, 80), (80, 112), (112, 160)))
            yield kzg(name, what, z, y, commitment, proof, its[1] == "01")
        else:
            yield Vector(name, what, contract_of(path.name), hexes(its[0]), None if its[1] == "!" else hexes(its[1]))


def kzg(file, name, z, y, commitment, proof, is_right):
    """A proof as the input of the contract, which wants the hash of the commitment too"""
    data = b"\x01" + sha256(commitment).digest()[1:] + z + y + commitment + proof
    wanted = (4096).to_bytes(32, "big") + bytes.fromhex(
        "73eda753299d7d483339d80809a1d80553bda402fffe5bfeffffffff00000001"
    )
    return Vector(file, name, 0x0A, data, wanted if is_right else None)


def ckzg_yaml(path, name):
    its = dict(re.findall(r"^\s*(\w+): '?([^'\n]*)'?$", path.read_text(), re.M))
    parts = [hexes(its[it]) for it in ("z", "y", "commitment", "proof")]
    yield kzg(name, path.parent.name, *parts, its["output"] == "true")


# ---- Wycheproof

HASHES = {"SHA-256": "sha256", "SHA-512": "sha512", "SHA3-256": "sha3_256", "SHA3-512": "sha3_512"}
HASHES |= {"SHAKE128": "shake_128", "SHAKE256": "shake_256"}


def digest(name, message):
    """The hash of a message, cut to 32 bytes as ECDSA wants it"""
    its = new(HASHES[name], message)
    return its.digest(*({"SHAKE128": [32], "SHAKE256": [64]}.get(name, [])))[:32]


def read_der(text):
    """The two numbers of a signature in DER, or nothing if anything about it isn't as it has to be"""
    def number(at):
        if text[at : at + 1] != b"\x02" or at + 2 > len(text):
            return None
        size = text[at + 1]
        its = text[at + 2 : at + 2 + size]
        is_short = len(its) == size > 0 and size < 128 and its[0] < 128
        if not is_short or (size > 1 and its[0] == 0 and its[1] < 128):
            return None
        return int.from_bytes(its, "big"), at + 2 + size

    if text[:1] != b"\x30" or len(text) < 2:
        return None
    start = 2
    if text[1] == 0x81 and len(text) > 2 and text[2] > 127:
        start = 3
    elif text[1] > 127:
        return None
    if text[start - 1] != len(text) - start:
        return None
    first = number(start)
    second = number(first[1]) if first else None
    return (first[0], second[0]) if second and second[1] == len(text) else None


def wycheproof(path, name, skipped):
    """Signatures and whether they are right. What isn't two numbers of 32 bytes can't be given to a contract."""
    data = json.loads(path.read_text())
    is_r1 = "secp256r1" in path.name
    for group in data["testGroups"]:
        point = hexes(group["publicKey"]["uncompressed"])[1:]
        for test in group["tests"]:
            signature = hexes(test["sig"])
            if "p1363" in path.name:
                half = len(signature) // 2
                is_whole = len(signature) == 64
                pair = (int.from_bytes(signature[:half], "big"), int.from_bytes(signature[half:], "big"))
                pair = pair if is_whole else None
            else:
                pair = read_der(signature)
            if pair is None or max(pair) >= 2**256:
                assert test["result"] != "valid", f"{path.name} {test['tcId']} can be read"
                skipped[f"{name}: a signature that isn't two numbers of 32 bytes"] += 1
                continue
            r, s = (n.to_bytes(32, "big") for n in pair)
            hashed, what = digest(group["sha"], hexes(test["msg"])), f"{test['tcId']} {test['comment']}"
            if is_r1:
                right = (1).to_bytes(32, "big") if test["result"] == "valid" else b""
                yield Vector(name, what, 0x100, hashed + r + s + point, right)
                continue
            # The contract gives back who signed.
            signer = bytes(12) + keccak256(point)[12:]
            both = [hashed + v.to_bytes(32, "big") + r + s for v in (27, 28)]
            found = [(answer(1, data) or (0, b""))[1] for data in both]
            is_right = test["result"] == "valid"
            # If the point's x was over the order, only v = 29 or 30 gives the signer, which Ethereum doesn't have.
            is_over = is_right and pair[0] + ORDER < PRIME and signer not in found
            # Bitcoin alone refuses a large s.
            is_bitcoins = "bitcoin" in path.name and not is_right and pair[1] > ORDER // 2 and signer in found
            for v, (data, its) in enumerate(zip(both, found, strict=True), 27):
                if is_over or is_bitcoins or (is_right and its != signer and signer in found):
                    # Whom the contract gives here, the test doesn't say.
                    wanted = UNKNOWN
                else:
                    wanted = signer if is_right else its if its != signer else b""
                yield Vector(name, f"{what} v={v}", 0x01, data, wanted)


# ---- All files of a client

WHERE = {
    "geth": [("core/vm/testdata/precompiles/*.json", geth_json)],
    "erigon": [("execution/vm/testdata/precompiles/*.json", geth_json)],
    "nethermind": [("src/Nethermind/Nethermind.Evm.Test/PrecompileVectors/**/*.json", geth_json)],
    "nimbus": [("tests/fixtures/PrecompileTests/**/*.json", geth_json)],
    "ethereumjs": [("packages/evm/test/precompiles/bls/*.json", geth_json)],
    "besu": [
        ("evm/src/test/resources/org/hyperledger/besu/evm/precompile/*.csv", besu_csv),
        ("evm/src/test/resources/org/hyperledger/besu/evm/precompile/p256*.json", geth_json),
        ("evm/src/test/resources/org/hyperledger/besu/evm/precompile/pointEval*.json", besu_kzg),
    ],
    "ethrex": [
        ("crates/guest-program-v2/crates/crypto/tests/data/*.tsv", ethrex_table),
        ("crates/guest-program-v2/crates/evm/tests/data/precompiles.tsv", ethrex_table),
    ],
    "ckzg": [("tests/verify_kzg_proof/**/data.yaml", ckzg_yaml)],
    "wycheproof": [("testvectors_v1/ecdsa_secp256*.json", wycheproof)],
}


# Sources whose name says that they are about one contract, wherever they are
LITERALS = {
    "geth": ["crypto/**/*_test.go", "core/vm/*_test.go"], "erigon": ["execution/vm/*_test.go"],
    "besu": ["evm/src/test/java/**/precompile/*.java"],
    "nethermind": ["src/Nethermind/Nethermind.Evm.Test/**/*.cs"],
    "evmone": ["test/unittests/*.cpp"], "revm": ["crates/precompile/src/**/*.rs", "crates/precompile/bench/*.rs"],
    "ethrex": ["test/tests/levm/*.rs", "crates/guest-program-v2/crates/crypto/**/*.rs"],
    "ethereumjs": ["packages/evm/test/precompiles/**/*.ts"], "pyevm": ["tests/core/**/*precompile*.py"],
}
# Texts of fewer and of more bytes than these are left out: names of errors, and inputs that take minutes
SHORT, LONG = 20, 40_000


def literals(client, folder, skipped):
    """The texts of hexadecimal digits in the sources about a contract, each as an input for it: whole inputs, but also
    parts of one and answers, which are inputs as well"""
    known = set()
    for pattern in LITERALS.get(client, []):
        for path in sorted(folder.glob(pattern)):
            try:
                address = contract_of(path.name)
            except StopIteration:
                continue
            its, i = tokens(path.read_text(errors="replace"), path.suffix), 0
            while i < len(its):
                text = ""
                # Texts with nothing or a `+` in between are one.
                while i < len(its) and its[i][0] == "string":
                    text += its[i][1][1:-1].removeprefix("0x")
                    i += 1 + (i + 2 < len(its) and its[i + 1][1] == "+" and its[i + 2][0] == "string")
                i += 1
                text = re.sub(r"\\\n|\s", "", text)
                if len(text) < 2 * SHORT or not re.fullmatch("([0-9a-fA-F]{2})*", text):
                    continue
                data = bytes.fromhex(text)
                if (address, data) in known:
                    continue
                known.add((address, data))
                if len(data) > LONG:
                    skipped[f"an input of more than {LONG} bytes"] += 1
                elif address == 9 and len(data) == 213 and int.from_bytes(data[:4], "big") > 2**20:
                    skipped["more than 2^20 rounds of BLAKE2"] += 1
                else:
                    yield Vector(path.name, str(len(known)), address, data, UNKNOWN)


def vectors(client, folder, skipped):
    for pattern, read in WHERE.get(client, []):
        for path in sorted(folder.glob(pattern)):
            more = [skipped] if read is wycheproof else []
            yield from read(path, path.name, *more)


def answer(address, data, gas=PLENTY):
    """What the specification says: the gas that is left and the output, or nothing if the contract fails"""
    evm = SimpleNamespace(message=SimpleNamespace(data=Bytes(data)), gas_left=Uint(gas), output=b"")
    try:
        CONTRACTS[address](evm)
    except ExceptionalHalt:
        return None
    return int(evm.gas_left), bytes(evm.output)


def judge(what):
    """The lines of an address and an input, with enough gas, with just enough and with too little, and then whether
    the contract works, its output and its cost"""
    address, data = what
    found = answer(address, data)
    answers, cost = [(PLENTY, found)], None
    if found is not None:
        cost = PLENTY - found[0]
        # The gas has no other part in it than to be paid, so a slow contract needn't run again.
        answers.append((cost, (0, found[1])))
        if cost:
            answers.append((cost - 1, answer(address, data, cost - 1)))
    text = ""
    for gas, got in answers:
        shown = "fails" if got is None else f"{got[0]:x} {got[1].hex() or '-'}"
        text += f"{address:x} {gas:x} {data.hex() or '-'} {shown}\n"
    return text, found and found[1], cost


def compare(vector, output, cost):
    """Whether the client wants the same output, and the same gas, and None for what it doesn't say"""
    is_same = None if vector.wanted is UNKNOWN else output == vector.wanted
    return is_same, None if cost is None or vector.gas is None else cost == vector.gas


# ---- Arithmetic

# The operations of `tests/words`, by the names in the files
OPS = {"signext": "signextend"}


def words(client, folder):
    """The operation, its operands with the top of the stack first, and the result"""
    if client in ("geth", "erigon"):
        place = "core/vm/testdata" if client == "geth" else "execution/vm/testdata"
        for path in sorted((folder / place).glob("testcases_*.json")):
            name = path.stem.removeprefix("testcases_")
            for it in json.loads(path.read_text()):
                yield OPS.get(name, name), [int(it["Y"], 16), int(it["X"], 16)], int(it["Expected"], 16)
    if client == "ethrex":
        path = folder / "crates/guest-program-v2/crates/primitives/tests/data/u256.json"
        for name, *operands, result in json.loads(path.read_text())["vectors"]:
            yield name, [int(it, 16) for it in operands], int(result, 16)


def word_line(name, operands, result):
    """`tests/words` has no GT and SGT, which are LT and SLT the other way round."""
    if name in ("gt", "sgt"):
        name, operands = name.replace("gt", "lt"), operands[::-1]
    return " ".join([name, *(f"{it:x}" for it in (*operands, 0, 0)[:3]), f"{result:x}"]) + "\n"


def word_program(name, operands):
    """A contract that works out the operation and returns the result"""
    ops = lines.Ops
    code = b"".join(bytes([0x7F]) + it.to_bytes(32, "big") for it in reversed(operands))
    return code + bytes([ops[name.upper()].value]) + bytes.fromhex("5f5260205ff3")


def run_word(task):
    """The line of the contract, and whether the specification has the client's result"""
    client, i, name, operands, result = task
    before = {common.SENDER: (0, common.RICH, b"", {}), common.TARGET: (1, 0, word_program(name, operands), {})}
    text, [(shown, _, _)] = common.run(f"{client}/{name}/{i}", before, [common.call()])
    return text[0] + "\n", common.output(shown) == result.to_bytes(32, "big")


def count_gas(found):
    """For each file how many vectors have the gas of this fork, and how many another"""
    seen = {}
    for file, is_same in found:
        seen.setdefault(file, Counter())[is_same] += 1
    return seen
