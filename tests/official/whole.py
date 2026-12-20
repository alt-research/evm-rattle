"""Invents whole blocks, with withdrawals and with the system contracts, which are sometimes missing or have other code.
Ethereum's own specification says what they do."""

import random
from collections import Counter

from ethereum.forks.osaka import fork
from ethereum.utils.numeric import taylor_exponential
from ethereum_types.numeric import Uint

import invent
import lines
from invent import ABSENT, AUTHOR, BLOB, CONTRACTS, DELEGATED, NUMBER, OTHERS, PRECOMPILED, RICH, SENDER, TIME, TOP
from invent import WORD, contract, created, often
from lines import whole

# The system contracts, each with the code that its EIP gives
# EIP-4788: keeps the beacon roots
ROOTS = 0xF3DF6D732807EF1319FB7B8BB8522D0BEAC02
ROOTS_CODE = bytes.fromhex(
    "3373fffffffffffffffffffffffffffffffffffffffe14604d57602036146024575f5ffd5b5f35801560495762001fff81069081"
    "5414603c575f5ffd5b62001fff01545f5260205ff35b5f5ffd5b62001fff42064281555f359062001fff015500"
)
# EIP-2935: keeps the hashes of blocks
HISTORY = 0xF90827F1C53A10CB7A02335B175320002935
HISTORY_CODE = bytes.fromhex(
    "3373fffffffffffffffffffffffffffffffffffffffe14604657602036036042575f35600143038111604257611fff8143031160"
    "4257611fff9006545f5260205ff35b5f5ffd5b5f35611fff60014303065500"
)
# EIP-7002: collects requests for withdrawals
EXITS = 0x961EF480EB55E80D19AD83579A64C007002
EXITS_CODE = bytes.fromhex(
    "3373fffffffffffffffffffffffffffffffffffffffe1460cb5760115f54807fffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffff146101f457600182026001905f5b5f82111560685781019083028483029004916001019190604d56"
    "5b909390049250505036603814608857366101f457346101f4575f5260205ff35b34106101f45760015460010160015560035480"
    "6003026004013381556001015f35815560010160203590553360601b5f5260385f601437604c5fa0600101600355005b60035460"
    "02548082038060101160df575060105b5f5b8181146101835782810160030260040181604c02815460601b815260140181600101"
    "5481526020019060020154807fffffffffffffffffffffffffffffffff0000000000000000000000000000000016825290601001"
    "9060401c908160381c81600701538160301c81600601538160281c81600501538160201c81600401538160181c81600301538160"
    "101c81600201538160081c81600101535360010160e1565b910180921461019557906002556101a0565b90505f6002555f600355"
    "5b5f54807fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff14156101cd57505f5b600154600282"
    "8201116101e25750505f6101e8565b01600290035b5f555f600155604c025ff35b5f5ffd"
)
# EIP-7251: collects requests for consolidations
MERGERS = 0xBBDDC7CE488642FB579F8B00F3A590007251
MERGERS_CODE = bytes.fromhex(
    "3373fffffffffffffffffffffffffffffffffffffffe1460d35760115f54807fffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffffff1461019a57600182026001905f5b5f82111560685781019083028483029004916001019190604d56"
    "5b9093900492505050366060146088573661019a573461019a575f5260205ff35b341061019a5760015460010160015560035480"
    "6004026004013381556001015f358155600101602035815560010160403590553360601b5f5260605f60143760745fa060010160"
    "0355005b6003546002548082038060021160e7575060025b5f5b8181146101295782810160040260040181607402815460601b81"
    "5260140181600101548152602001816002015481526020019060030154905260010160e9565b910180921461013b579060025561"
    "0146565b90505f6002555f6003555b5f54807fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff14"
    "1561017357505f5b6001546001828201116101885750505f61018e565b01600190035b5f555f6001556074025ff35b5f5ffd"
)

