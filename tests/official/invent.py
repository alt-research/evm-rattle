"""Invents blocks with a few transactions each, most of them at some limit. Ethereum's own specification says what
they do."""

import random
from collections import Counter

from ethereum_types.numeric import Uint

import lines
from lines import IS_AMSTERDAM, Ops, Transaction, address, eoa_delegation, fork, part, whole

WORD, TOP, BLOB = 2**256, 2**64 - 1, 2**17
NUMBER, TIME = 1000, 1_800_000_000
# How much gas a transaction can have for work, and in all. They differ in Amsterdam, where the rest is for new state.
MOST_WORK, MOST_GAS = 2**24, 2**32 - 1 if IS_AMSTERDAM else 2**24
# How long code can be, and the code that gives it
MOST_CODE, LARGEST = (int(getattr(part("vm.interpreter"), f"MAX_{name}_SIZE")) for name in ("CODE", "INIT_CODE"))

# Who sends, three contracts, accounts that delegate to a contract, to a precompiled contract, to an account that
# delegates itself, and to themselves, one with only a balance, one that isn't there, and the usual author of blocks
SENDER, A, B, C = 0x5E << 152, 0xAA << 152, 0xBB, 0xCC << 40
TO_A, TO_COPY, TO_TO_A, TO_SELF = 0xD1, 0xD2 << 100, 0xD3, 0xD4 << 64
RICH, ABSENT, AUTHOR = 2**160 - 1, 0xDD << 80, 0xC0FFEE
CONTRACTS, DELEGATED = [A, B, C], [TO_A, TO_COPY, TO_TO_A, TO_SELF]
PRECOMPILED = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 0x100]
OTHERS = [0, 18, 0xFF, 0x101]


def created(sender, nonce):
    return whole(part("utils.address").compute_contract_address(address(sender), Uint(nonce)))


def often(chance):
    return random.random() < chance


def number():
    kind = random.randrange(4)
    if kind == 0:
        return random.choice([0, 1, 2, 31, 32, 255, 256, TOP, TOP + 1, 2**255, WORD - 1])
    return random.randrange(300) if kind == 1 else random.getrandbits(random.randrange(1, 257))


# ---- Contracts


