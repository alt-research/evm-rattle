"""Invents whole blocks, with withdrawals and with the system contracts, which are sometimes missing or have other code.
Ethereum's own specification says what they do."""

import random
from collections import Counter

from ethereum.utils.numeric import taylor_exponential
from ethereum_types.numeric import Uint

import invent
import lines
from invent import ABSENT, AUTHOR, CONTRACTS, DELEGATED, NUMBER, OTHERS, PRECOMPILED, RICH, SENDER, TIME, TOP
from invent import WORD, contract, created, often
from lines import IS_AMSTERDAM, fork, whole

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

# EIP-8282, from Amsterdam on: collects deposits of builders
DEPOSITS = 0xBFF46984E3725691FA540A8C7589300D8282
DEPOSITS_CODE = bytes.fromhex(
    "3373fffffffffffffffffffffffffffffffffffffffe1461011c575f54807fffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffff146102705760015460088111605257506058565b60089003015b601190600182026001905f5b5f8211"
    "15607f57810190830284830290049160010191906064565b90939004925050503660b814609f57366102705734610270575f5260"
    "205ff35b8034106102705760383567ffffffffffffffff1680633b9aca001161027057633b9aca00029034031061027057600154"
    "600101600155600354806006026004015f3581556001016020358155600101604035815560010160603581556001016080358155"
    "60010160a035905560b85f5f3760b85fa0600101600355005b60035460025480820380604011610131575060405b5f5b81811461"
    "01d7578281016006026004018160b8028154815260200181600101548152602001816002015480825260401c67ffffffffffffff"
    "ff16816010018160381c81600701538160301c81600601538160281c81600501538160201c81600401538160181c816003015381"
    "60101c81600201538160081c81600101535360200181600301548152602001816004015481526020019060050154905260010161"
    "0133565b91018092146101e957906002556101f4565b90505f6002555f6003555b36610242575f54600154817fffffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffff1461023057600882820111610238575b50505f610264565b016008"
    "9003610264565b7fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff5b5f555f60015560b8025ff3"
    "5b5f5ffd"
)
# EIP-8282: collects requests of builders to leave
LEAVERS = 0x64D678505AD48F8CCB093BC65613800E8282
LEAVERS_CODE = bytes.fromhex(
    "3373fffffffffffffffffffffffffffffffffffffffe1460e1575f54807fffffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffff146101c65760015460028111605157506057565b60029003015b601190600182026001905f5b5f821115"
    "607e57810190830284830290049160010191906063565b909390049250505036603014609e57366101c657346101c6575f526020"
    "5ff35b34106101c657600154600101600155600354806003026004013381556001015f35815560010160203590553360601b5f52"
    "60305f60143760445fa0600101600355005b6003546002548082038060101160f5575060105b5f5b81811461012d578281016003"
    "0260040181604402815460601b8152601401816001015481526020019060020154905260010160f7565b910180921461013f5790"
    "60025561014a565b90505f6002555f6003555b36610198575f54600154817fffffffffffffffffffffffffffffffffffffffffff"
    "ffffffffffffffffffffff146101865760028282011161018e575b50505f6101ba565b01600290036101ba565b7fffffffffffff"
    "ffffffffffffffffffffffffffffffffffffffffffffffffffff5b5f555f6001556044025ff35b5f5ffd"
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
if IS_AMSTERDAM:
    SYSTEM |= {
        DEPOSITS: ("builder deposits", DEPOSITS_CODE, 64, 6),
        LEAVERS: ("builder exits", LEAVERS_CODE, 16, 3),
    }
# How many bytes a request of each kind takes in the block's
SIZES = {EXITS: 76, MERGERS: 116, DEPOSITS: 184, LEAVERS: 68}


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
        place = random.choice([ROOTS, HISTORY, *[place for place in SYSTEM if place in SIZES] * 3])
        if place == ROOTS:
            # Only the root that this block stores is there.
            return place, 0, random.choice([TIME, TIME, TIME - 12, 0]).to_bytes(32, "big")
        if place == HISTORY:
            back = random.choice([0, 1, 1, 2, 8191, 8192])
            return place, 0, abs(NUMBER - back).to_bytes(32, "big")
        size = {EXITS: 56, MERGERS: 96, DEPOSITS: 184, LEAVERS: 48}[place] + random.choice([0, 0, 0, 0, 0, 0, 1, -1])
        if often(0.1):
            # Asks for the fee
            return place, 0, b""
        slots = state.get(place, (0, 0, b"", {}))[3]
        excess = slots.get(0, 0)
        if place in (DEPOSITS, LEAVERS):
            excess += max(slots.get(1, 0) - (8 if place == DEPOSITS else 2), 0)
        fee = int(taylor_exponential(Uint(1), Uint(excess if excess < 1000 else 0), Uint(17)))
        data = random.randbytes(size)
        if place == DEPOSITS:
            # At least 10^9 times 10^9 wei, which the value has to cover too
            amount = 10**9 + random.choice([0, 0, 0, 0, 1, -1])
            data = data[:80] + amount.to_bytes(8, "big") + data[88:]
            fee += amount * 10**9
        return place, max(fee + random.choice([0, 0, 0, 0, 1, -1]), 0), data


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
    receipts, _, _, requests, _ = result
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
    askers = [(name, most, SIZES[place]) for place, (name, _, most, _) in SYSTEM.items() if place in SIZES]
    for it, (name, most, size) in zip(requests.split(":"), askers, strict=True):
        if it != "-":
            yield f"valid: {'the most' if len(it) / 2 / size == most else 'some'} {name}"
    if withdrawals:
        yield "valid: with withdrawals"
    for place, amount in withdrawals:
        nonce, balance, code, _ = before.get(place, (0, 0, b"", {}))
        what = "a contract" if code else "an account" if nonce or balance else "nobody"
        yield f"withdrawals of {'0' if amount == 0 else 'more'} to {what}"


def count_items(replay):
    """How many accounts and storage slots a block's access list has"""
    return sum(1 + len(it.storage_changes) + len(it.storage_reads) for it in replay.output.block_access_list)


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
        tx = invent.invent_transaction(replay.after(), block, block.left(replay.output), places).show()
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
    if IS_AMSTERDAM and last.error is None and often(0.5 if len(transactions) < 2 else 0.05):
        # Again, with about as little gas as there can be for so long an access list
        block.gas_limit = 2000 * count_items(last) + random.choice([0, -1, -1, 1999])
        parts = shown.split(",")
        shown = ",".join([*parts[:3], f"{block.gas_limit:x}", *parts[4:]])
        CALLS.clear()
        last = lines.Replay(shown, hashes, before, block.excess, roots)
        result = last.run_whole("|".join(transactions) or "-", given)
        seen[f"as little gas as the access list allows: {'valid' if last.error is None else 'invalid'}"] += 1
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
