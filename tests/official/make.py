"""Writes transactions and blocks for `official`, and what Ethereum's own specification says that they do. For the
format see `lines.py`.

    python make.py [--amsterdam] OUT FIXTURES [FILTER]
    python make.py [--amsterdam] --random OUT COUNT SEED
    python make.py [--amsterdam] --random-blocks OUT COUNT SEED
    python make.py [--amsterdam] --bytes OUT FIXTURES [FILTER]
    python make.py [--amsterdam] --mutated COUNT OUT FIXTURES [FILTER]

The first takes Ethereum's official tests for the Osaka fork, and the blockchain tests for BPO1 and BPO2, which have
room for more blobs, and for the changes between these forks. With --amsterdam, all is for the Amsterdam fork instead.
FIXTURES is the folder `state_tests` or `blockchain_tests` (or one within them) of `fixtures.tar.gz`, release
tests@v21.0.3 (20 November 2026), of https://github.com/ethereum/execution-specs/releases/tag/tests%40v21.0.3. The
file's SHA-256 is 46bd48fb71a23da084218fe856fe442ab0c8d00c85c1c1aead0d2a965804fd24. Only the tests with FILTER in their
names are taken, if it is given. The second invents COUNT blocks and runs their transactions one by one. The third
invents COUNT whole blocks, with withdrawals and with the system contracts. The fourth takes each block of the
blockchain tests as it is sent, valid or not, and says whether the specification takes these bytes for a valid block,
and which hash its header has. The fifth takes each of these blocks also COUNT times with one bit changed. The lines
go into the folder OUT, spread over as many files as there are cores: 00.txt, 01.txt and so on. Files with such names
that are there already are deleted.

All run https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. It sees nothing but what a line says. For the official tests its answer is compared with the fixture: so the
lines hold all that matters. The answer in a line is always that of the specification. It has also the gas used, the
output, the logs (a fixture has only their hash), and the accounts and slots that were touched and that the fixture
doesn't list, since they are empty.

The specification checks the encoding, the header, the signatures and the roots of an official block, and takes the
deposits from the logs. Blocks that it refuses for one of these reasons are left out, and counted. So are state tests
whose signature is wrong. No official test creates a contract where there is storage but no code and no nonce:
https://github.com/ethereum/execution-specs/pull/3508 lets it succeed and deletes the storage, and its tests are
switched off. The random blocks do it.
"""

import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

# How many fixtures that differ are shown
SHOWN = 40


def deep(work):
    """Runs a function in a thread with room for 1024 calls within each other."""
    with ThreadPoolExecutor(1) as thread:
        return thread.submit(work).result()


def official_part(task):
    import fixtures

    return deep(lambda: fixtures.convert_file(task))


def random_part(task):
    import invent
    import whole

    of, *block_range = task
    return deep(lambda: (whole if of == "blocks" else invent).blocks(*block_range))


def write(out, texts):
    """Spreads texts of whole lines over as many files as there are cores."""
    files = os.cpu_count() or 1
    out.mkdir(parents=True, exist_ok=True)
    # Only what this has written before: OUT may be a folder with other texts in it.
    for old in out.glob("*.txt"):
        if old.stem.isdecimal():
            old.unlink()
    for i in range(files):
        (out / f"{i:02}.txt").write_text("".join(texts[i::files]))
    return files


def official(out, fixtures, only="", as_bytes=False):
    tasks = []
    for path in sorted(Path(fixtures).glob("**/*.json"), key=lambda path: -path.stat().st_size):
        parts = 16 if path.stat().st_size > 4_000_000 else 1
        tasks += [(path, only, part, parts, as_bytes) for part in range(parts)]
    with Pool() as pool:
        found = pool.imap_unordered(official_part, tasks)
        cases = sorted(case for some in found for case in some)
    texts = [text + "\n" for _, line, _, _ in cases if line for text in line.split("\n")]
    print(f"{len(texts)} cases in {write(out, texts)} files")
    reasons = Counter((line is None, reason) for _, line, _, reason in cases if reason)
    for (is_left_out, reason), n in sorted(reasons.items(), key=lambda it: (it[0][0], -it[1])):
        print(f"{n:6} {'left out' if is_left_out else 'refused'}: {reason}")
    wrong = [(name, what) for name, _, what, _ in cases if what]
    for name, what in wrong[:SHOWN]:
        print(f"{name}: {', '.join(what)}")
    print(f"The specification differs from {len(wrong)} fixtures")
    if wrong:
        sys.exit(1)


def invented(of, out, count, seed):
    parts = [(of, seed, first, min(first + 100, count)) for first in range(0, count, 100)]
    texts, seen = [], Counter()
    with Pool() as pool:
        for some, counts in pool.imap(random_part, parts):
            texts += some
            seen += counts
    files = write(out, texts)
    print(f"{count} blocks with {seen['transactions']} transactions in {files} files. Share of the {of}, in percent:")
    total = seen[of]
    del seen["transactions"], seen["blocks"]
    for what, n in sorted(seen.items()):
        print(f"  {100 * n / total:7.3f}  {what} ({n})")


if __name__ == "__main__":
    sys.setrecursionlimit(50_000)
    threading.stack_size(512 * 2**20)
    arguments = sys.argv[1:]
    if arguments[0] == "--amsterdam":
        # `lines.py` reads this, also in the other processes.
        os.environ["EVM_FORK"] = arguments.pop(0)[2:]
    if arguments[0] in ("--random", "--random-blocks"):
        of = "transactions" if arguments[0] == "--random" else "blocks"
        invented(of, Path(arguments[1]), int(arguments[2]), int(arguments[3]))
    elif arguments[0] == "--bytes":
        official(Path(arguments[1]), arguments[2], *arguments[3:4], as_bytes=True)
    elif arguments[0] == "--mutated":
        # `fixtures.py` reads this, also in the other processes.
        os.environ["EVM_MUTATED"] = arguments[1]
        official(Path(arguments[2]), arguments[3], *arguments[4:5], as_bytes=True)
    else:
        official(Path(arguments[0]), *arguments[1:])
