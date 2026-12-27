"""Takes blocks of a live chain from a node, as lines for `official`, which then runs them again.

    python node.py [--blobs MOST] [--jobs N] OUT URL BLOCK..

BLOCK is a number, or FIRST-LAST. URL is the node's JSON-RPC, such as http://127.0.0.1:8545. The node has to know the
state before and after each block, and to answer `debug_traceBlockByNumber` with geth's prestate tracer. This was tried
with Erigon 3.8.3. MOST is how many blobs fit in a block of the chain. If it isn't given, it is 21, as on mainnet since
BPO2. The lines go into the folder OUT, and `lines.py` describes them.

What a line wants is what the node says: the status, the gas and the logs of each transaction, and each account and slot
that the tracer or the rules of a block name, with their values after it. The node doesn't say what a message returns,
or what the two contracts for requests give: these are `?`. The specification isn't asked. If a block fails, look there
first whether the tracer has named all that the block reads: it leaves out some of what is looked at without enough gas.
"""

import argparse
import json
import os
import urllib.request
from functools import partial
from multiprocessing import Pool
from pathlib import Path

import lines
from fixtures import authority
from lines import Authorization, Transaction, number, word
from make import write

from ethereum_types.numeric import U8, U64, U256

BEACON_ROOTS, HISTORY = 0x000F3DF6D732807EF1319FB7B8BB8522D0BEAC02, 0x0000F90827F1C53A10CB7A02335B175320002935
# The contracts of EIP-7002 and EIP-7251: how many requests leave their queue in a block, and how many slots each has
QUEUES = {
    0x00000961EF480EB55E80D19AD83579A64C007002: (16, 3),
    0x0000BBDDC7CE488642FB579F8B00F3A590007251: (2, 4),
}


def ask(url, calls):
    """The answers to many calls, in their order"""
    answers = []
    for start in range(0, len(calls), 100):
        some = calls[start : start + 100]
        sent = [{"jsonrpc": "2.0", "id": i, "method": method, "params": it} for i, (method, *it) in enumerate(some)]
        request = urllib.request.Request(url, json.dumps(sent).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=600) as reply:
            found = json.load(reply)
        if not isinstance(found, list):
            raise RuntimeError(f"the node can't answer {len(some)} calls at once: {found}")
        # A node may leave one out, or give two for the same call. Then the rest must not move up.
        by_id = {it.get("id"): it for it in found}
        for i, call in enumerate(some):
            answer = by_id.get(i, {})
            if "result" not in answer:
                raise RuntimeError(f"the node can't answer {call}: {answer.get('error')}")
            answers.append(answer["result"])
    return answers


def read_authorization(it):
    """The chain, the address, the nonce, and who signed it"""
    values = [number(it[name]) for name in ("chainId", "address", "nonce", "yParity", "r", "s")]
    chain, place, nonce, parity, r, s = values
    signed = Authorization(U256(chain), lines.address(place), U64(nonce), U8(parity), U256(r), U256(s))
    return chain, place, nonce, authority(signed)


def read_transaction(tx):
    blobs = authorizations = None
    if "blobVersionedHashes" in tx:
        blobs = (number(tx["maxFeePerBlobGas"]), [number(it) for it in tx["blobVersionedHashes"]])
    if "authorizationList" in tx:
        authorizations = [read_authorization(it) for it in tx["authorizationList"]]
    return Transaction(
        sender=number(tx["from"]),
        nonce=number(tx["nonce"]),
        gas=number(tx["gas"]),
        to=number(tx["to"]) if tx["to"] else None,
        value=number(tx["value"]),
        max_fee=number(tx.get("maxFeePerGas", tx["gasPrice"])),
        max_tip=number(tx.get("maxPriorityFeePerGas", tx["gasPrice"])),
        chain=number(tx["chainId"]) if tx.get("chainId") else None,
        input=bytes.fromhex(tx["input"][2:]),
        access=[(number(it["address"]), [*map(number, it["storageKeys"])]) for it in tx.get("accessList") or ()],
        blobs=blobs,
        authorizations=authorizations,
    )


