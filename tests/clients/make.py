"""Writes inputs that other clients keep for their own tests, with the answers of Ethereum's own specification.

    python make.py [--amsterdam] [--jobs N] [--only CLIENT] OUT CLIENTS [KIND..]

CLIENTS is the folder that `fetch.sh` fills with a checkout of each client. Nothing in there is run, only read. OUT gets
a file for each client and kind, for the programs that `run.py` starts, and `counts.json` for its table. The kinds are:

    words        vectors for the arithmetic, once for the words alone and once as contracts
    tests        state tests, blocks and traced transactions in JSON
    transitions  evmone's tests of whole transactions, which are in C++
    opcodes      Nimbus's tests of single opcodes, which are in Nim
    sources      the contracts within the sources of unit tests
    literals     inputs for the precompiled contracts within the sources of unit tests
    contracts    vectors for the precompiled contracts, which take the specification longest

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. The fork is Osaka, or Amsterdam with --amsterdam. The answer in a line is always that of the specification.
Where a client says what it wants under the same rules, that is compared with the specification, and each difference is
shown. Many of the clients' values are for older forks: for those only the input is of use.
"""

import argparse
import json
import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from multiprocessing import Pool
from pathlib import Path

CLIENTS = [
    "geth", "erigon", "besu", "nethermind", "evmone", "revm", "ethrex", "nimbus", "ethereumjs", "pyevm", "monad",
    "goevmlab", "legacytests", "ckzg", "wycheproof",
]
KINDS = ["words", "tests", "transitions", "opcodes", "sources", "literals", "contracts"]
# What the specification says of each input of a contract so far
ANSWERS = {}
# How many differences are shown for each file
SHOWN = 10


def deep(work, task):
    """Runs a function in a thread with room for 1024 calls within each other."""
    with ThreadPoolExecutor(1) as thread:
        return thread.submit(work, task).result()


def write(out, name, texts):
    (out / name).write_text("".join(texts))


def contracts(pool, out, client, folder):
    import vectors

    yield from inputs(pool, out, client, "contracts", vectors.vectors, folder)


def literals(pool, out, client, folder):
    import vectors

    yield from inputs(pool, out, client, "literals", vectors.literals, folder)


def inputs(pool, out, client, kind, read, folder):
    import vectors

    skipped = Counter()
    found = list(read(client, folder, skipped))
    if not found:
        return
    # Many clients have the same vectors, and some take the specification seconds.
    new = list({(it.address, it.data): None for it in found if (it.address, it.data) not in ANSWERS})
    ANSWERS.update(zip(new, pool.imap(vectors.judge, new), strict=True))
    texts, wrong, gases, by_client = [], [], [], 0
    for vector in found:
        text, *answer = ANSWERS[vector.address, vector.data]
        is_same, its_gas = vectors.compare(vector, *answer)
        texts.append(text)
        if its_gas is not None:
            gases.append((vector.file, its_gas))
        by_client += bool(is_same)
        if is_same is False:
            wrong.append(f"{vector.file}: {vector.name}")
    # What is before the last dot but one says which program reads the file.
    file = f"{client}.contracts.txt" if kind == "contracts" else f"{client}-{kind}.contracts.txt"
    write(out, file, texts)
    yield {
        "kind": kind, "file": file, "by_client": by_client,
        "found": len(found) + sum(skipped.values()), "by_spec": len(found) - by_client,
        "skipped": skipped, "wrong": wrong, "new": len(new),
    }
    for file, seen in vectors.count_gas(gases).items():
        if seen[False]:
            print(f"  {client} {file}: {seen[True]} with the gas of this fork, {seen[False]} with another")


def words(pool, out, client, folder):
    import vectors

    found = list(vectors.words(client, folder))
    if not found:
        return
    write(out, f"{client}.words.txt", [vectors.word_line(*it) for it in found])
    its = {"found": len(found), "by_client": len(found), "by_spec": 0, "skipped": {}, "wrong": []}
    yield {"kind": "words", "file": f"{client}.words.txt", **its}
    tasks = [(client, i, *it) for i, it in enumerate(found)]
    texts, wrong = [], []
    for task, (text, is_same) in zip(tasks, pool.imap(vectors.run_word, tasks, 32), strict=True):
        texts.append(text)
        if not is_same:
            wrong.append(f"{task[2]} {task[3]}")
    write(out, f"{client}-words.official.txt", texts)
    its |= {"by_client": len(found) - len(wrong), "by_spec": len(wrong), "wrong": wrong}
    yield {"kind": "words as contracts", "file": f"{client}-words.official.txt", **its}


