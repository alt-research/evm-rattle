"""Takes blocks of a live chain that follows Amsterdam from a node, as they were sent, for `official`.

    python live.py [--schedule N] OUT URL FIRST-LAST..

URL is the node's JSON-RPC. The node has to know the state before each FIRST, and to answer `eth_getBlockAccessList`. It
needs no tracing, so public nodes will do for the last few blocks. This was tried with Reth 2.12.1 and Geth 1.17.12. N
is 0 for Osaka's room for blobs, 1 for BPO1's and 2, as if none is given, for BPO2's. The lines go into the folder OUT,
and `lines.py` describes them.

A block's access list names each account and slot that the block looks at, and what it leaves in them. So the state
before FIRST is asked for, and the lists give the states after that. The bytes of the block, its transactions and the
block before are put together from what the node says of them, and have to have the hashes that the chain gives them.

One thing in a block is changed: the root of the state in its header, which would take all accounts. It becomes the root
of the accounts that these blocks look at, as the lists leave them, and the specification's own code finds it. So
`official` checks these blocks as any others: the signatures, all of the header, the gas, the receipts, the requests,
the access list, and the state as far as the blocks look at it.
"""

import argparse
import os
import time
from pathlib import Path
from urllib.error import HTTPError

# `lines.py` reads this.
os.environ["EVM_FORK"] = "amsterdam"

import lines  # noqa: E402
from lines import number  # noqa: E402
from make import write  # noqa: E402
from node import ask  # noqa: E402

from ethereum.crypto.hash import keccak256  # noqa: E402
from ethereum_rlp import rlp  # noqa: E402

# What a header has, in its order, with the names that a node uses. The last two are new in Amsterdam.
DATA, NUMBER = bytes.fromhex, int
HEADER = [
    ("parentHash", DATA), ("sha3Uncles", DATA), ("miner", DATA), ("stateRoot", DATA), ("transactionsRoot", DATA),
    ("receiptsRoot", DATA), ("logsBloom", DATA), ("difficulty", NUMBER), ("number", NUMBER), ("gasLimit", NUMBER),
    ("gasUsed", NUMBER), ("timestamp", NUMBER), ("extraData", DATA), ("mixHash", DATA), ("nonce", DATA),
    ("baseFeePerGas", NUMBER), ("withdrawalsRoot", DATA), ("blobGasUsed", NUMBER), ("excessBlobGas", NUMBER),
    ("parentBeaconBlockRoot", DATA), ("requestsHash", DATA), ("blockAccessListHash", DATA), ("slotNumber", NUMBER),
]  # fmt: skip
STATE_ROOT = 3
NO_CODE = keccak256(b"")


def batches(calls):
    """These calls in groups that a node answers at once: up to 100, which ask for up to 1000 slots"""
    batch, slots = [], 0
    for call in calls:
        more = len(call[2]) if call[0] == "eth_getProof" else 0
        if batch and (len(batch) == 100 or slots + more > 1000):
            yield batch
            batch, slots = [], 0
        batch.append(call)
        slots += more
    if batch:
        yield batch


def patiently(url, calls):
    """The answers to many calls. If the node says that it has too much to do, this waits as long as the node wants, but
    no longer than five minutes at a time."""
    answers = []
    for batch in batches(calls):
        for tries in range(20):
            try:
                answers += ask(url, batch)
                break
            except HTTPError as error:
                if error.code not in (429, 503) or tries == 19:
                    raise
                wait = error.headers.get("Retry-After") or ""
                time.sleep(min(int(wait), 300) if wait.isdecimal() else 10)
    return answers


def data(text):
    return bytes.fromhex((text or "0x")[2:])


def digits(text):
    """A number as RLP has it, without zeros in front"""
    n = number(text)
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def checked(what, encoded, wanted):
    """These bytes, if they have the hash that the node names"""
    if keccak256(encoded) != data(wanted):
        raise RuntimeError(f"{what} doesn't have the hash {wanted}")
    return encoded


def header(block):
    """The fields of a block's header"""
    fields = [(data if kind is DATA else digits)(block[name]) for name, kind in HEADER if name in block]
    checked(f"the header of block {number(block['number'])}", rlp.encode(fields), block["hash"])
    return fields


def transaction(tx):
    """A transaction as a block has it: a list if it is a legacy one, and otherwise bytes"""
    kind = number(tx["type"])
    access = [[data(it["address"]), [*map(data, it["storageKeys"])]] for it in tx.get("accessList") or ()]
    fees = ["maxPriorityFeePerGas", "maxFeePerGas"] if kind >= 2 else ["gasPrice"]
    fields = [digits(tx["chainId"])] if kind else []
    fields += [digits(tx[name]) for name in ("nonce", *fees, "gas")]
    fields += [data(tx["to"]), digits(tx["value"]), data(tx["input"])]
    if kind:
        fields.append(access)
    if kind == 3:
        fields += [digits(tx["maxFeePerBlobGas"]), [*map(data, tx["blobVersionedHashes"])]]
    if kind == 4:
        names = ("nonce", "yParity", "r", "s")
        signed = tx["authorizationList"]
        fields.append([[digits(it["chainId"]), data(it["address"]), *(digits(it[n]) for n in names)] for it in signed])
    fields += [digits(tx[name]) for name in ("yParity" if kind else "v", "r", "s")]
    encoded = rlp.encode(fields)
    if kind:
        encoded = bytes([kind]) + encoded
    checked("a transaction", encoded, tx["hash"])
    return encoded if kind else fields