class Program:
    """A contract. Each step leaves the stack as it was. What the steps find out goes into storage or into memory, from
    which the end makes a log or the output."""

    def __init__(self, places, nested=0):
        self.places, self.nested = places, nested
        self.bytes = bytearray()
        self.kept = 0

    def op(self, *names):
        for name in names:
            self.bytes.append(Ops[name].value)

    def push(self, n, width=None):
        length = (n.bit_length() + 7) // 8 if width is None else width
        self.bytes.append(0x5F + length)
        self.bytes += n.to_bytes(length, "big")

    def run(self, name, *operands):
        for n in reversed(operands):
            self.push(n)
        self.op(name)

    def place(self):
        """An address, sometimes with higher bytes that don't count"""
        return random.choice(self.places) + (random.getrandbits(96) << 160 if often(0.1) else 0)

    def keep(self):
        """Keeps the word on top of the stack."""
        if often(0.3):
            self.push(16 + self.kept % 4)
            self.op("SSTORE")
        else:
            self.push(32 * (self.kept % 10))
            self.op("MSTORE")
        self.kept += 1

    def write(self, code):
        """Puts some bytes into memory, from 0x200 on."""
        for at in range(0, len(code), 32):
            self.push(whole(code[at : at + 32].ljust(32, b"\0")))
            self.run("MSTORE", 0x200 + at)

    def step(self):
        kind = random.randrange(100)
        if kind < 8:
            self.run("SSTORE", random.randrange(8), random.choice([0, 0, 1, 2, number()]))
        elif kind < 14:
            # Something else each time
            key = random.randrange(8)
            self.run("SLOAD", key)
            self.op("ISZERO")
            self.run("SSTORE", key)
        elif kind < 18:
            for key in range(random.randrange(1, 9)):
                self.run("SSTORE", key, 0)
        elif kind < 28:
            self.run("SLOAD", random.randrange(8))
            self.keep()
        elif kind < 36:
            self.run("TLOAD", random.randrange(2))
            self.keep()
            self.run("TSTORE", random.randrange(2), number())
        elif kind < 46:
            self.run(random.choice(["BALANCE", "EXTCODESIZE", "EXTCODEHASH"]), self.place())
            self.keep()
        elif kind < 55:
            names = "ORIGIN GASPRICE CALLER CALLVALUE COINBASE SELFBALANCE BASEFEE BLOBBASEFEE GAS GASLIMIT ADDRESS"
            names += " CHAINID NUMBER TIMESTAMP PREVRANDAO CALLDATASIZE" + " SLOTNUM" * IS_AMSTERDAM
            self.op(random.choice(names.split()))
            self.keep()
        elif kind < 58:
            self.run("BLOBHASH", random.choice([0, 1, 5, 6, number()]))
            self.keep()
        elif kind < 60:
            self.run("CALLDATALOAD", random.choice([0, 1, 32, number()]))
            self.keep()
        elif kind < 61:
            self.run("BLOCKHASH", random.choice([NUMBER, NUMBER - 1, NUMBER - 256, NUMBER - 257]))
            self.keep()
        elif kind < 66:
            topics = [number() for _ in range(random.randrange(5))]
            self.run(f"LOG{len(topics)}", random.randrange(64), random.randrange(64), *topics)
        elif kind < 82:
            self.call()
        elif kind < 94:
            self.create()
        else:
            self.run("KECCAK", 0, random.choice([100, 5000, 100_000, 400_000]))
            self.keep()

    def call(self, place=None):
        """Calls an account, or the one whose address is in memory at `place`."""
        name = random.choice(["CALL", "CALL", "CALL", "CALLCODE", "DELEGATECALL", "STATICCALL"])
        for n in (random.choice([0, 32]), 0, random.choice([0, 0, 4, 36]), 0x200):
            self.push(n)
        if name in ("CALL", "CALLCODE"):
            self.push(random.choice([0, 1, 7] if place else [0, 0, 1, 7, 10**6]))
        if place is None:
            self.push(self.place())
        else:
            self.run("MLOAD", place)
        if often(0.3):
            self.op("GAS")
        else:
            self.push(random.choice([0, 2300, 30_000, 100_000, 1_000_000]))
        self.op(name)
        self.keep()

    def create(self):
        """Creates a contract and then uses it. Often it destroys itself, sometimes before it gets more ether."""
        code = first_code(self.places, self.nested + 1)
        self.write(code)
        is_salted = often(0.6)
        if is_salted:
            self.push(random.choice([0, 1]))
        for n in (len(code), 0x200, random.choice([0, 0, 1, 7])):
            self.push(n)
        self.op("CREATE2" if is_salted else "CREATE")
        self.run("MSTORE", 0x180)
        for _ in range(random.randrange(5)):
            if often(0.7):
                self.call(0x180)
            else:
                self.run("MLOAD", 0x180)
                self.op(random.choice(["BALANCE", "EXTCODESIZE", "EXTCODEHASH"]))
                self.keep()

    def end(self):
        kind = random.randrange(100)
        if kind < 25:
            self.run("RETURN", 0, random.choice([0, 1, 320]))
        elif kind < 50:
            self.run("LOG0", 0, 320)
        elif kind < 68:
            self.run("REVERT", 0, random.choice([0, 32, 320]))
        elif kind < 73:
            self.bytes.append(0xFE)
        elif kind < 84:
            self.destroy()

    def destroy(self):
        if often(0.3):
            self.op("ADDRESS", "SELFDESTRUCT")
        else:
            self.run("SELFDESTRUCT", self.place())


def contract(places, nested=0):
    if often(0.02):
        return random.randbytes(random.randrange(1, 40))
    program = Program(places, nested)
    for _ in range(random.randrange(4 if nested else 14)):
        program.step()
    program.end()
    return bytes(program.bytes)


