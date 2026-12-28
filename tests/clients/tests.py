"""Tests in JSON: state tests, blocks, payloads for the Engine API, inputs for `evm t8n`, traced transactions and the
old tests of the EVM alone.

What a test is follows from its keys, whatever its file is called. A test for the fork here is taken as it is, with
what the client expects. Of a test for an older fork only the input counts: the same world, block and transactions, with
the rules of today, and the answer is that of Ethereum's own specification.
"""

import json
from collections import Counter
from typing import NamedTuple

import assembler
import common
import transitions
from common import BLOCK, FORK, MOST_GAS, address_of, clean, lines, part, run
from fixtures import NETWORKS, authority, bytes_chain, convert_chain, decode
from lines import Transaction, whole

from ethereum.crypto.hash import keccak256
from ethereum.exceptions import InvalidSignatureError
from ethereum.state_mpt import state_root
from ethereum_rlp import rlp
from ethereum_types.numeric import U8, U64, U256, Uint

HERE = FORK.capitalize()
# Bigger files are lists of accounts or witnesses
MOST_BYTES = 60_000_000
# What only looks like a test: tests of a parser, settings, and lists of accounts
NOT_TESTS = ("customgenesis", "/genesis/", "/dumps/", "CMakePresets", "difficulty", "keystore", "trusted_setup")


class Case(NamedTuple):
    """Transactions that follow each other in a block"""

    name: str
    before: dict
    block: dict
    transactions: list
    chain: int = 1
    # The hashes of earlier blocks, or None for those that state tests have
    hashes: dict | None = None
    # The root of the state and the hash of the logs that the client expects under the rules of this fork, or a function
    # that says from the result, the state and the logs what isn't as the client expects
    wanted: object = None


class Left(Exception):
    """A test that can't be run here, and why"""


def number(it):
    """A number as a test writes it: with 0x, in decimal, or as it is"""
    if it is None or it in ("", "0x"):
        return 0
    if isinstance(it, int):
        return it
    it = it.strip().replace("0x0x", "0x")
    return int(it, 16 if it[:2] in ("0x", "0X") else 10)


def place(it):
    """An address or a hash, which are hexadecimal with or without 0x"""
    return int(it.removeprefix("0x") or "0", 16)


def data(it):
    return bytes.fromhex((it or "").removeprefix("0x"))


def accounts(state):
    """The nonce, balance, code and storage of each account"""
    found = {}
    for name, account in state.items():
        slots = {place(key): place(value) for key, value in (account.get("storage") or {}).items()}
        found[place(name)] = (
            number(account.get("nonce")), number(account.get("balance")), data(account.get("code")), slots
        )
    return found


def block_of(env, prefix="current"):
    """A block from an environment, with what it doesn't say as in the block of the other tests"""
    def get(*names):
        return next((env[name] for name in names if env.get(name) is not None), None)

    base_fee = get(prefix + "BaseFee", "baseFeePerGas", "baseFee", "parentBaseFee")
    randao = get(prefix + "Random", "mixHash", "prevRandao", prefix + "Difficulty", "difficulty")
    excess = number(get(prefix + "ExcessBlobGas", "excessBlobGas"))
    found = {
        "number": number(get(prefix + "Number", "number")),
        "timestamp": number(get(prefix + "Timestamp", "timestamp")),
        "coinbase": place(get(prefix + "Coinbase", "coinbase", "miner") or "0"),
        "gas_limit": number(get(prefix + "GasLimit", "gasLimit")) or BLOCK["gas_limit"],
        "base_fee": number(base_fee),
        "randao": number(randao),
        "excess_blob_gas": excess,
        "slot": number(get("slotNumber", prefix + "SlotNumber")),
    }
    if max(found["number"], found["timestamp"], found["gas_limit"]) >= 2**64:
        raise Left("a number that no header has room for")
    return found


def signed(it, chain):
    """An authorization of a list"""
    if "authority" in it and "r" not in it:
        return number(it["chainId"]), place(it["address"]), number(it["nonce"]), place(it["authority"])
    parity = number(it.get("yParity", it.get("v")))
    try:
        its = common.part("fork_types").Authorization(
            chain_id=U256(number(it.get("chainId", chain))), address=lines.address(place(it["address"])),
            nonce=U64(number(it["nonce"])), y_parity=U8(parity - 27 if parity in (27, 28) else parity),
            r=U256(number(it["r"])), s=U256(number(it["s"])),
        )
    except (OverflowError, ValueError) as error:
        raise Left("an authorization that has no encoding") from error
    return int(its.chain_id), whole(its.address), int(its.nonce), authority(its)


