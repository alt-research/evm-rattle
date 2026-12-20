"""Reads Ethereum's official tests, state tests and blockchain tests, and compares what the specification says with what
they say."""

import functools
import itertools
import json
import linecache
import os
import random
import traceback
from types import SimpleNamespace

from ethereum.crypto.elliptic_curve import secp256k1_recover
from ethereum.crypto.hash import keccak256
from ethereum.exceptions import EthereumException, InvalidSignatureError
from ethereum.merkle_patricia_trie import Trie, root, trie_set
from ethereum.state import Account
from ethereum.state_mpt import state_root
from ethereum_rlp import rlp
from ethereum_rlp.exceptions import DecodingError
from ethereum_types.bytes import Bytes
from ethereum_types.numeric import U64, U256, Uint

import lines
from lines import FORK, IS_AMSTERDAM, Transaction, address, clean, fork, its_types, number, trie, whole, word

# The networks of the blockchain tests: the fork at the start, and the one from second 15,000 on if there is another
NETWORKS = {
    "osaka": {
        "Osaka": ["osaka"],
        "BPO1": ["bpo1"],
        "BPO2": ["bpo2"],
        "PragueToOsakaAtTime15k": ["prague", "osaka"],
        "OsakaToBPO1AtTime15k": ["osaka", "bpo1"],
        "BPO1ToBPO2AtTime15k": ["bpo1", "bpo2"],
    },
    "amsterdam": {"Amsterdam": ["amsterdam"], "BPO2ToAmsterdamAtTime15k": ["bpo2", "amsterdam"]},
}[FORK]
MOST_BLOBS = {"osaka": {"osaka": 9, "bpo1": 15, "bpo2": 21}, "amsterdam": {"amsterdam": 21}}[FORK]


@functools.cache
def specification(name):
    """What of the specification of a fork is used as it is"""
    parts = [lines.part(part, name) for part in ("fork", "blocks", "transactions")]
    return SimpleNamespace(fork=parts[0], Block=parts[1].Block, decode_transaction=parts[2].decode_transaction)


def accounts(state):
    """The nonce, balance, code and storage of each account that a fixture lists"""
    found = {}
    for name, account in state.items():
        slots = {number(key): number(value) for key, value in account["storage"].items()}
        code = bytes.fromhex(account["code"][2:])
        found[number(name)] = (number(account["nonce"]), number(account["balance"]), code, slots)
    return found


def authority(authorization):
    try:
        return whole(lines.recover_authority(authorization))
    except InvalidSignatureError:
        return None


def decode(encoded):
    """The transaction. Blobs and authorizations without a `to` can't be decoded, but `execute` can get such a
    transaction, so it is decoded with another `to`."""
    def read(encoded):
        if encoded[0] >= 0xC0:
            return rlp.decode_to(its_types.LegacyTransaction, encoded)
        return its_types.decode_transaction(Bytes(encoded))

    sender = None
    try:
        tx = read(encoded)
    except DecodingError:
        fields = list(rlp.decode(encoded[1:]))
        if encoded[0] not in (3, 4) or len(fields) < 13 or fields[5] != b"":
            raise
        *signed, parity, r, s = fields
        signed_hash = keccak256(encoded[:1] + rlp.encode(signed))
        key = secp256k1_recover(U256(whole(r)), U256(whole(s)), U256(whole(parity)), signed_hash)
        sender = keccak256(key)[12:]
        fields[5] = address(0)
        tx = read(encoded[:1] + rlp.encode(fields))
    chain = its_types.chain_id(tx)
    fees = [tx.max_fee_per_gas, tx.max_priority_fee_per_gas] if hasattr(tx, "max_fee_per_gas") else [tx.gas_price] * 2
    # The program's types have no room for more.
    assert int(tx.nonce) < 2**64 and int(tx.gas) < 2**64 and all(int(fee) < 2**256 for fee in fees)
    blobs = authorizations = None
    if isinstance(tx, its_types.BlobTransaction):
        blobs = (int(tx.max_fee_per_blob_gas), [whole(it) for it in tx.blob_versioned_hashes])
    if isinstance(tx, its_types.SetCodeTransaction):
        authorizations = [
            (int(it.chain_id), whole(it.address), int(it.nonce), authority(it)) for it in tx.authorizations
        ]
    return Transaction(
        sender=whole(sender or lines.recover_sender(tx)),
        nonce=int(tx.nonce),
        gas=int(tx.gas),
        to=None if sender or not tx.to else whole(tx.to),
        value=int(tx.value),
        max_fee=int(fees[0]),
        max_tip=int(fees[1]),
        chain=None if chain is None else int(chain),
        input=bytes(tx.data),
        access=[(whole(it.account), [whole(key) for key in it.slots]) for it in getattr(tx, "access_list", ())],
        blobs=blobs,
        authorizations=authorizations,
    )