def gives(code):
    """First code that gives this code"""
    program = Program([])
    program.push(len(code), 2)
    program.op("DUP1")
    program.push(11, 1)
    program.op("PUSH0", "CODECOPY", "PUSH0", "RETURN", "STOP")
    return bytes(program.bytes) + code


def first_code(places, nested=0):
    """The code that runs when a contract is created"""
    program = Program(places, nested)
    kind = random.randrange(100)
    if kind < 6:
        program.run("REVERT", 0, random.choice([0, 32]))
    elif kind < 22:
        program.destroy()
    elif kind < 45:
        program.destroy()
        return gives(bytes(program.bytes))
    elif kind < 60:
        return gives(contract(places, nested) if nested < 2 else b"")
    elif kind < 66:
        return gives(b"\xef" + random.randbytes(random.randrange(3)))
    elif kind < 72:
        program.run("RETURN", 0, random.choice([0, 1, MOST_CODE, MOST_CODE + 1]))
    elif kind < 75:
        return b""
    elif nested < 2:
        return contract(places, nested)
    return bytes(program.bytes)


# ---- The state and the block


def slots(chance):
    return {key: random.choice([1, 2, number() or 1]) for key in range(8) if often(chance)}


def invent_state(nonce, places, spare=0):
    """`nonce` is the usual sender's. There is room for at least `spare` more ether."""
    delegates = lambda to: b"\xef\x01\x00" + address(to)  # noqa: E731
    # An account that delegates has a nonce of at least 1, since the authorization raises it. With 0, the specification
    # would delete the account with its storage when it loses its ether and its delegation.
    found = {
        SENDER: (nonce, 10**18, b"", {}),
        A: (1, 1000, contract(places), slots(0.8)),
        B: (random.choice([1, TOP - 1, TOP]), random.choice([0, 5, 10**18]), contract(places), slots(0.4)),
        C: (1, 10**18, contract(places), slots(0.1)),
        TO_A: (random.choice([1, 7]), 10**18, delegates(A), slots(0.4)),
        TO_COPY: (1, 0, delegates(4), {}),
        TO_TO_A: (1, 3, delegates(TO_A), {}),
        TO_SELF: (TOP - 1, 10**18, delegates(TO_SELF), {}),
        RICH: (random.choice([0, 3]), 10**18, b"", {}),
    }
    # What is already where the sender creates contracts
    for more in range(2):
        if nonce + more < TOP and often(0.25):
            found[created(SENDER, nonce + more)] = random.choice(
                [(0, 3, b"", {}), (1, 0, b"", {}), (0, 0, b"\x00", {}), (0, 3, b"", slots(0.5))]
            )
    if often(0.1):
        # Code where a precompiled contract is. Nobody can put it there, but the specification says what happens.
        code = random.choice([b"\xfe", contract(places), delegates(A), delegates(2)])
        found[random.choice([2, 4, 4])] = (1, random.choice([0, 1]), code, slots(0.3))
    if often(0.08):
        # As much as there can be without more than a word in all
        rest = sum(balance for _, balance, _, _ in found.values()) - found[SENDER][1] + spare
        found[SENDER] = (nonce, WORD - 1 - rest, b"", {})
    return found