def sender_of(it, tx):
    """Who sent a transaction: as it says, by its secret key, or by its signature"""
    if it.get("sender") or it.get("from"):
        return place(it.get("sender") or it["from"])
    if number(it.get("secretKey")):
        return address_of(number(it["secretKey"]))
    if "r" not in it:
        raise Left("a transaction without a sender")
    v = number(it.get("v", it.get("yParity")))
    its, kinds = part("transactions"), {}
    common_part = dict(
        nonce=U256(tx.nonce), gas=Uint(tx.gas), to=lines.Bytes0(b"") if tx.to is None else lines.address(tx.to),
        value=U256(tx.value), data=lines.Bytes(tx.input), r=U256(number(it["r"])), s=U256(number(it["s"])),
    )
    kind = number(it.get("type"))
    if kind == 0:
        kinds = its.LegacyTransaction(**common_part, gas_price=Uint(tx.max_fee), v=U256(v))
    else:
        access = tuple(
            its.Access(account=lines.address(a), slots=tuple(lines.word(key) for key in keys)) for a, keys in tx.access
        )
        typed = common_part | dict(
            chain_id=U64(tx.chain), access_list=access, y_parity=U256(v - 27 if v in (27, 28) else v)
        )
        if kind == 1:
            kinds = its.AccessListTransaction(**typed, gas_price=Uint(tx.max_fee))
        elif kind == 2:
            fees = dict(max_priority_fee_per_gas=Uint(tx.max_tip), max_fee_per_gas=Uint(tx.max_fee))
            kinds = its.FeeMarketTransaction(**typed, **fees)
        else:
            raise Left("a transaction whose sender can't be found")
    try:
        with lines.unchanged():
            return whole(lines.recover_sender(kinds))
    except InvalidSignatureError as error:
        raise Left("a wrong signature, which is judged before the EVM") from error


def transaction(it, chain, gas=None, value=None, given=None, access=None):
    """A transaction in JSON, in the ways that the clients write one"""
    tip = it.get("maxPriorityFeePerGas", it.get("priorityFee"))
    fee = it.get("maxFeePerGas", it.get("gasPrice", it.get("gas_price")))
    if fee is None:
        fee = it.get("gasPrice")
    if tip is None:
        tip = fee
    if access is None:
        access = it.get("accessList")
    blobs = authorizations = None
    hashes = it.get("blobVersionedHashes", it.get("blobHashes"))
    if hashes is not None and (hashes or number(it.get("type")) == 3):
        blobs = (number(it.get("maxFeePerBlobGas")), [place(its) for its in hashes])
    own = it.get("authorizationList", it.get("authorizations"))
    if own is not None and (own or number(it.get("type")) == 4):
        authorizations = [signed(its, chain) for its in own]
    tx = Transaction(
        sender=0, nonce=number(it.get("nonce")),
        gas=number(it.get("gas", it.get("gasLimit", it.get("gas_limit"))) if gas is None else gas),
        to=place(it["to"]) if it.get("to") else None, value=number(it.get("value") if value is None else value),
        max_fee=number(fee), max_tip=number(tip), chain=number(it.get("chainId", chain)),
        input=data(it.get("input", it.get("data")) if given is None else given),
        access=[(place(its["address"]), [place(key) for key in its.get("storageKeys", its.get("keys"))])
                for its in access or ()],
        blobs=blobs, authorizations=authorizations,
    )
    if tx.gas >= 2**64 or tx.nonce >= 2**64 or tx.value >= 2**256 or tx.max_fee >= 2**256:
        raise Left("a transaction whose numbers have no encoding")
    tx.sender = sender_of(it, tx)
    return tx


# ---- Each kind of test