def convert(name, test, entry):
    """The line of a case, and what is wrong with it"""
    env, sender = test["env"], number(test["transaction"]["sender"])
    tx = decode(bytes.fromhex(entry["txbytes"][2:]))
    fields = ["Number", "Timestamp", "Coinbase", "GasLimit", "BaseFee", "Random", "ExcessBlobGas"]
    values = [number(env["current" + field]) for field in fields]
    its = (number(test["config"]["chainid"]), MOST_BLOBS[FORK], number(env.get("slotNumber", "0x0")))
    block = lines.show_block(*values, *its)
    hashes, before = lines.show_hashes(values[0]), lines.show_accounts(accounts(test["pre"]))
    wanted = accounts(entry["state"])
    replay = lines.Replay(block, hashes, before, values[-1])
    result, logs = replay.run(tx.show())
    after = replay.after()

    wrong = []
    if tx.sender != sender:
        wrong.append("sender")
    if (result == "invalid") != ("expectException" in entry):
        wrong.append(result)
    if clean(after) != clean(wanted):
        wrong.append("state")
    if keccak256(rlp.encode(logs)) != bytes.fromhex(entry["logs"][2:]):
        wrong.append("logs")
    seen = {place: after.get(place, (0, 0, b"", {})) for place in {*after, *wanted}}
    line = [block, hashes if replay.asks_for_hash else "-", *tx.show(), result, lines.show_logs(logs), before]
    return " ".join([*line, lines.show_accounts(seen), name.replace(" ", "_")]), wrong


# ---- Blockchain tests


def refusal(error):
    """Which check of the specification refused a block, and whether `execute_block` has it too"""
    calls = [call for call in traceback.extract_tb(error.__traceback__) if "/forks/" in call.filename]
    names = [call.name for call in calls]
    kind = type(error).__name__
    if "process_checked_system_transaction" in names:
        return f"system call: {error}".split(" call failed")[0], True
    if "process_transaction" in names:
        return f"transaction: {kind}", not isinstance(error, InvalidSignatureError)
    if "decode_transaction" in names:
        # Without a `to`, where the type needs one, it can still be decoded here.
        return f"encoding of a transaction: {kind}", isinstance(error, DecodingError)
    if "parse_deposit_requests" in names:
        return "layout of a deposit", False
    if kind == "BlockAccessListGasLimitExceededError":
        return "length of the access list", True
    if not calls:
        return f"encoding of the block: {kind}", False
    # The condition above the `raise`. An error of the arithmetic has none.
    source = [linecache.getline(calls[-1].filename, n).strip() for n in range(calls[-1].lineno, 0, -1)]
    its_body = itertools.takewhile(lambda line: not line.startswith("def "), source)
    condition = next((line[3:].rstrip(":") for line in its_body if line.startswith("if ")), f"{kind}: {source[0]}")
    return f"header: {condition}", False


