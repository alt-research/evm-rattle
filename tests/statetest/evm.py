#!/usr/bin/env python3
"""Runs Ethereum's state tests with the EVM here. It takes the same options and prints the same as `evm statetest` of
geth and of execution-specs, so that tools made for those can drive it. README.md says how.

    evm.py statetest [--json] [--nomemory] [--noreturndata] [FILE]
    evm.py -v

Without FILE, it reads the names of files from standard input, one per line, and answers each before it reads on.

This reads the JSON and works out the state's root. The program `statetest`, built from `src`, runs the transactions.
The `src` folder of https://github.com/ethereum/execution-specs has to be on PYTHONPATH, as for `tests/official`. The
fork is Osaka, or Amsterdam if the environment variable EVM_FORK is `amsterdam`.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "official"))

import lines
from fixtures import MOST_BLOBS, accounts, authority, decode
from lines import Authorization, Transaction, number, whole

from ethereum.exceptions import InvalidSignatureError
from ethereum.state_mpt import State, set_account, set_storage, state_root, store_code
from ethereum_types.numeric import U8, U64, U256

# As the tests call it
FORK = lines.FORK.capitalize()
PROGRAM = HERE.parents[1] / "bazel-bin/tests/statetest/statetest"


class Case(NamedTuple):
    name: str
    # The state's root afterwards
    wanted: str
    # The transaction's signature isn't wrong. The EVM here leaves that to whoever runs it.
    is_signed: bool
    # The fields of the line for the program
    fields: list
    excess_blob_gas: int


def read_authorization(it):
    """The chain, the address, the nonce, and who signed it"""
    signed = Authorization(
        chain_id=U256(number(it["chainId"])),
        address=lines.address(number(it["address"])),
        nonce=U64(number(it["nonce"])),
        y_parity=U8(number(it.get("yParity") or it["v"])),
        r=U256(number(it["r"])),
        s=U256(number(it["s"])),
    )
    return int(signed.chain_id), whole(signed.address), int(signed.nonce), authority(signed)


def read_transaction(tx, at, chain):
    """The transaction of a test, with the data, the gas and the value that `at` chooses"""
    max_fee, max_tip = tx.get("maxFeePerGas"), tx.get("maxPriorityFeePerGas")
    if max_fee is None:
        max_fee = max_tip = tx["gasPrice"]
    access = tx["accessLists"][at["data"]] if tx.get("accessLists") else None
    blobs = authorizations = None
    if tx.get("blobVersionedHashes") is not None:
        blobs = (number(tx["maxFeePerBlobGas"]), [number(it) for it in tx["blobVersionedHashes"]])
    if tx.get("authorizationList") is not None:
        authorizations = [read_authorization(it) for it in tx["authorizationList"]]
    return Transaction(
        sender=number(tx["sender"]),
        nonce=number(tx["nonce"]),
        gas=number(tx["gasLimit"][at["gas"]]),
        to=number(tx["to"]) if tx.get("to") else None,
        value=number(tx["value"][at["value"]]),
        max_fee=number(max_fee),
        max_tip=number(max_tip),
        chain=number(tx["chainId"]) if "chainId" in tx else chain,
        input=bytes.fromhex(tx["data"][at["data"]].removeprefix("0x")),
        access=[(number(it["address"]), [number(key) for key in it["storageKeys"]]) for it in access or ()],
        blobs=blobs,
        authorizations=authorizations,
    )


def is_signed(post):
    """Only a test that a tool has filled has the signature, in the transaction's bytes."""
    if "txbytes" not in post:
        return True
    try:
        decode(bytes.fromhex(post["txbytes"][2:]))
        return True
    except InvalidSignatureError:
        return False


def read_cases(path):
    """The cases of a file for the fork"""
    for name, test in json.loads(Path(path).read_text()).items():
        env = test["env"]
        chain = number(test.get("config", {}).get("chainid", "0x1"))
        fields = ["Number", "Timestamp", "Coinbase", "GasLimit", "BaseFee", "Random", "ExcessBlobGas"]
        values = [number(env.get("current" + field) or "0x0") for field in fields]
        its = (chain, MOST_BLOBS[lines.FORK], number(env.get("slotNumber", "0x0")))
        block, hashes = lines.show_block(*values, *its), lines.show_hashes(values[0])
        before = lines.show_accounts(accounts(test["pre"]))
        for post in test["post"].get(FORK, []):
            tx = read_transaction(test["transaction"], post["indexes"], chain)
            signed = is_signed(post)
            yield Case(name, post["hash"], signed, [block, hashes, *tx.show(), before], values[-1])


def root(text):
    """The state's root, from the accounts of a line"""
    after, state = lines.Before(text), State()
    for code in after.codes.values():
        store_code(state, code)
    for place, account in after.accounts.items():
        set_account(state, place, account)
        for key, value in after.slots[place].items():
            set_storage(state, place, key, value)
    return "0x" + state_root(state).hex()


class Runner:
    """The program at work"""

    def __init__(self, is_traced):
        command = [PROGRAM, "--json"] if is_traced else [PROGRAM]
        self.program = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def run(self, fields):
        """The accounts after a transaction. The program itself writes the steps to standard error."""
        self.program.stdin.write(" ".join(fields) + "\n")
        self.program.stdin.flush()
        answer = self.program.stdout.readline()
        if not answer:
            sys.exit(f"the program has ended with status {self.program.wait()}")
        return answer.split()[1]

    def run_file(self, path):
        results = []
        for case in read_cases(path):
            # An invalid transaction changes nothing.
            found = root(self.run(case.fields) if case.is_signed else case.fields[-1])
            print(json.dumps({"stateRoot": found}), file=sys.stderr, flush=True)
            result = {"name": case.name, "pass": found == case.wanted, "fork": FORK, "stateRoot": found}
            if found != case.wanted:
                result["error"] = f"post state root mismatch: got {found[2:]}, want {case.wanted[2:]}"
            results.append(result)
        print(json.dumps(results, indent=4), flush=True)


def main():
    parser = argparse.ArgumentParser(prog="evm", description=f"Runs Ethereum's state tests for the fork {FORK}.")
    parser.add_argument("-v", "--version", action="version", version="evm version 0.1 (evm-rattle)")
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("statetest", help="run the tests of a file, or of the files named on standard input")
    command.add_argument("--json", action="store_true", help="write each step to standard error, as in EIP-3155")
    command.add_argument("--nomemory", action="store_true", help="changes nothing: the steps never show the memory")
    command.add_argument("--noreturndata", action="store_true", help="changes nothing, for the same reason")
    command.add_argument("file", nargs="?")
    options = parser.parse_args()
    runner = Runner(options.json)
    for path in [options.file] if options.file else sys.stdin:
        runner.run_file(path.strip())


if __name__ == "__main__":
    main()