def state_test(name, test):
    env, chain = block_of(test["env"]), number(test.get("config", {}).get("chainid", 1))
    before, tx, post = accounts(test["pre"]), test["transaction"], test.get("post") or {}
    ours = post.get(HERE)
    entries = ours or [it for its in post.values() for it in its]
    seen = []
    for entry in entries or [{"indexes": {"data": 0, "gas": 0, "value": 0}}]:
        at = entry["indexes"]
        if at in seen and not ours:
            continue
        seen.append(at)
        def choose(it, which):
            return it[at[which]] if isinstance(it, list) else it

        lists = tx.get("accessLists")
        its = transaction(
            tx, chain, choose(tx["gasLimit"], "gas"), choose(tx["value"], "value"), choose(tx["data"], "data"),
            lists[at["data"]] if lists else None,
        )
        # Some say nothing in it.
        wanted = (entry["hash"], entry.get("logs")) if ours and place(entry["hash"]) else None
        yield Case(name if len(entries) < 2 else f"{name}#{len(seen) - 1}", before, env, [its], chain, None, wanted)


def header_block(header):
    """The block of a header's bytes"""
    n, gas_limit, time = whole(header[8]), whole(header[9]), whole(header[11])
    base_fee, excess = (whole(header[i]) if len(header) > i else 0 for i in (15, 18))
    return {
        "number": n, "timestamp": time, "coinbase": whole(header[2]), "gas_limit": gas_limit, "base_fee": base_fee,
        "randao": whole(header[13]) or whole(header[7]), "excess_blob_gas": excess, "slot": 0,
    }


def old_chain(name, test):
    """The transactions of a chain with other rules, block by block, each on the world that the one before leaves"""
    world, chain = accounts(test["pre"]), number((test.get("config") or {}).get("chainid", 1))
    for i, item in enumerate(test["blocks"]):
        if "rlp" not in item:
            raise Left("a block without its bytes")
        try:
            header, transactions, *_ = rlp.decode(data(item["rlp"]))
            block = header_block(header)
            found = [decode(it if isinstance(it, bytes) else rlp.encode(it)) for it in transactions]
        except InvalidSignatureError as error:
            raise Left("a wrong signature, which is judged before the EVM") from error
        except Exception as error:
            raise Left("a block whose bytes can't be read, and which has other rules") from error
        if not found:
            raise Left("an old block without transactions")
        its = Case(f"{name}#{i}", world, block, found, chain)
        yield its
        # The generator goes on once the case has run.
        world = LAST.get(its.name, world)


# The world after each case that an old chain goes on from
LAST = {}