def read(state):
    """What `trie` was made from"""
    found = {}
    for name, account in state._main_trie._data.items():
        storage = state._storage_tries.get(name)
        slots = {whole(key): int(value) for key, value in storage._data.items()} if storage else {}
        found[whole(name)] = (int(account.nonce), int(account.balance), state.get_code(account.code_hash), slots)
    return clean(found)


def receipts_root(spec, block, receipts):
    """From the results and the logs that a line has"""
    found, used = Trie(secured=False, default=None), 0
    for i, (tx, (result, logs)) in enumerate(zip(block.transactions, receipts, strict=True)):
        how, gas, _ = result.split(":")
        used += number(gas.split(",")[0])
        error = None if how == "ok" else Exception()
        receipt = spec.fork.make_receipt(spec.decode_transaction(tx), error, Uint(used), logs)
        trie_set(found, rlp.encode(Uint(i)), receipt)
    return root(found)


def convert_block(name, item, chain, forks):
    """The line of a block if `execute_block` can judge it, what is wrong with it, and why the specification refuses it.
    `chain` goes on."""
    encoded = bytes.fromhex(item["rlp"][2:])
    timestamp = whole(rlp.decode(encoded)[0][11])
    name_of_fork = forks[-1] if timestamp >= 15_000 else forks[0]
    spec, state = specification(name_of_fork), read(chain.state)
    try:
        block = rlp.decode_to(spec.Block, encoded)
    except DecodingError as error:
        # Its header has other fields than those of its fork.
        return None, [] if "expectException" in item else [repr(error)], refusal(error)[0]
    # The first block's parent is there too.
    header, hashes = block.header, fork.get_last_256_block_hashes(chain)[-int(block.header.number) :]
    first = int(header.number) - len(hashes)
    reason = None
    try:
        with lines.unchanged():
            spec.fork.state_transition(chain, block)
    except (AssertionError, EthereumException, DecodingError, OverflowError) as error:
        reason, is_ours = refusal(error)
    wrong = []
    if (reason is not None) != ("expectException" in item):
        wrong.append(f"the specification refuses it: {reason}" if reason else "the specification doesn't refuse it")
    elif reason and not is_ours:
        return None, wrong, reason
    if name_of_fork not in MOST_BLOBS:
        return None, wrong, f"block of the fork {name_of_fork}"

    own = [tx if isinstance(tx, bytes) else rlp.encode(tx) for tx in block.transactions]
    try:
        transactions = "|".join("/".join(decode(tx).show()) for tx in own) or "-"
    except DecodingError:
        return None, wrong, reason
    withdrawals = ";".join(f"{whole(it.address):x}:{int(it.amount):x}" for it in block.withdrawals) or "-"
    values = [header.number, header.timestamp, whole(header.coinbase), header.gas_limit, header.base_fee_per_gas]
    values += [whole(header.prev_randao), header.excess_blob_gas, chain.chain_id, MOST_BLOBS[name_of_fork]]
    values += [getattr(header, "slot_number", 0)]
    shown = lines.show_block(*map(int, values))
    given = ",".join(f"{first + i:x}={whole(it):x}" for i, it in enumerate(hashes))
    roots = f"{whole(header.parent_hash):x},{whole(header.parent_beacon_block_root):x}"
    before = lines.show_accounts(state)
    replay = lines.Replay(shown, given, before, int(header.excess_blob_gas), roots)
    result = replay.run_whole(transactions, withdrawals)
    after = "-"
    if replay.error is None:
        seen = replay.after()
        after = lines.show_accounts(seen)
    if (replay.error is None) != (reason is None or bool(wrong)):
        wrong.append(f"the line gives {replay.error!r}")
    elif reason is None:
        output = replay.output
        # What the header names, and not what the specification computes
        kinds = "".join(str(tx[0] if tx[0] < 0x80 else 0) for tx in own)
        result[2] = f"{kinds}:{header.receipt_root.hex()}:{header.bloom.hex()}:{header.state_root.hex()}"
        if state_root(trie(clean(seen))) != header.state_root:
            wrong.append("state")
        if receipts_root(spec, block, lines.Run.receipts) != header.receipt_root:
            wrong.append("receipts")
        if fork.compute_requests_hash(output.requests) != header.requests_hash:
            wrong.append("requests")
        used = output.block_gas_used
        if IS_AMSTERDAM:
            used = max(used, output.block_state_gas_used)
            if lines.part("block_access_lists").hash_block_access_list(output.block_access_list) != (
                header.block_access_list_hash
            ):
                wrong.append("access list")
        if (used, output.blob_gas_used) != (header.gas_used, header.blob_gas_used):
            wrong.append("gas")
    fields = ["=", shown, given if replay.asks_for_hash else "-", roots, transactions, withdrawals, *result, before]
    return " ".join([*fields, after, name.replace(" ", "_")]), wrong, reason


