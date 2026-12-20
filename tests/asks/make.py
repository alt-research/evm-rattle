"""Writes logs and what the contracts of the protocol answer, and the requests that Ethereum's own specification
makes of them.

    python make.py OUT COUNT SEED

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. Each line is LOGS ANSWERS DEPOSITS HASH. A log is ADDRESS:TOPICS:BYTES, and the logs have `|` between
them. The answers have commas between them, and an empty one is `-`. DEPOSITS are the bytes of all deposits, and HASH
is the hash of the requests, or they are `invalid -` where the specification refuses the block.

The logs go into receipts, of which `parse_deposit_requests` makes the deposits. The requests are put together as
`process_general_purpose_requests` does it, and `compute_requests_hash` hashes them. Half of the lines are for Osaka,
with two answers, and half for Amsterdam, with four.

Most logs are deposits. Some have a small mistake: in a byte, in the size, in the address or in the topics.
"""

import random
import sys

from ethereum.exceptions import InvalidBlock
from ethereum.forks.amsterdam import fork as amsterdam
from ethereum.forks.amsterdam import requests as amsterdam_requests
from ethereum.forks.amsterdam import vm as amsterdam_vm
from ethereum.forks.amsterdam.blocks import Log as AmsterdamLog
from ethereum.forks.amsterdam.transactions import LegacyTransaction as AmsterdamTransaction
from ethereum.forks.osaka import fork as osaka
from ethereum.forks.osaka import requests as osaka_requests
from ethereum.forks.osaka import vm as osaka_vm
from ethereum.forks.osaka.blocks import Log as OsakaLog
from ethereum.forks.osaka.transactions import LegacyTransaction as OsakaTransaction
from ethereum.merkle_patricia_trie import trie_set
from ethereum_rlp import rlp
from ethereum_types.bytes import Bytes, Bytes0, Bytes20, Bytes32
from ethereum_types.numeric import U256, Uint

FORKS = [
    (osaka, osaka_requests, osaka_vm, OsakaLog, OsakaTransaction, 2),
    (amsterdam, amsterdam_requests, amsterdam_vm, AmsterdamLog, AmsterdamTransaction, 4),
]
CONTRACT = 0x00000000219AB540356CBB839CBE05303D7705FA
EVENT = 0x649BBC62D0E31342AFEA4E5CD82D4049E7E1EE912FC0889AA790803BE39038C5


def word(number):
    return number.to_bytes(32, "big")


def deposit_bytes(rng):
    """The data of a deposit's log, as the contract writes it"""
    fields = [(160, 48), (256, 32), (320, 8), (384, 96), (512, 8)]
    data = bytearray(576)
    for i, (at, size) in enumerate(fields):
        data[32 * i : 32 * i + 32] = word(at)
        data[at : at + 32] = word(size)
        data[at + 32 : at + 32 + size] = rng.randbytes(size)
    # What is between the fields is anything.
    for at in (240, 360):
        if rng.random() < 0.3:
            data[at : at + 16] = rng.randbytes(16)
    return data


def one_log(rng):
    address, topics, data = CONTRACT, [EVENT], deposit_bytes(rng)
    kind = rng.random()
    if kind < 0.2:
        data[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
    elif kind < 0.25:
        # In the words that say where a field starts and how long it is
        at = rng.choice([0, 32, 64, 96, 128, 160, 256, 320, 384, 512]) + rng.randrange(32)
        data[at] ^= 1 << rng.randrange(8)
    elif kind < 0.3:
        other = bytearray(rng.randbytes(rng.randrange(700)))
        data = rng.choice([data[:-1], data + b"\0", data[:544], bytearray(), other])
    elif kind < 0.36:
        address = rng.choice([CONTRACT ^ (1 << rng.randrange(160)), rng.getrandbits(160), 0])
    elif kind < 0.42:
        topics = rng.choice([[], [EVENT ^ (1 << rng.randrange(256))], [rng.getrandbits(256), EVENT], [0]])
    elif kind < 0.46:
        topics = [EVENT] + [rng.getrandbits(256) for _ in range(rng.randrange(1, 4))]
    return address, topics, bytes(data)


def answer(rng):
    kind = rng.random()
    if kind < 0.4:
        return b""
    return rng.randbytes(rng.choice([1, 2, 31, 55, 56, 76, 116, 152, rng.randrange(1, 400)]))


def wanted(rng, logs, answers, which):
    fork, requests, vm, log_type, transaction, _ = FORKS[which]
    output = vm.BlockOutput()
    tx = transaction(U256(0), Uint(0), Uint(0), Bytes0(), U256(0), Bytes(), U256(27), U256(1), U256(1))
    # The logs are spread over receipts.
    at, index = 0, 0
    while at < len(logs) or index == 0:
        count = rng.randrange(0, 4)
        mine = tuple(
            log_type(Bytes20(a.to_bytes(20, "big")), tuple(Bytes32(word(t)) for t in topics), Bytes(data))
            for a, topics, data in logs[at : at + count]
        )
        key = rlp.encode(Uint(index))
        trie_set(output.receipts_trie, key, fork.make_receipt(tx, None, Uint(0), mine))
        output.receipt_keys += (key,)
        at, index = at + count, index + 1
    try:
        deposits = requests.parse_deposit_requests(output)
    except InvalidBlock:
        return "invalid -"
    made = [requests.DEPOSIT_REQUEST_TYPE + deposits] if len(deposits) > 0 else []
    for kind, it in enumerate(answers):
        if len(it) > 0:
            made.append(bytes([kind + 1]) + it)
    return f"{deposits.hex() or '-'} {requests.compute_requests_hash(made).hex()}"


def main():
    out, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    rng = random.Random(seed)
    valid = 0
    with open(out, "w") as file:
        for i in range(count):
            which = i % 2
            logs = [one_log(rng) for _ in range(rng.choice([0, 1, 1, 2, 3, rng.randrange(8)]))]
            answers = [answer(rng) for _ in range(FORKS[which][5])]
            result = wanted(rng, logs, answers, which)
            valid += not result.startswith("invalid")
            shown = "|".join(
                f"{a:x}:{','.join(f'{t:x}' for t in topics) or '-'}:{data.hex() or '-'}" for a, topics, data in logs
            )
            file.write(f"{shown or '-'} {','.join(it.hex() or '-' for it in answers)} {result}\n")
    print(f"{count} cases, {valid} of them valid")


main()