def payload_block(params):
    """The bytes of the block that a payload for the Engine API stands for, and whether its hash is that of the block"""
    its, _, beacon, requests = params
    own = part("blocks")
    transactions = [data(it) for it in its["transactions"]]
    withdrawals = [
        own.Withdrawal(
            U64(number(it["index"])), U64(number(it["validatorIndex"])), lines.address(place(it["address"])),
            U256(number(it["amount"])),
        ) for it in its["withdrawals"]
    ]

    def root(items):
        from ethereum.merkle_patricia_trie import Trie, root as its_root, trie_set

        found = Trie(secured=False, default=None)
        for i, it in enumerate(items):
            trie_set(found, rlp.encode(Uint(i)), it)
        return its_root(found)

    import hashlib

    summed = hashlib.sha256(
        b"".join(hashlib.sha256(data(it)).digest() for it in requests if len(data(it)) > 1)
    ).digest()

    def least(n):
        return n.to_bytes((n.bit_length() + 7) // 8, "big")

    header = [
        data(its["parentHash"]), keccak256(rlp.encode([])), data(its["feeRecipient"]), data(its["stateRoot"]),
        root(transactions), data(its["receiptsRoot"]), root(withdrawals), data(its["logsBloom"]),
    ]
    # The root of the withdrawals has its place further back.
    withdrawn = header.pop(6)
    header += [b"", *(least(number(its[it])) for it in ("blockNumber", "gasLimit", "gasUsed", "timestamp"))]
    header += [data(its["extraData"]), data(its["prevRandao"]), bytes(8), least(number(its["baseFeePerGas"]))]
    header += [withdrawn, least(number(its["blobGasUsed"])), least(number(its["excessBlobGas"])), data(beacon), summed]
    if "blockAccessList" in its:
        header += [keccak256(data(its["blockAccessList"])), least(number(its["slotNumber"]))]
    body = [it if it[0] < 0x80 else rlp.decode(it) for it in transactions]
    encoded = rlp.encode([header, body, [], [rlp.decode(rlp.encode(it)) for it in withdrawals]])
    return encoded, keccak256(rlp.encode(header)) == data(its["blockHash"])


def engine_chain(test):
    """The same as a test with blocks"""
    blocks = []
    for it in test["engineNewPayloads"]:
        if len(it["params"]) != 4 or "blockHash" not in it["params"][0]:
            raise Left("a payload of an older fork")
        encoded, is_whole = payload_block(it["params"])
        if not is_whole:
            raise Left("a payload that isn't the block that it names, which is judged before the EVM")
        refused = {"expectException": it["validationError"]} if "validationError" in it else {}
        blocks.append({"rlp": "0x" + encoded.hex(), **refused})
    return test | {"blocks": blocks}


def genesis_rlp(header):
    """The bytes of a first block from its header in JSON"""
    names = {
        "parentHash": 32, "uncleHash": 32, "coinbase": 20, "stateRoot": 32, "transactionsTrie": 32, "receiptTrie": 32,
        "bloom": 256, "difficulty": 0, "number": 0, "gasLimit": 0, "gasUsed": 0, "timestamp": 0, "extraData": -1,
        "mixHash": 32, "nonce": 8, "baseFeePerGas": 0, "withdrawalsRoot": 32, "blobGasUsed": 0, "excessBlobGas": 0,
        "parentBeaconBlockRoot": 32, "requestsHash": 32, "blockAccessListHash": 32, "slotNumber": 0,
    }
    fields = []
    for name, size in names.items():
        if name in header:
            n = 0 if size == -1 else number(header[name])
            fields.append(data(header[name]) if size == -1 else n.to_bytes(size or (n.bit_length() + 7) // 8, "big"))
    return "0x" + rlp.encode([fields, [], [], []]).hex()


def exact_chain(name, test):
    """The lines of a chain with the rules here, once with each block's parts and once as its bytes, and what is wrong
    with them. Its answers are those that the client expects."""
    test = test | {"config": {"chainid": "0x1"} | (test.get("config") or {})}
    if "genesisRLP" not in test:
        test |= {"genesisRLP": genesis_rlp(test["genesisBlockHeader"])}
    if not test["blocks"]:
        raise Left("no blocks")
    if number(test["genesisBlockHeader"]["stateRoot"]) == 0:
        # A made-up root, with which no block is valid
        return old_chain(name, test)
    test = {"postState": {}} | test
    # What only the bytes of a block can show has no line of the first kind.
    found = [it for it in convert_chain(name, test) if it[1] or it[2]] + bytes_chain(name, test)
    if not test.get("postState"):
        # The last header has the root of the state anyway.
        for _, _, wrong, _ in found:
            wrong[:] = [it for it in wrong if it != "last state"]
    return found


def traced(name, test):
    """A transaction of a real network with the accounts that it needs"""
    genesis, context = test["genesis"], test.get("context") or {}
    config = genesis.get("config") or {}
    if not test.get("input"):
        raise Left("a trace without its transaction")
    chain = number(config.get("chainId", 1))
    try:
        tx = decode(data(test["input"]))
    except InvalidSignatureError as error:
        raise Left("a wrong signature, which is judged before the EVM") from error
    yield Case(name, accounts(genesis["alloc"]), block_of(context, ""), [tx], tx.chain or chain)


def moved(name, before, env, txs):
    """The input of `evm t8n`"""
    if txs is None:
        raise Left("no transactions")
    if isinstance(txs, str):
        its = [decode(it if isinstance(it, bytes) else rlp.encode(it)) for it in rlp.decode(data(txs))]
        chain = next((tx.chain for tx in its if tx.chain), 1)
    else:
        chain = next((number(it["chainId"]) for it in txs if it.get("chainId")), 1)
        its = [transaction(it, chain) for it in txs]
    if not its:
        raise Left("no transactions")
    block = block_of(env)
    hashes = {number(n): place(it) for n, it in (env.get("blockHashes") or {}).items()}
    yield Case(name, accounts(before), block, its, chain, hashes)


def old_vm_test(name, test):
    """A test of the EVM alone, as a transaction to its contract with the gas that it has and what every call costs"""
    its, before = test["exec"], accounts(test.get("pre") or {})
    caller, to = place(its["caller"]), place(its["address"])
    nonce, _, _, slots = before.get(to, (0, 0, b"", {}))
    before[to] = (nonce, before.get(to, (0, 0))[1], data(its["code"]), slots)
    if caller == to:
        caller = common.SENDER
    price, given = number(its["gasPrice"]), data(its["data"])
    tx = Transaction(caller, 0, 0, to, number(its["value"]), price, price, 1, given)
    least = common.its_gas(tx)
    tx.gas = min(number(its["gas"]) + least, MOST_GAS)
    before[caller] = (0, 2**200, b"", before.get(caller, (0, 0, b"", {}))[3])
    yield Case(name, before, block_of(test["env"]), [tx])


def crasher(name, test):
    its, env = test["case"], test["case"]["env"]
    yield Case(name, accounts(its["pre"]), block_of(env, ""), [transaction(its["tx"], 1)])


def shell(name, options):
    """The code that a line for the shell gives to `evm`"""
    given = {a: b for a, b in zip(options, options[1:]) if a.startswith("--")}
    if "--code" not in given:
        raise Left("a line for the shell without code")
    to = place(given.get("--receiver", f"{common.TARGET:x}"))
    before = {common.SENDER: (0, common.RICH, b"", {}), to: (0, 0, data(given["--code"]), {})}
    tx = common.call(to, data(given.get("--input", "")), number(given.get("--gas", 1_000_000)))
    yield Case(name, before, BLOCK | {"coinbase": place(given.get("--coinbase", f"{common.COINBASE:x}"))}, [tx])


def scene_test(name, scene, its):
    if scene is None:
        raise Left("a statement that isn't understood")
    before, block, tx, hashes = its
    is_ours = scene.known["rev"] == FORK.upper()
    yield Case(name, before, block, [tx], 1, hashes, scene.differences if is_ours else None)


def opcode_test(name, runs, why):
    if runs is None:
        raise Left(why)
    for kind, before, block, tx, wanted in runs:
        yield Case(name + kind, before, block, [tx], wanted=wanted)


def is_state_test(it):
    return isinstance(it, dict) and {"env", "pre", "transaction"} <= it.keys()


def read(path, name):
    """For each test in a file its name and a function that gives its cases, or the lines of a chain"""
    here = json.loads(path.read_text())
    if isinstance(here, list) or not isinstance(here, dict):
        return
    if "genesis" in here and ("context" in here or "input" in here):
        yield name, lambda: traced(name, here)
    elif "case" in here and "fork" in here:
        yield name, lambda: crasher(name, here)
    elif "cli" in here:
        given = here.get("stdin")
        if isinstance(given, dict) and "alloc" in given and "txs" in given:
            yield name, lambda: moved(name, given["alloc"], given["env"], given["txs"])
        elif isinstance(given, dict) and any(map(is_state_test, given.values())):
            for own, test in given.items():
                yield f"{name}/{own}", lambda test=test, own=own: state_test(f"{name}/{own}", test)
        else:
            yield name, lambda: shell(name, here["cli"])
    else:
        for own, test in here.items():
            full = f"{name}/{own}"
            if is_state_test(test):
                yield full, lambda test=test, full=full: state_test(full, test)
            elif isinstance(test, dict) and "exec" in test and "env" in test:
                yield full, lambda test=test, full=full: old_vm_test(full, test)
            elif isinstance(test, dict) and "pre" in test and ("blocks" in test or "engineNewPayloads" in test):
                yield full, lambda test=test, full=full: chain_test(full, test)


def chain_test(name, test):
    if "engineNewPayloads" in test:
        if test["network"] not in NETWORKS:
            raise Left("a payload of an older fork")
        test = engine_chain(test)
    if test.get("network") in NETWORKS:
        return exact_chain(name, test)
    return old_chain(name, test)


def folders(folder):
    """The files with tests, and the folders that have the input of `evm t8n` as files"""
    for path in sorted(folder.rglob("*")):
        name = str(path.relative_to(folder))
        if ".git/" in name or any(it in name for it in NOT_TESTS):
            continue
        if path.name == "env.json" and (path.parent / "alloc.json").exists():
            yield path.parent, name.rsplit("/", 1)[0]
        elif path.suffix in (".json", ".min") and path.is_file() and path.stat().st_size < MOST_BYTES:
            yield path, name


def judge(case):
    """The lines of a case, what the client expects and the specification doesn't give, or None if the client says
    nothing for this fork, and what the results are"""
    hashes = None
    if case.hashes is not None:
        n = case.block["number"]
        shown = [f"{i:x}={case.hashes.get(i, 0):x}" for i in range(max(n - 256, 0), n)]
        hashes = ",".join(shown) or "-"
    # A number for blobs that no block had
    texts, found = run(case.name, case.before, case.transactions, case.block, hashes, case.chain)
    LAST[case.name] = found[-1][2]
    wrong = None
    result, logs, after = found[-1]
    if callable(case.wanted):
        wrong = case.wanted(result, after, logs)
    elif case.wanted:
        root, hash_of_logs = case.wanted
        wrong = [] if state_root(lines.trie(after)) == data(root) else ["wants another state"]
        if hash_of_logs is not None and keccak256(rlp.encode(logs)) != data(hash_of_logs):
            wrong.append("wants other logs")
    return texts, wrong, [result.split(":")[0] for result, _, _ in found]


def key(case):
    """What makes two cases the same, whatever they are called"""
    return keccak256(repr((sorted(clean(case.before).items()), case.block, case.transactions, case.hashes)).encode())


def sources(folder, pattern):
    return [(path, path.name) for path in sorted(folder.glob(pattern))]


def convert(task):
    """What a file or a folder has: for each test its name with its lines, a hash of each, what is wrong with it and
    whether the client has judged it, or the reason why it isn't run"""
    path, name = task
    found, results = [], Counter()

    def tests():
        if path.suffix == ".cpp":
            for own, scene, its in transitions.scenes(path):
                yield f"{name}/{own}", lambda own=own, scene=scene, its=its: scene_test(f"{name}/{own}", scene, its)
        elif path.suffix == ".nim":
            for own, runs, why in assembler.cases(path.read_text()):
                yield f"{name}/{own}", lambda own=own, runs=runs, why=why: opcode_test(f"{name}/{own}", runs, why)
        elif path.is_dir():
            env, before = (json.loads((path / f"{it}.json").read_text()) for it in ("env", "alloc"))
            for txs in sorted([*path.glob("*txs*.json"), *path.glob("*txs*.rlp")]):
                full = f"{name}/{txs.name}"
                yield full, lambda txs=txs, full=full: moved(full, before, env, json.loads(txs.read_text()))
        elif path.parent.joinpath("env.json").exists() and path.parent.joinpath("alloc.json").exists():
            return
        else:
            yield from read(path, name)

    def take_chain(its):
        for own, text, wrong, reason in its:
            if text is None:
                why = f"the client's own data: {', '.join(wrong)}" if wrong else f"refused before the EVM: {reason}"
                found.append((own, None, why))
                continue
            results["blocks"] += 1
            for line in text.split("\n"):
                found.append((own, ([line + "\n"], keccak256(line.rsplit(" ", 1)[0].encode()), wrong, True), ""))

    def take_case(case):
        cases = [case]
        if any(tx.gas > MOST_GAS for tx in case.transactions) and not case.wanted:
            # As it is, today's rules refuse it. EIP-7825
            txs = [Transaction(**{**vars(tx), "gas": min(tx.gas, MOST_GAS)}) for tx in case.transactions]
            cases.append(case._replace(name=case.name + "~gas", transactions=txs))
        for one in cases:
            texts, wrong, how = judge(one)
            results.update(how)
            found.append((one.name, ([it + "\n" for it in texts], key(one), wrong or [], wrong is not None), ""))

    def take(full, its):
        try:
            its = its()
            if isinstance(its, list):
                return take_chain(its)
            its = iter(its)
            case = next(its, None)
        except Left as left:
            return found.append((full, None, str(left)))
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as error:
            return found.append((full, None, f"data that can't be read: {error!r}"))
        while case is not None:
            take_case(case)
            try:
                case = next(its, None)
            except Left as left:
                return found.append((full, None, str(left)))
            except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as error:
                return found.append((full, None, f"data that can't be read: {error!r}"))

    try:
        for full, its in tests():
            take(full, its)
    except (json.JSONDecodeError, UnicodeDecodeError):
        found.append((name, None, "a file that isn't JSON"))
    return found, results