def convert_chain(name, test):
    """For each block its name, its line, what is wrong with it, and why it is refused"""
    forks = NETWORKS[test["network"]]
    genesis = rlp.decode_to(specification(forks[0]).Block, bytes.fromhex(test["genesisRLP"][2:]))
    state, its_id = trie(accounts(test["pre"])), U64(number(test["config"]["chainid"]))
    chain = fork.BlockChain(blocks=[genesis], state=state, chain_id=its_id)
    if state_root(chain.state) != genesis.header.state_root:
        return [(name, None, ["the first state"], None)]
    found = []
    for i, item in enumerate(test["blocks"]):
        full = name if len(test["blocks"]) == 1 else f"{name}#{i}"
        try:
            line, wrong, reason = convert_block(full, item, chain, forks)
        except Exception as error:
            line, wrong, reason = None, [repr(error)], None
        if reason:
            reason += f" ({item['expectException']})" if "expectException" in item else ""
            reason = None if wrong else reason
        found.append((full, line, wrong, reason))
        if wrong:
            # What comes after it has another start.
            return found
    if read(chain.state) != clean(accounts(test["postState"])):
        found[-1][2].append("last state")
    if keccak256(rlp.encode(chain.blocks[-1].header)) != bytes.fromhex(test["lastblockhash"][2:]):
        found[-1][2].append("last hash")
    return found


# ---- Blocks from their bytes

# Which of the three schedules of blobs a fork has
SCHEDULES = {"osaka": 0, "bpo1": 1, "bpo2": 2, "amsterdam": 2}
# How many times each block is also taken with one bit changed. `make.py` sets it.
MUTATED = int(os.environ.get("EVM_MUTATED", "0"))


def judge(spec, chain, encoded):
    """`valid` and the hash of the block's header, or `invalid` and why the specification refuses these bytes.
    `chain` goes on."""
    try:
        block = rlp.decode_to(spec.Block, encoded)
        with lines.unchanged():
            spec.fork.state_transition(chain, block)
        return f"valid:{keccak256(rlp.encode(block.header)).hex()}", None
    except (AssertionError, EthereumException, DecodingError, OverflowError) as error:
        return "invalid", refusal(error)[0]