class Block:
    def __init__(self, places):
        self.base_fee = random.choice([0, 1, 7, 7, 1000, 10**9])
        self.excess = random.choice([0, 0, 10_000_000, 90_000_000])
        # Osaka, BPO1 and BPO2
        self.most_blobs = 21 if IS_AMSTERDAM else random.choice([9, 9, 15, 21])
        self.blob_fee = lines.blob_base_fee(self.excess, self.most_blobs)
        limits = [100_000, 2_000_000, 4_000_000, MOST_WORK - 1, MOST_WORK, MOST_WORK + 1]
        if IS_AMSTERDAM:
            limits += [MOST_GAS - 1, 2 * MOST_GAS]
        self.gas_limit = random.choice(limits) if often(0.4) else 60_000_000
        # Whether it has mostly transactions with blobs, so that there are too many
        self.is_for_blobs = often(0.12)
        # Its transactions often call this one, so that they meet what the ones before them did.
        self.favourite = random.choice(CONTRACTS)
        self.author = random.choice([*[AUTHOR] * 4, SENDER, A, RICH, ABSENT, TO_A, 2, places[-1], places[-2]])
        self.chain = random.choice([1, 1, 1, 5, TOP])
        self.slot = random.choice([0, 1, TOP, random.getrandbits(64)])

    def aim(self, state):
        """The target, the value and the input of the next transaction, if they aren't to be just any"""
        return None

    def show(self):
        randao = random.getrandbits(256)
        fees = [self.base_fee, randao, self.excess]
        return lines.show_block(
            NUMBER, TIME, self.author, self.gas_limit, *fees, self.chain, self.most_blobs, self.slot
        )

    def left(self, output):
        """The most gas and blobs that the next transaction can have. `output` is what the block has so far."""
        work = self.gas_limit - int(output.block_gas_used)
        gas = min(MOST_GAS, work)
        if IS_AMSTERDAM:
            gas = min(MOST_GAS, self.gas_limit - int(output.block_state_gas_used))
            gas = min(gas, work) if work < MOST_WORK else gas
        return gas, self.most_blobs - int(output.blob_gas_used) // BLOB


# ---- Transactions

# What can be wrong with one. Each name is a reason to refuse it, and the last ones need a certain kind of transaction.
FLAWS = [
    "gas under its cost", "gas over the most", "gas over the block's", "nonce", "nonce", "fee under the base fee",
    "tip over the fee", "one wei short", "product over a word", "chain", "sender is a contract",
    "first code too long", "no blobs", "too many blobs", "blob version", "blob fee", "no authorizations",
    "kind can't create",
]
KINDS = ["old", "listed", "fees", "fees", "blobs", "signed", "signed", "signed"]


