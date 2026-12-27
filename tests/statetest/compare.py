"""Compares each step of `evm.py` with Ethereum's own specification, and names the first one that differs.

    python compare.py FIXTURES [COUNT SEED] [--only TEXT] [--jobs N]

FIXTURES is a file of state tests, or a folder with such files. With COUNT and SEED, only that many of the files are
taken, chosen at random. `--only` takes the tests with TEXT in their names.

A step is the depth, the place in the code, the opcode, the gas before it, and the top six words of the stack. Both run
the same transaction at the same time, the specification within this program. Its `src` folder has to be on PYTHONPATH.
"""

import argparse
import json
import os
import random
import subprocess
import sys
import threading
from multiprocessing import Pool
from pathlib import Path

from evm import HERE, read_cases
from make import deep
import lines
from lines import IS_AMSTERDAM, Ops

from ethereum.trace import EvmStop, OpException, OpStart, TransactionEnd, set_evm_trace

InvalidOpcode = lines.part("vm.exceptions").InvalidOpcode
# As many words of the stack as goevmlab compares
TOP = 6


class Differs(Exception):
    """Says what differs first."""


def show(step):
    if step is None:
        return "nothing, it has ended"
    try:
        name = Ops(step["op"]).name
    except ValueError:
        name = "no opcode"
    stack = " ".join(step["stack"])
    return f"depth {step['depth']}, pc {step['pc']}, op {step['op']:#04x} ({name}), gas {step['gas']}, stack [{stack}]"


class Follower:
    """Gets the specification's events, and reads a line of ours for each step."""

    def __init__(self, ours):
        self.ours = ours
        self.count = 0
        self.last = None
        # How the message ends
        self.ending = None
        # Our last line has been read.
        self.is_over = False

    def read(self):
        """Our next step, or None and a line that is none"""
        text = self.ours.readline()
        if not text.startswith("{"):
            raise RuntimeError(f"evm.py says: {text}{self.ours.read()}")
        line = json.loads(text)
        if "pc" not in line:
            self.is_over = "stateRoot" in line
            return None, line
        line["stack"] = line["stack"][-TOP:]
        return line, None

    def __call__(self, evm, event):
        if isinstance(event, OpStart):
            op = event.op.value
        elif isinstance(event, OpException) and isinstance(event.error, InvalidOpcode):
            # There is no event before a byte that is no opcode.
            op = event.error.code
        elif isinstance(event, EvmStop) and evm.running and evm.code:
            # The end of the code, where no opcode says so
            op = Ops.STOP.value
        elif isinstance(event, TransactionEnd):
            self.ending = event
            return
        else:
            return
        wanted = {
            "pc": int(evm.pc),
            "op": op,
            "gas": hex(evm.gas_meter.gas_left if IS_AMSTERDAM else evm.gas_left),
            "stack": [hex(word) for word in evm.stack[-TOP:]],
            "depth": int(evm.depth if IS_AMSTERDAM else evm.message.depth) + 1,
        }
        self.compare(wanted, self.read()[0])

    def compare(self, wanted, found):
        if wanted != found:
            before = f"    both before:   {show(self.last)}\n" if self.last else ""
            raise Differs(
                f"step {self.count} differs\n{before}"
                f"    specification: {show(wanted)}\n    here:          {show(found)}"
            )
        self.last = wanted
        self.count += 1

    def end(self, is_valid):
        """Compares what comes after the last step."""
        found, line = self.read()
        if found:
            self.compare(None, found)
        if is_valid != ("gasUsed" in line):
            raise Differs(f"the transaction is {'valid' if is_valid else 'invalid'} in the specification, but not here")
        # The specification has no such event if a message ends before its first frame: for a creation at an address
        # that is taken, and since Amsterdam for too little gas.
        if self.ending:
            wanted = {"output": self.ending.output.hex(), "gasUsed": hex(self.ending.gas_used)}
            if self.ending.error:
                wanted["error"] = "failed"
            if line != wanted:
                raise Differs(f"the end differs\n    specification: {wanted}\n    here:          {line}")
        if is_valid:
            self.read()


def compare_case(case, ours):
    """How many steps are the same, and what differs then"""
    block, hashes, *transaction, before = case.fields
    follower = Follower(ours)
    set_evm_trace(follower)
    try:
        result = "invalid"
        if case.is_signed:
            result, _ = lines.Replay(block, hashes, before, case.excess_blob_gas).run(transaction)
        follower.end(result != "invalid")
    except Differs as differs:
        while not follower.is_over:
            follower.read()
        return follower.count, str(differs)
    return follower.count, None


# `evm.py` at work, in each process of its own
program = None


def compare_file(task):
    """The name of each case in a file, its steps, what differs, and if the state's root is what the test wants"""
    global program
    path, only = task
    if program is None:
        command = [sys.executable, HERE / "evm.py", "statetest", "--json", "--nomemory", "--noreturndata"]
        pipe = subprocess.PIPE
        program = subprocess.Popen(command, stdin=pipe, stdout=pipe, stderr=pipe, text=True)
    program.stdin.write(f"{path}\n")
    program.stdin.flush()
    found = []
    for case in read_cases(path):
        found.append((case.name, *deep(lambda: compare_case(case, program.stderr))))
    answer = ""
    while not answer.endswith("]\n"):
        answer += program.stdout.readline()
    passed = [it["pass"] for it in json.loads(answer)]
    return [(*it, passes) for it, passes in zip(found, passed, strict=True) if only in it[0]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("count", type=int, nargs="?")
    parser.add_argument("seed", type=int, nargs="?", default=0)
    parser.add_argument("--only", default="")
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    options = parser.parse_args()
    paths = sorted(options.fixtures.glob("**/*.json")) if options.fixtures.is_dir() else [options.fixtures]
    if options.count is not None:
        paths = random.Random(options.seed).sample(paths, min(options.count, len(paths)))
    cases = steps = differ = fail = 0
    with Pool(options.jobs) as pool:
        for found in pool.imap_unordered(compare_file, [(path.resolve(), options.only) for path in paths]):
            for name, count, differs, passes in found:
                cases, steps = cases + 1, steps + count
                if not passes:
                    fail += 1
                    print(f"{lines.show_name(name)}: another state root than the test wants", flush=True)
                if differs:
                    differ += 1
                    print(f"{lines.show_name(name)}: {differs}", flush=True)
    print(f"{cases} tests with {steps} steps: {differ} differ, and {fail} have another state root than the test wants")
    if differ or not cases:
        sys.exit(1)


if __name__ == "__main__":
    sys.setrecursionlimit(50_000)
    threading.stack_size(512 * 2**20)
    main()