# Who calls them
CALLER = 2**160 - 2
# The address, the code, how many requests it gives for a block, and how many slots one takes
SYSTEM = {
    ROOTS: ("beacon roots", ROOTS_CODE, 0, 0),
    HISTORY: ("block hashes", HISTORY_CODE, 0, 0),
    EXITS: ("withdrawal requests", EXITS_CODE, 16, 3),
    MERGERS: ("consolidation requests", MERGERS_CODE, 2, 4),
}


def invent_queue(most, width):
    """The storage of a contract that collects requests: its excess, how many came in this block, and the queue"""
    waiting = random.choice([0, 0, 1, most - 1, most, most + 1, most + 3])
    first = random.choice([0, 0, 1, 40]) if waiting else 0
    excess, came = random.choice([0, 0, 1, 17, 50, WORD - 1]), random.choice([0, 0, 1, 3])
    slots = {0: excess, 1: came, 2: first, 3: first + waiting}
    for i in range(waiting * width):
        slots[4 + first * width + i] = random.getrandbits(random.choice([1, 160, 256]))
    return {key: value for key, value in slots.items() if value}


def invent_system(places):
    """The system contracts, most of them as they should be, and what to count of them"""
    found, seen = {}, Counter()
    for place, (name, code, most, width) in SYSTEM.items():
        # Without one that collects requests, there is no valid block.
        kind = random.random() * (1 if most else 0.5)
        slots = invent_queue(most, width) if most else {}
        if kind < 0.02:
            seen[f"{name}: no contract"] += 1
            if often(0.5):
                found[place] = (0, 5, b"", {})
            continue
        if kind < 0.1:
            seen[f"{name}: another contract"] += 1
            code = contract(places)
        elif kind < 0.12:
            seen[f"{name}: a contract that fails"] += 1
            code = random.choice([b"\xfe", b"\x5f\x5f\xfd", b"\xef\x00", b"\x01"])
        elif kind < 0.15:
            seen[f"{name}: delegates"] += 1
            code = b"\xef\x01\x00" + lines.address(random.choice([*CONTRACTS, 2, ABSENT, place, *SYSTEM]))
        found[place] = (1, random.choice([0, 0, 1000]), code, slots)
    return found, seen


class Block(invent.Block):
    def aim(self, state):
        """Uses a system contract as it is meant, or nearly"""
        if not often(0.25):
            return None
        place = random.choice([ROOTS, HISTORY, EXITS, EXITS, EXITS, MERGERS, MERGERS, MERGERS])
        if place == ROOTS:
            # Only the root that this block stores is there.
            return place, 0, random.choice([TIME, TIME, TIME - 12, 0]).to_bytes(32, "big")
        if place == HISTORY:
            back = random.choice([0, 1, 1, 2, 8191, 8192])
            return place, 0, abs(NUMBER - back).to_bytes(32, "big")
        size = (56 if place == EXITS else 96) + random.choice([0, 0, 0, 0, 0, 0, 1, -1])
        if often(0.1):
            # Asks for the fee
            return place, 0, b""
        excess = state.get(place, (0, 0, b"", {}))[3].get(0, 0)
        fee = int(taylor_exponential(Uint(1), Uint(excess if excess < 1000 else 0), Uint(17)))
        return place, max(fee + random.choice([0, 0, 0, 0, 1, -1]), 0), random.randbytes(size)


def invent_withdrawals(places):
    found = []
    for _ in range(random.choice([0, 0, 0, 1, 2, 5, 16])):
        place = random.choice([*places, *SYSTEM, CALLER, random.getrandbits(160)])
        amount = random.choice([0, 0, 1, 32 * 10**9, random.getrandbits(64), TOP])
        found.append((place, amount))
    return found


# ---- What happens


CALLS = Counter()


def counting_call(block_env, target_address, data):
    output = call(block_env, target_address, data)
    how = "works" if output.error is None else "fails"
    CALLS[f"{SYSTEM[whole(target_address)][0]}: {how}"] += 1
    return output


call = fork.process_unchecked_system_transaction
fork.process_unchecked_system_transaction = counting_call


