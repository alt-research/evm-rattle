"""Runs what `make.py` has written, and prints a table.

    python run.py [--spoil N] [--bin FOLDER] OUT..

FOLDER is where Bazel puts the programs, `bazel-bin/tests` if it isn't given. With --spoil, N answers in each file are
changed on purpose first, in a copy, and the run has to find exactly those. It ends with status 1 if anything isn't as
it should be.
"""

import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# The totals that each program prints
TOTALS = {
    "contracts": r"^0x\w+: (?P<all>\d+) cases, (?P<wrong>\d+) differ",
    "words": r"^(?P<all>\d+) cases, (?P<wrong>\d+) wrong",
    "official": r"^(?P<right>\d+) passed, (?P<wrong>\d+) failed",
}
# No file may take longer, in seconds
LONGEST = 1800


def run(folder, path):
    """How many cases there are, how many are wrong, the names of those if the program says them, and what went wrong
    with the program itself"""
    program = path.name.split(".")[-2]
    if not path.stat().st_size:
        # A client whose cases were all left out
        return 0, 0, [], "", ""
    more = ["--all"] if program == "official" else []
    try:
        its = subprocess.run([folder / program / program, *more, path], capture_output=True, text=True, timeout=LONGEST)
    except subprocess.TimeoutExpired:
        return 0, 0, [], f"it takes longer than {LONGEST} s", ""
    count = wrong = 0
    for found in re.finditer(TOTALS[program], its.stdout, re.M):
        wrong += int(found["wrong"])
        count += int(found["all"]) if "all" in found.groupdict() else int(found["right"]) + int(found["wrong"])
    names = [line for line in its.stdout.splitlines()[:-1] if not line.startswith(" ")] if more else []
    expected = sum(1 for line in path.open() if line.strip())
    trouble = ""
    if count != expected:
        trouble = f"{expected} lines but {count} cases: {its.stderr[-300:]}"
    elif its.returncode != (1 if wrong else 0):
        trouble = f"status {its.returncode}: {its.stderr[-300:]}"
    return count, wrong, names, trouble, its.stdout


def other(text):
    """A hexadecimal number with its last bit changed"""
    return f"{int(text, 16) ^ 1:x}"


def add_one(accounts, rng):
    """One more digit for the nonce or the balance of an account"""
    accounts = accounts.split(";")
    i = rng.randrange(len(accounts))
    its = accounts[i].split(":")
    its[1 + rng.randrange(2)] += "1"
    accounts[i] = ":".join(its)
    return ";".join(accounts)


def spoil(program, line, rng):
    """A line with another answer"""
    if program == "contracts":
        address, gas, data, wanted = line.split(" ", 3)
        if wanted == "fails":
            return f"{address} {gas} {data} {gas} -"
        left, output = wanted.split(" ")
        longer = "00" if output == "-" else output + "00"
        changed = rng.choice([f"{other(left)} {output}", f"{left} {longer}", "fails"])
        return f"{address} {gas} {data} {changed}"
    if program == "words":
        *its, result = line.split(" ")
        return " ".join([*its, other(result)])
    fields = line.split(" ")
    if fields[0] in ("@", ">"):
        # Whether the block is valid, and its hash
        its = fields[2 if fields[0] == ">" else 5]
        others = ["valid:" + "0" * 64] if its == "invalid" else ["invalid", "valid:" + other(its[6:]).zfill(64)]
        fields[2 if fields[0] == ">" else 5] = rng.choice(others)
        return " ".join(fields)
    if fields[0] == "=":
        if fields[6] == "invalid" or rng.randrange(2):
            # The root of the state, or in a block that isn't valid one where there should be none
            fields[8] = fields[8][:-1] + ("0" if fields[8][-1:] != "0" else "1")
            fields[6] = "-" if fields[6] == "invalid" else fields[6]
        else:
            fields[-2] = add_one(fields[-2], rng)
        return " ".join(fields)
    kind = rng.randrange(3)
    if kind == 0 and fields[7] != "invalid":
        how, gas, output = fields[7].split(":")
        fields[7] = rng.choice([f"{how}:{other(gas.split(',')[0])}{gas[len(gas.split(',')[0]) :]}:{output}",
                                f"{'ok' if how == 'fails' else 'fails'}:{gas}:{output}"])
    elif kind == 1:
        fields[10] = add_one(fields[10], rng)
    else:
        fields[8] = "1:2:-" if fields[8] == "-" else fields[8] + "00"
    return " ".join(fields)


def check(folder, path, count, seed):
    """Whether exactly the answers that were changed are wrong, besides those that were before"""
    rng, program = random.Random(seed), path.name.split(".")[-2]
    texts = path.read_text().splitlines()
    if not texts:
        return True
    _, before, failed, trouble, _ = run(folder, path)
    named = [i for i, line in enumerate(texts) if line.split(" ")[-1] in failed]
    free = sorted(set(range(len(texts))) - set(named))
    chosen = sorted(rng.sample(free, min(count, len(free))))
    for i in chosen:
        texts[i] = spoil(program, texts[i], rng)
    with tempfile.TemporaryDirectory() as place:
        copy = Path(place) / path.name
        copy.write_text("\n".join(texts) + "\n")
        _, wrong, names, more, _ = run(folder, copy)
    wanted = sorted([texts[i].split(" ")[-1] for i in chosen] + failed)
    is_right = wrong == len(chosen) + before and not trouble + more
    is_right &= program != "official" or sorted(names) == wanted
    print(f"{path.name}: {before} wrong before, {len(chosen)} answers changed, {wrong} wrong then"
          f"{'' if is_right else '  <-- NOT AS IT SHOULD BE'} {trouble + more}")
    return is_right


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spoil", type=int, metavar="N")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--bin", type=Path, default=Path(__file__).resolve().parents[2] / "bazel-bin/tests")
    parser.add_argument("out", type=Path, nargs="+")
    options = parser.parse_args()
    is_right, sums = True, [0] * 6
    shown = "{:12} {:20} {:>8} {:>8} {:>8} {:>8} {:>8} {:>7}"
    for out in options.out:
        rows = json.loads((out / "counts.json").read_text())
        if options.spoil:
            for row in rows:
                is_right &= check(options.bin, out / row["file"], options.spoil, options.seed)
            continue
        print(f"\n{out.name}")
        print(shown.format("client", "kind", "found", "left out", "cases", "agree", "passed", "failed"))
        for row in rows:
            count, wrong, _, trouble, text = run(options.bin, out / row["file"])
            its = [row["found"], sum(row["skipped"].values()), count, row["by_client"], count - wrong, wrong]
            sums = [a + b for a, b in zip(sums, its, strict=True)]
            print(shown.format(row["client"], row["kind"], *its), flush=True)
            if wrong or trouble:
                is_right = False
                print(f"  {trouble}\n" + "\n".join("  " + it[:300] for it in text.splitlines()[:40]))
    if not options.spoil:
        print(shown.format("all", "", *sums))
    print("All is as it should be" if is_right else "NOT ALL IS AS IT SHOULD BE")
    sys.exit(0 if is_right else 1)


if __name__ == "__main__":
    main()