def writes(it):
    """The slots that an account's part of an access list writes, each with its changes. Reth and Geth name them
    differently."""
    return {to.get("slot") or to["key"]: to.get("slotChanges") or to["changes"] for to in it["storageChanges"]}


def last(changes):
    """The value after the last of some changes, whose name differs between nodes too"""
    [value] = [value for name, value in changes[-1].items() if name not in ("blockAccessIndex", "index")]
    return value


def state(url, accesses, at):
    """What these access lists look at, as it is after block `at`: the nonce, the balance, the code and the slots of
    each account"""
    places = {}
    for it in accesses:
        slots = places.setdefault(it["address"], {})
        slots |= dict.fromkeys(map(number, [*it["storageReads"], *writes(it)]))
    # Nodes take 1024 slots in a call and no more.
    proofs = []
    for place, slots in places.items():
        keys = [f"0x{slot:064x}" for slot in slots]
        proofs += [("eth_getProof", place, keys[i : i + 1000], hex(at)) for i in range(0, len(keys) or 1, 1000)]
    accounts = {}
    for (_, place, *_), it in zip(proofs, patiently(url, proofs), strict=True):
        accounts.setdefault(place, it | {"storageProof": []})["storageProof"].extend(it["storageProof"])
    coded = [place for place, it in accounts.items() if data(it["codeHash"]) not in (NO_CODE, bytes(32))]
    codes = dict(zip(coded, patiently(url, [("eth_getCode", place, hex(at)) for place in coded]), strict=True))
    found = {}
    for place, it in accounts.items():
        slots = {slot: number(to["value"]) for slot, to in zip(places[place], it["storageProof"], strict=True)}
        found[number(place)] = number(it["nonce"]), number(it["balance"]), data(codes.get(place)), slots
    return found


def after(before, accesses):
    """The state that a block leaves, from its access list"""
    found = dict(before)
    for it in accesses:
        place = number(it["address"])
        nonce, balance, code, slots = found[place]
        if it["nonceChanges"]:
            nonce = number(last(it["nonceChanges"]))
        if it["balanceChanges"]:
            balance = number(last(it["balanceChanges"]))
        if it["codeChanges"]:
            code = data(last(it["codeChanges"]))
        changed = {number(slot): number(last(changes)) for slot, changes in writes(it).items()}
        found[place] = nonce, balance, code, slots | changed
    return found


def take(url, schedule, first, final):
    """The lines of these blocks"""
    earlier = range(max(first - 256, 0), first)
    heads = patiently(url, [("eth_getBlockByNumber", hex(n), False) for n in earlier])
    blocks = patiently(url, [("eth_getBlockByNumber", hex(n), True) for n in range(first, final + 1)])
    lists = patiently(url, [("eth_getBlockAccessList", hex(n)) for n in range(first, final + 1)])
    [chain] = patiently(url, [("eth_chainId",)])
    now = state(url, [it for accesses in lists for it in accesses], first - 1)
    chained, texts = [*heads, *blocks], []
    for i, (block, accesses) in enumerate(zip(blocks, lists, strict=True), len(heads)):
        before, now = now, after(now, accesses)
        # Only what this block looks at
        before = {number(it["address"]): before[number(it["address"])] for it in accesses}
        root = lines.state_root(lines.trie(lines.clean({place: now[place] for place in before})))
        fields = header(block)
        fields[STATE_ROOT] = root
        paid = [[digits(it["index"]), digits(it["validatorIndex"]), data(it["address"]), digits(it["amount"])]
                for it in block["withdrawals"]]  # fmt: skip
        encoded = rlp.encode([fields, [*map(transaction, block["transactions"])], [], paid])
        parent = chained[i - 1]
        rules = f"a:{schedule}:{number(chain):x}:{int('slotNumber' in parent)}"
        hashes = ",".join(f"{number(it['number']):x}={number(it['hash']):x}" for it in chained[max(i - 256, 0) : i])
        wanted = f"valid:{keccak256(rlp.encode(fields)).hex()}"
        name = f"block-{number(block['number'])}"
        shown = ["@", rules, rlp.encode(header(parent)).hex(), hashes, encoded.hex(), wanted]
        texts.append(" ".join([*shown, lines.show_accounts(before), name]) + "\n")
    return texts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--schedule", type=int, default=2)
    parser.add_argument("out", type=Path)
    parser.add_argument("url")
    parser.add_argument("blocks", nargs="+")
    options = parser.parse_args()
    texts = []
    for text in options.blocks:
        first, _, final = text.partition("-")
        texts += take(options.url, options.schedule, int(first), int(final or first))
    write(options.out, texts)
    print(f"{len(texts)} blocks")


if __name__ == "__main__":
    main()
