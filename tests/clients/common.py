"""What the scripts here share: running a transaction in Ethereum's own specification, and writing it as a line for
`tests/official`, whose `lines.py` describes the format."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "official"))

import lines
from lines import IS_AMSTERDAM, Transaction, clean, part

from cryptography.hazmat.primitives.asymmetric import ec
from ethereum.crypto.hash import keccak256
from ethereum_types.bytes import Bytes
from ethereum_types.numeric import Uint

FORK = lines.FORK
# The most blobs of a block, by which `lines.py` knows the numbers for blobs
MOST_BLOBS = 21 if IS_AMSTERDAM else 9
# No transaction may have more gas in Osaka. EIP-7825
MOST_GAS = 2**24

SENDER, TARGET, COINBASE = 0xA11CE << 100, 0xC0DE << 96, 0xC01BA5E
RICH = 10**24
BLOCK = {
    "number": 1000,
    "timestamp": 1_800_000_000,
    "coinbase": COINBASE,
    "gas_limit": 60_000_000,
    "base_fee": 7,
    "randao": int.from_bytes(keccak256(b"randao"), "big"),
    "excess_blob_gas": 0,
    "slot": 123_456,
}


def address_of(key):
    """The address of a secret key"""
    point = ec.derive_private_key(key, ec.SECP256K1()).public_key().public_numbers()
    return int.from_bytes(keccak256(point.x.to_bytes(32, "big") + point.y.to_bytes(32, "big"))[12:], "big")


def created(sender, nonce):
    """Where a contract goes that CREATE or a transaction makes"""
    return int.from_bytes(part("utils.address").compute_contract_address(lines.address(sender), Uint(nonce)), "big")


def created2(sender, salt, code):
    of = part("utils.address").compute_create2_contract_address
    return int.from_bytes(of(lines.address(sender), lines.word(salt), Bytes(code)), "big")


def call(to=TARGET, data=b"", gas=1_000_000, value=0, **more):
    """A transaction that pays the base fee and a tip of 1"""
    its = {"sender": SENDER, "nonce": 0, "max_fee": 100, "max_tip": 1, "chain": 1} | more
    return Transaction(gas=gas, to=to, value=value, input=bytes(data), **its)


def its_gas(tx):
    """What a transaction costs before its first step"""
    read = lines.read_transaction(tx.show(), 1)
    cost = part("transactions").calculate_intrinsic_cost(read, *([lines.address(tx.sender)] if IS_AMSTERDAM else []))
    return max(int(getattr(cost, name)) for name in vars(cost))


def run(name, before, transactions, block=BLOCK, hashes=None, chain=1):
    """The lines of some transactions that follow each other in a block, and what the specification says of each: the
    result, the logs and the world after it. `before` has the nonce, balance, code and storage of each account."""
    values = [block[it] for it in ("number", "timestamp", "coinbase", "gas_limit", "base_fee", "randao")]
    shown = lines.show_block(*values, block["excess_blob_gas"], chain, MOST_BLOBS, block["slot"])
    hashes = lines.show_hashes(block["number"]) if hashes is None else hashes
    world = lines.show_accounts(before)
    replay = lines.Replay(shown, hashes, world, block["excess_blob_gas"])
    found = []
    for tx in transactions:
        fields = tx.show()
        result, logs = replay.run(fields)
        found.append((fields, result, logs, replay.after()))
    text = []
    for i, (fields, result, logs, after) in enumerate(found):
        start = [shown, hashes if replay.asks_for_hash else "-"] if i == 0 else ["+", "-"]
        its = [*start, *fields, result, lines.show_logs(logs), world if i == 0 else "-", lines.show_accounts(after)]
        text.append(" ".join([*its, lines.show_name(name if len(found) == 1 else f"{name}#{i}")]))
    return text, [(result, logs, clean(after)) for _, result, logs, after in found]


def used(result):
    """The gas that a transaction has used"""
    return 0 if result == "invalid" else int(result.split(":")[1].split(",")[0], 16)


def output(result):
    text = result.split(":")[-1]
    return b"" if text in ("-", "invalid") else bytes.fromhex(text)