def tests(pool, out, client, folder):
    import tests as its

    if client not in ("wycheproof", "ckzg"):
        yield from convert(pool, out, client, "tests", its.folders(folder))


def transitions(pool, out, client, folder):
    import tests as its

    if client == "evmone":
        files = its.sources(folder, "test/unittests/state_transition_*_test.cpp")
        yield from convert(pool, out, client, "transitions", files)


def opcodes(pool, out, client, folder):
    import tests as its

    if client == "nimbus":
        yield from convert(pool, out, client, "opcodes", its.sources(folder, "tests/test_op_*.nim"))


def convert(pool, out, client, kind, files):
    import tests as its

    skipped, wrong, texts, seen, results = Counter(), [], [], set(), Counter()
    for found, some in pool.imap(partial(deep, its.convert), files):
        results += some
        for name, line, reason in found:
            if line is None:
                skipped[reason[:150]] += 1
                continue
            text, key, its_wrong, is_judged = line
            if key in seen:
                skipped["the same case again"] += 1
                continue
            seen.add(key)
            texts.append((text, is_judged and not its_wrong))
            if its_wrong:
                wrong.append(f"{name}: {', '.join(its_wrong)}")
    if not texts and not skipped:
        return
    write(out, f"{client}-{kind}.official.txt", [line for its, _ in texts for line in its])
    print(f"  {client}: {dict(results)}")
    by_client = sum(is_judged for _, is_judged in texts)
    yield {
        "kind": kind, "file": f"{client}-{kind}.official.txt", "found": len(texts) + sum(skipped.values()),
        "by_client": by_client, "by_spec": len(texts) - by_client, "skipped": skipped, "wrong": wrong,
    }


def sources(pool, out, client, folder):
    import sources as its

    if client not in its.WHERE:
        return
    tasks, skipped, known, all_found, all_named, all_missed = [], Counter(), set(), 0, 0, 0
    for name, found, named, missed in pool.imap(its.read_file, its.programs(folder, client)):
        all_named += named
        all_missed += len(missed)
        for i, (test, code) in enumerate(found):
            all_found += 1
            if code in known:
                skipped["the same contract again"] += 1
                continue
            known.add(code)
            others = [other for its_test, other in found if its_test == test and other != code]
            tasks.append((f"{client}/{name}/{test}/{i}", code, others[:6]))
    if not tasks:
        return
    texts, seen = [], Counter()
    for text, some in pool.imap(partial(deep, its.run_program), tasks):
        texts.append(text)
        seen += some
    write(out, f"{client}-sources.official.txt", texts)
    print(f"  {client}: {all_named - all_missed} of {all_named} opcodes that the sources name are in these contracts, "
          f"runs: {dict(seen)}")
    yield {
        "kind": "sources", "file": f"{client}-sources.official.txt", "found": all_found, "by_client": 0,
        "by_spec": len(tasks), "skipped": skipped, "wrong": [],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--amsterdam", action="store_true")
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    parser.add_argument("--only", help="just this client")
    parser.add_argument("out", type=Path)
    parser.add_argument("clients", type=Path)
    parser.add_argument("kinds", nargs="*", default=KINDS)
    options = parser.parse_args()
    if options.amsterdam:
        # `lines.py` reads this, also in the other processes.
        os.environ["EVM_FORK"] = "amsterdam"
    options.out.mkdir(parents=True, exist_ok=True)
    rows = []
    with Pool(options.jobs) as pool:
        for kind in options.kinds:
            for client in CLIENTS:
                folder = options.clients / client
                if not folder.is_dir() or options.only not in (None, client):
                    continue
                for row in globals()[kind](pool, options.out, client, folder):
                    rows.append({"client": client, **row})
                    print(f"{client} {row['kind']}: {row['found']} found, the client's answer is that of the "
                          f"specification for {row['by_client']}, {sum(row['skipped'].values())} left out", flush=True)
                    for reason, n in sorted(row["skipped"].items(), key=lambda it: -it[1]):
                        print(f"  {n:6} left out: {reason}")
                    if row["wrong"]:
                        print(f"  {len(row['wrong'])} with another answer than the specification:")
                    for what in row["wrong"][:SHOWN]:
                        print(f"    {what[:200]}")
    old = options.out / "counts.json"
    kept = [it for it in json.loads(old.read_text()) if it["file"] not in {row["file"] for row in rows}] if (
        old.exists()
    ) else []
    old.write_text(json.dumps(kept + rows, indent=1))


if __name__ == "__main__":
    sys.setrecursionlimit(50_000)
    threading.stack_size(512 * 2**20)
    main()