def outcomes(replay, transactions, withdrawals, result, before):
    receipts, _, requests = result
    if replay.error is not None:
        kind = type(replay.error).__name__
        text = f"{replay.error}"
        yield f"invalid: {text.split('(')[0].split('address')[0] if kind == 'InvalidBlock' else kind}"
        return
    yield "valid"
    yield f"valid: with {len(transactions)} transactions"
    for transaction, receipt in zip(transactions, lines.split(receipts, ";"), strict=True):
        head, data, *_ = transaction.split("/")
        place = lines.number(head.split(",")[3].replace("-", "0"))
        if place in SYSTEM and data != "-":
            yield f"a transaction to {SYSTEM[place][0]} {'works' if receipt.startswith('ok') else 'fails'}"
    for it, size, name in zip(requests.split(":"), (76, 116), ("withdrawals", "consolidations"), strict=True):
        if it != "-":
            n = len(it) / 2 / size
            yield f"valid: {'the most' if n == (16 if size == 76 else 2) else 'some'} requests for {name}"
    if withdrawals:
        yield "valid: with withdrawals"
    for place, amount in withdrawals:
        nonce, balance, code, _ = before.get(place, (0, 0, b"", {}))
        what = "a contract" if code else "an account" if nonce or balance else "nobody"
        yield f"withdrawals of {'0' if amount == 0 else 'more'} to {what}"


def invent_block(seed, index):
    """The line of one block, and what to count of it"""
    random.seed(f"whole/{seed}/{index}")
    places = [SENDER, *CONTRACTS, *CONTRACTS, *CONTRACTS, *DELEGATED, RICH, ABSENT, AUTHOR, *PRECOMPILED, *OTHERS]
    places += [*SYSTEM, *SYSTEM, CALLER]
    nonce = random.choice([0, 1, 5, 127, 128, 255, 2**32])
    places += [created(SENDER, nonce), created(SENDER, nonce + 1)]
    state = invent.invent_state(nonce, places, 2**120)
    contracts, seen = invent_system(places)
    state |= contracts
    if often(0.1):
        state[CALLER] = (random.choice([0, 3]), 7, b"", {})
    block = Block(places)
    shown, hashes, before = block.show(), lines.show_hashes(NUMBER), lines.show_accounts(state)
    roots = f"{hashes.split('=')[-1]},{random.getrandbits(256):x}"

    # First one transaction after the other, to keep most of those that are invalid out
    replay = lines.Replay(shown, hashes, before, block.excess, roots)
    replay.start()
    transactions = []
    wanted = random.choice([0, 1, 2, 2, 3, 4, 6])
    for _ in range(3 * wanted):
        gas_left = block.gas_limit - int(replay.output.block_gas_used)
        blobs_left = block.most_blobs - int(replay.output.blob_gas_used) // BLOB
        tx = invent.invent_transaction(replay.after(), block, gas_left, blobs_left, places).show()
        if replay.run(tx)[0] != "invalid" or often(0.05):
            transactions.append("/".join(tx))
        if len(transactions) == wanted:
            break
    invent.NOTED.clear()
    CALLS.clear()

    withdrawals = invent_withdrawals(places)
    given = ";".join(f"{place:x}:{amount:x}" for place, amount in withdrawals) or "-"
    last = lines.Replay(shown, hashes, before, block.excess, roots)
    result = last.run_whole("|".join(transactions) or "-", given)
    after = "-" if last.error is not None else lines.show_accounts(last.after())
    seen.update(["blocks", *outcomes(last, transactions, withdrawals, result, replay.after())])
    seen["transactions"] += len(transactions)
    seen += CALLS
    CALLS.clear()
    invent.NOTED.clear()
    line = ["=", shown, hashes if last.asks_for_hash else "-", roots, "|".join(transactions) or "-", given, *result]
    return " ".join([*line, before, after, f"whole/{seed}/{index}"]) + "\n", seen


def blocks(seed, first, end):
    return invent.blocks(seed, first, end, invent_block)