def invent_input(creates, places, flaws):
    if creates:
        code = first_code(places)
        if "first code too long" in flaws:
            return code + bytes(LARGEST + 1 - len(code))
        return code + bytes(LARGEST - len(code)) if often(0.015) else code
    size = random.choice([0, 0, 0, 4, 36, random.randrange(300), random.choice([1000, 3000])])
    kind = random.randrange(3)
    if kind == 0:
        return bytes(size)
    return random.randbytes(size) if kind == 1 else random.randbytes(size // 2) + bytes(size // 2)


def invent_target(state, block, sender):
    # Contracts that earlier transactions created, and what else they left or only touched
    known = {SENDER, *CONTRACTS, *DELEGATED, RICH, ABSENT, AUTHOR, *PRECOMPILED, *OTHERS}
    made = [place for place, (_, _, code, _) in state.items() if code and place not in known]
    gone = [place for place, (_, _, code, _) in state.items() if not code and place not in known]
    if made and often(0.3):
        return random.choice(made)
    if gone and often(0.15):
        return random.choice(gone)
    if often(0.5):
        return block.favourite
    return random.choice([*CONTRACTS, *CONTRACTS, *DELEGATED, RICH, ABSENT, sender, block.author, *PRECOMPILED[:5]])


def invent_authorization(state, block, sender, to, signed):
    """`signed` counts how often each account has signed before."""
    places = [SENDER, sender, *DELEGATED, *DELEGATED, A, RICH, RICH, ABSENT, ABSENT, block.author, to or SENDER]
    who = random.choice(places)
    nonce = state.get(who, (0,))[0] + signed[who] + (who == sender)
    chain = random.choice([0, 0, block.chain, block.chain])
    flaw = random.randrange(12)
    if flaw == 0:
        chain = random.choice([block.chain + 1, 2**64 + block.chain, WORD - 1])
    elif flaw == 1:
        nonce += random.choice([-1, 1])
    elif flaw == 2:
        nonce = TOP
    if flaw > 3:
        signed[who] += 1
    place = random.choice([0, A, B, C, TO_A, TO_SELF, who, RICH, ABSENT, 2, 4])
    return (chain, place, min(max(nonce, 0), TOP), None if flaw == 3 else who)


def costs(tx, chain):
    """What a transaction costs before it runs, and the least that it costs for its input"""
    read = lines.read_transaction(tx.show(), chain)
    if IS_AMSTERDAM:
        cost = part("transactions").calculate_intrinsic_cost(read, address(tx.sender))
        return int(cost.execution), int(cost.calldata_floor)
    cost = part("transactions").calculate_intrinsic_cost(read)
    return int(cost.regular), int(cost.calldata_floor)


def invent_gas(need, top):
    """How much gas a transaction has that needs so much to start, and that can have at most `top`"""
    more = [0, 1, 100, random.randrange(5000), random.randrange(100_000)]
    if IS_AMSTERDAM:
        # New state costs much more, and what is over 2^24 is only for that.
        over = MOST_WORK - need + random.choice([0, 1, random.randrange(200_000), random.randrange(5_000_000)])
        account = int(part("vm.gas").StateGasCosts.NEW_ACCOUNT) + random.choice([-1, 0, 1, random.randrange(5000)])
        more += [random.randrange(600_000), account, *[4_000_000] * 5, over, over, over, MOST_GAS]
    else:
        more += [*[2_000_000] * 5, MOST_GAS]
    return min(need + random.choice(more), top)


def invent_transaction(state, block, left, places):
    """`left` is how much gas and how many blobs there is room for."""
    top, blobs_left = left
    flaws = set(random.sample(FLAWS, random.choice([1, 1, 1, 2]))) if often(0.25) else set()
    kind = "blobs" if block.is_for_blobs and often(0.8) else random.choice(KINDS)
    if flaws & {"no blobs", "too many blobs", "blob version", "blob fee"}:
        kind = "blobs"
    elif "no authorizations" in flaws:
        kind = "signed"
    elif "kind can't create" in flaws:
        kind = random.choice(["blobs", "signed"])

    sender = random.choice([*[SENDER] * 16, RICH, RICH, TO_A, TO_SELF, ABSENT])
    if "sender is a contract" in flaws:
        sender = random.choice([B, C])
    nonce, balance = state.get(sender, (0, 0))[:2]
    if "nonce" in flaws:
        nonce = random.choice([nonce - 1, nonce + 1, TOP]) % 2**64

    may_create = kind not in ("blobs", "signed")
    aim = block.aim(state)
    if aim:
        creates, (to, value, data) = False, aim
    else:
        creates = "kind can't create" in flaws or "first code too long" in flaws or may_create and often(0.45)
        to = None if creates else invent_target(state, block, sender)
        data = invent_input(creates, places, flaws)
    tx = Transaction(sender, nonce, 0, to, 0, 0, 0, block.chain, data)
    if kind == "old" and often(0.5):
        tx.chain = None
    elif "chain" in flaws:
        tx.chain = random.choice([0, block.chain - 1, (block.chain + 1) % 2**64])
    if kind != "old":
        pool = [sender, block.author, *CONTRACTS, *CONTRACTS, RICH, ABSENT, *PRECOMPILED, *places, to or 0]
        for _ in range(random.choice([0, 0, 1, 2, 5])):
            tx.access.append((random.choice(pool), [random.randrange(8) for _ in range(random.choice([0, 1, 3, 9]))]))
    if kind == "signed":
        signed = Counter()
        count = 0 if "no authorizations" in flaws else random.choice([1, 1, 2, 3, 6])
        tx.authorizations = [invent_authorization(state, block, sender, to, signed) for _ in range(count)]

    blob_cost = 0
    if kind == "blobs":
        most = max(min(6, blobs_left), 1)
        count = most if often(0.4) else random.randrange(1, most + 1)
        if "no blobs" in flaws:
            count = 0
        elif "too many blobs" in flaws:
            count = min(blobs_left, 6) + 1
        hashes = [1 << 248 | random.getrandbits(248) for _ in range(count)]
        if "blob version" in flaws and hashes:
            hashes[random.randrange(count)] = random.choice([0, 2, 255]) << 248 | random.getrandbits(248)
        fee = block.blob_fee + random.choice([0, 0, 1, 10**6])
        if "blob fee" in flaws:
            fee = block.blob_fee - 1
        if "product over a word" in flaws and count and often(0.4):
            fee = random.choice([WORD // (BLOB * count) + 1, WORD // (BLOB * count), WORD - 1])
        tx.blobs, blob_cost = (fee, hashes), fee * BLOB * count

    if not aim:
        value = random.choice([0, 0, 0, 1, 1000, None])
    # In Amsterdam, the cost depends on whether there is a value.
    tx.value = int(value != 0 or bool(flaws & {"one wei short", "product over a word"}))
    cost = costs(tx, block.chain)
    need = max(cost)
    tx.gas = invent_gas(need, top)
    if "gas under its cost" in flaws:
        tx.gas = random.choice([need - 1, need - 1, min(cost), 0])
    elif "gas over the most" in flaws:
        tx.gas = random.choice([MOST_GAS + 1, MOST_GAS + 1, TOP])
    elif "gas over the block's" in flaws:
        tx.gas = top + 1

    base = block.base_fee
    tx.max_fee = random.choice([base, base + 1, 2 * base + 7, base + random.randrange(10**10)])
    if balance > 2**200 and tx.gas and often(0.5):
        tx.max_fee = max((balance - blob_cost) // tx.gas, 0)
    if sender == ABSENT:
        tx.max_fee = base
    if "fee under the base fee" in flaws and base:
        tx.max_fee = base - 1
    if "product over a word" in flaws and tx.gas > 1:
        tx.max_fee = random.choice([WORD // tx.gas + 1, WORD // tx.gas, WORD - 1])
    room = max(tx.max_fee - base, 0)
    tip = random.choice([0, 1, room, room, room + 1, tx.max_fee, random.randrange(tx.max_fee + 1)])
    tx.max_tip = min(tip, tx.max_fee)
    if "tip over the fee" in flaws:
        tx.max_tip = min(tx.max_fee + 1, WORD - 1)
    if kind in ("old", "listed"):
        tx.max_tip = tx.max_fee

    rest = balance - tx.gas * tx.max_fee - blob_cost
    tx.value = max(rest if value is None else min(value, rest), 0)
    if "one wei short" in flaws:
        tx.value = max(rest + 1, 0)
    if "product over a word" in flaws and often(0.5):
        # So that the sum is a small number modulo 2^256
        tx.value = -(tx.gas * tx.max_fee + blob_cost) % WORD
    tx.value = min(tx.value, WORD - 1)
    return tx


# ---- What happens


NOTED = Counter()


def counting_authorization(*what):
    who = check(*what)
    NOTED["authorization works" if who is not None else "authorization is skipped"] += 1
    return who


def counting_deletion(state, place):
    has_ether = int(part("state_tracker").get_account(state, place).balance) > 0
    NOTED["deletes a contract" + (" that got ether after it destroyed itself" if has_ether else "")] += 1
    delete(state, place)


DELETION = "clear_account_preserving_balance" if IS_AMSTERDAM else "destroy_account"
check, delete = eoa_delegation.validate_authorization, getattr(fork, DELETION)
eoa_delegation.validate_authorization = counting_authorization
setattr(fork, DELETION, counting_deletion)


def outcomes(tx, block, replay, before, top, cost):
    """What to count of a transaction that has just run. `before` is what the sender had, `top` the most gas that it
    could have, and `cost` what it costs before it runs."""
    if replay.error is not None:
        yield "invalid"
        yield f"invalid: {type(replay.error).__name__}"
        return
    end = lines.Run.output
    yield "valid"
    what = "creation" if tx.to is None else "call"
    error = type(end.error).__name__ if end.error is not None else "works"
    yield f"valid: {what}, {error}"
    if tx.blobs:
        yield "valid: with blobs"
    if tx.authorizations:
        yield f"valid: with authorizations, message {'works' if end.error is None else 'fails'}"
    if tx.access:
        yield "valid: with an access list"
    if tx.gas == max(cost):
        yield "valid: no gas to spare"
    if tx.gas >= MOST_WORK:
        yield f"valid: {'more than ' if tx.gas > MOST_WORK else ''}2^24 gas"
    if tx.gas == top:
        yield "valid: all gas of the block"
    if tx.to is None and len(tx.input) == LARGEST:
        yield "valid: the longest first code"
    if tx.sender in DELEGATED:
        yield "valid: the sender delegates"
    spent = tx.gas - int(end.gas_left)
    if IS_AMSTERDAM:
        left, new = int(end.state_gas_left), int(end.state_gas_used)
        spent -= left
        if new:
            yield f"valid: new state {'is less than before' if new < 0 else 'costs gas'}"
        if tx.gas > MOST_WORK and left == 0 and end.error is None:
            yield "valid: uses up the gas for new state"
    refund = int(end.refund_counter)
    if refund:
        yield f"valid: refund {'over' if refund > spent // 5 else 'up to'} a fifth"
    if spent - min(refund, spent // 5) < cost[1]:
        yield "valid: pays the floor cost"
    if block.author == tx.sender:
        yield "valid: the sender is the block's author"
    if block.author == tx.to:
        yield "valid: the target is the block's author"
    blob_cost = tx.blobs[0] * BLOB * len(tx.blobs[1]) if tx.blobs else 0
    if tx.value == before - tx.gas * tx.max_fee - blob_cost:
        yield "valid: with the last wei"
    if tx.gas * tx.max_fee > WORD // 2:
        yield "valid: costs up to almost 2^256"


def invent_block(seed, index):
    """The lines of one block, and what to count of it"""
    random.seed(f"{seed}/{index}")
    places = [SENDER, *CONTRACTS, *CONTRACTS, *CONTRACTS, *DELEGATED, RICH, ABSENT, AUTHOR, *PRECOMPILED, *OTHERS]
    nonce = random.choice([0, 1, 5, 127, 128, 255, 2**32]) if often(0.9) else random.choice([TOP - 2, TOP - 1, TOP])
    places += [created(SENDER, nonce), created(SENDER, min(nonce + 1, TOP))]
    state = invent_state(nonce, places)
    block = Block(places)
    shown, hashes, before = block.show(), lines.show_hashes(NUMBER), lines.show_accounts(state)
    replay = lines.Replay(shown, hashes, before, block.excess)
    seen, found = Counter(), []
    for i in range(random.choice([1, 2, 3, 4, 5])):
        left = block.left(replay.output)
        tx = invent_transaction(state, block, left, places)
        fields, cost = tx.show(), costs(tx, block.chain)
        result, logs = replay.run(fields)
        seen["transactions"] += 1
        seen.update(outcomes(tx, block, replay, state.get(tx.sender, (0, 0))[1], left[0], cost))
        state = replay.after()
        found.append([fields, result, lines.show_logs(logs), lines.show_accounts(state)])
    seen += NOTED
    NOTED.clear()
    text = ""
    for i, (fields, result, logs, after) in enumerate(found):
        start = [shown, hashes if replay.asks_for_hash else "-"] if i == 0 else ["+", "-"]
        line = [*start, *fields, result, logs, before if i == 0 else "-", after, f"random/{seed}/{index}#{i}"]
        text += " ".join(line) + "\n"
    return text, seen


def blocks(seed, first, end, invent_block=invent_block):
    """The lines of some of the blocks of a seed, and what to count of them"""
    texts, seen = [], Counter()
    for index in range(first, end):
        text, counts = invent_block(seed, index)
        texts.append(text)
        seen += counts
    return texts, seen