def touched(block, transactions, traces, heads):
    """The accounts and slots that a block may touch. `heads` are the starts of the two queues."""
    time = number(block["timestamp"])
    found = {
        BEACON_ROOTS: {time % 8191, time % 8191 + 8191},
        HISTORY: {(number(block["number"]) - 1) % 8191},
        number(block["miner"]): set(),
    }
    for (place, (most, size)), head in zip(QUEUES.items(), heads, strict=True):
        found[place] = {*range(4), *range(4 + size * head, 4 + size * (head + most))}
    add = lambda place, keys=(): found.setdefault(place, set()).update(keys)  # noqa: E731
    for trace in traces:
        result = trace["result"]
        for state in (result["pre"], result["post"]) if "post" in result else (result,):
            for place, account in state.items():
                add(number(place), map(number, account.get("storage", ())))
    for tx in transactions:
        for place, keys in tx.access:
            add(place, keys)
        for _, place, _, signer in tx.authorizations or ():
            add(place)
            add(signer or place)
    for it in block["withdrawals"]:
        add(number(it["address"]))
    return found


def state(url, places, at):
    """The nonce, balance, code and storage of each account after a block, as a field of a line"""
    calls, methods = [], ("eth_getTransactionCount", "eth_getBalance", "eth_getCode")
    for place, keys in places.items():
        name = f"0x{lines.address(place).hex()}"
        calls += [(method, name, hex(at)) for method in methods]
        calls += [("eth_getStorageAt", name, f"0x{word(key).hex()}", hex(at)) for key in keys]
    answers, found = iter(ask(url, calls)), {}
    for place, keys in places.items():
        nonce, balance, code = (next(answers) for _ in methods)
        slots = {key: number(next(answers)) for key in keys}
        found[place] = number(nonce), number(balance), bytes.fromhex(code[2:]), slots
    return lines.show_accounts(found)


def hexes(text):
    """The digits of some bytes from a node, which has to have sent bytes: anything else could end the line"""
    return lines.hexes(bytes.fromhex(text.removeprefix("0x")))


def show_logs(logs):
    shown = []
    for it in logs:
        topics = ",".join(f"{number(topic):x}" for topic in it["topics"])
        shown.append(f"{number(it['address']):x}:{topics}:{hexes(it['data'])}")
    return ";".join(shown) or "-"


def take(url, most_blobs, n):
    """The line of a block"""
    at, first = hex(n), max(n - 256, 0)
    tracers = [{"tracer": "prestateTracer", "tracerConfig": {"diffMode": is_diff}} for is_diff in (False, True)]
    queues = [("eth_getStorageAt", f"0x{lines.address(it).hex()}", "0x2", hex(n - 1)) for it in QUEUES]
    block, receipts, plain, changes, chain, *heads = ask(url, [
        ("eth_getBlockByNumber", at, True),
        ("eth_getBlockReceipts", at),
        *(("debug_traceBlockByNumber", at, it) for it in tracers),
        ("eth_chainId",),
        *queues,
    ])
    earlier = ask(url, [("eth_getBlockByNumber", hex(i), False) for i in range(first, n)])
    hashes = ",".join(f"{first + i:x}={number(it['hash']):x}" for i, it in enumerate(earlier))
    names = ("number", "timestamp", "miner", "gasLimit", "baseFeePerGas", "mixHash", "excessBlobGas")
    transactions = [read_transaction(tx) for tx in block["transactions"]]
    places = touched(block, transactions, [*plain, *changes], map(number, heads))
    results = [f"{'ok' if number(it['status']) else 'fails'}:{number(it['gasUsed']):x}:?" for it in receipts]
    return " ".join([
        "=",
        lines.show_block(*(number(block[name]) for name in names), number(chain), most_blobs),
        hashes,
        f"{number(block['parentHash']):x},{number(block['parentBeaconBlockRoot']):x}",
        "|".join("/".join(tx.show()) for tx in transactions) or "-",
        ";".join(f"{number(it['address']):x}:{number(it['amount']):x}" for it in block["withdrawals"]) or "-",
        ";".join(results) or "-",
        "|".join(show_logs(it["logs"]) for it in receipts) or "-",
        ":".join([
            "".join(str(number(tx["type"])) for tx in block["transactions"]),
            hexes(block["receiptsRoot"]),
            hexes(block["logsBloom"]),
            "?",
        ]),
        "?",
        "-",
        state(url, places, n - 1),
        state(url, places, n),
        f"block-{n}\n",
    ])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blobs", type=int, default=21)
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    parser.add_argument("out", type=Path)
    parser.add_argument("url")
    parser.add_argument("blocks", nargs="+")
    options = parser.parse_args()
    wanted = []
    for text in options.blocks:
        first, _, last = text.partition("-")
        wanted += range(int(first), int(last or first) + 1)
    with Pool(options.jobs) as pool:
        texts = pool.map(partial(take, options.url, options.blobs), wanted, chunksize=1)
    write(options.out, texts)
    print(f"{len(texts)} blocks")


if __name__ == "__main__":
    main()