def bytes_block(name, item, chain, forks, fork_before):
    """The line of a block from its bytes, what is wrong with it, why the specification refuses it, and its fork.
    `chain` goes on."""
    encoded = bytes.fromhex(item["rlp"][2:])
    try:
        timestamp = whole(rlp.decode(encoded)[0][11])
        name_of_fork = forks[-1] if timestamp >= 15_000 else forks[0]
    except Exception:
        # These bytes are no block of any fork.
        name_of_fork = fork_before
    spec, parent = specification(name_of_fork), chain.blocks[-1].header
    held = read(chain.state)
    before = lines.show_accounts(held)
    hashes = fork.get_last_256_block_hashes(chain)[-(int(parent.number) + 1) :]
    first = int(parent.number) + 1 - len(hashes)
    given = ",".join(f"{first + i:x}={whole(it):x}" for i, it in enumerate(hashes))
    rules = f"{'a' if name_of_fork == 'amsterdam' else 'o'}:{SCHEDULES.get(name_of_fork)}"
    rules += f":{int(chain.chain_id):x}:{int(fork_before == 'amsterdam')}"
    start = ["@", rules, rlp.encode(parent).hex(), given or "-"]
    texts = []
    # The same block with one bit changed, each time on a copy of the chain
    rng = random.Random(name)
    for i in range(MUTATED if name_of_fork in SCHEDULES else 0):
        other = bytearray(encoded)
        other[rng.randrange(len(other))] ^= 1 << rng.randrange(8)
        trial = fork.BlockChain(blocks=list(chain.blocks), state=trie(held), chain_id=chain.chain_id)
        wanted, _ = judge(spec, trial, bytes(other))
        texts.append(" ".join([*start, other.hex(), wanted, before, f"{name.replace(' ', '_')}~{i}"]))
    wanted, reason = judge(spec, chain, encoded)
    wrong = []
    if (reason is not None) != ("expectException" in item):
        wrong.append(f"the specification refuses it: {reason}" if reason else "the specification doesn't refuse it")
    if name_of_fork not in SCHEDULES:
        return None, wrong, f"block of the fork {name_of_fork}", name_of_fork
    texts.append(" ".join([*start, encoded.hex(), wanted, before, name.replace(" ", "_")]))
    return "\n".join(texts), wrong, reason, name_of_fork if reason is None else fork_before


def bytes_chain(name, test):
    """For each block its name, its line, what is wrong with it, and why it is refused"""
    forks = NETWORKS[test["network"]]
    genesis = rlp.decode_to(specification(forks[0]).Block, bytes.fromhex(test["genesisRLP"][2:]))
    state, its_id = trie(accounts(test["pre"])), U64(number(test["config"]["chainid"]))
    chain = fork.BlockChain(blocks=[genesis], state=state, chain_id=its_id)
    if state_root(chain.state) != genesis.header.state_root:
        return [(name, None, ["the first state"], None)]
    found, fork_before = [], forks[0]
    for i, item in enumerate(test["blocks"]):
        full = name if len(test["blocks"]) == 1 else f"{name}#{i}"
        try:
            line, wrong, reason, fork_before = bytes_block(full, item, chain, forks, fork_before)
        except Exception as error:
            line, wrong, reason = None, [repr(error)], None
        if reason and "expectException" in item:
            reason += f" ({item['expectException']})"
        found.append((full, line, wrong, None if wrong else reason))
        if wrong:
            return found
    if read(chain.state) != clean(accounts(test["postState"])):
        found[-1][2].append("last state")
    if keccak256(rlp.encode(chain.blocks[-1].header)) != bytes.fromhex(test["lastblockhash"][2:]):
        found[-1][2].append("last hash")
    return found


# ---- Both


def convert_file(task):
    """For each case in a part of a file its name, its line, what is wrong with it, and why its block is refused"""
    path, only, part, parts, as_bytes = task
    found = []
    for name, test in list(json.loads(path.read_text()).items())[part::parts]:
        if "blocks" in test:
            if test["network"] in NETWORKS and only in name:
                found += (bytes_chain if as_bytes else convert_chain)(name, test)
            continue
        if as_bytes:
            continue
        entries = test["post"].get(FORK.capitalize(), [])
        for i, entry in enumerate(entries):
            full = name if len(entries) == 1 else f"{name}#{i}"
            if only in full:
                try:
                    found.append((full, *convert(full, test, entry), None))
                except InvalidSignatureError as error:
                    refused = entry.get("expectException")
                    wrong, reason = ([], f"signature ({refused})") if refused else ([repr(error)], None)
                    found.append((full, None, wrong, reason))
                except Exception as error:
                    found.append((full, None, [repr(error)], None))
    return found
