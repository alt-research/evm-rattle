"""Writes whole blocks in which each legacy transaction is a string of bytes and not a list, for `tests/official`.

    python strings.py [--amsterdam] OUT FIXTURES [FILES]

EIP-2718 has no such block: a string starts with a type, which is 0x7f at most, and a legacy transaction starts with
0xc0 or more. A client that opens the string all the same takes its first byte for the type of the receipt, or doesn't,
and so it accepts other blocks than the others do.

FIXTURES is a folder of the official blockchain tests, of which FILES files are read, or all. For each valid block with
a legacy transaction there are three lines: the block as it is, the one with strings under the same header, and that
one under a header whose root of the receipts has the first byte of each string in front of its receipt. The first is
valid and the other two aren't.

It runs https://github.com/ethereum/execution-specs, whose `src` folder has to be on PYTHONPATH, with its dependencies
installed. For Osaka it refuses the strings. For Amsterdam it takes a string that starts with 0xc0 or more for a legacy
transaction, whose receipt has no type: so it accepts the second line's block. The hash of a header doesn't tell the
two apart, and other clients refuse the strings. Here that line is `invalid`, and the script counts how many of these
blocks execution-specs accepts.
"""

import json
import os
import sys
import threading
from collections import Counter
from pathlib import Path

if sys.argv[1] == "--amsterdam":
    # `lines.py` reads this.
    os.environ["EVM_FORK"] = sys.argv.pop(1)[2:]
sys.path.insert(0, str(Path(__file__).parent.parent / "official"))

import fixtures  # noqa: E402
import lines  # noqa: E402
from ethereum.exceptions import InvalidBlock  # noqa: E402
from ethereum_rlp import rlp  # noqa: E402
from ethereum_types.numeric import U64  # noqa: E402


def is_legacy(item):
    return isinstance(item, list)


def receipts_root(spec, chain, encoded):
    """The root of this block's receipts if each has the first byte of its transaction in front"""
    its, roots = spec.fork, []
    make_receipt, root = its.make_receipt, its.root

    def make(tx, *rest):
        receipt = make_receipt(tx, *rest)
        return receipt if isinstance(receipt, bytes) else rlp.encode(tx)[:1] + rlp.encode(receipt)

    def keep(trie):
        roots.append(root(trie))
        return roots[-1]

    # A deposit is read from a receipt, which can't be read here. None of the blocks that stay has one.
    parse, its.parse_deposit_requests = its.parse_deposit_requests, lambda output: b""
    its.make_receipt, its.root = make, keep
    try:
        with lines.unchanged():
            its.state_transition(chain, rlp.decode_to(spec.Block, encoded))
    except InvalidBlock:
        pass
    finally:
        its.make_receipt, its.root, its.parse_deposit_requests = make_receipt, root, parse
    # The transactions, the receipts and the withdrawals, in this order
    return bytes(roots[1]) if len(roots) > 1 else None


def blocks(test, name, seen):
    """The lines of a test"""
    (name_of_fork,) = fixtures.NETWORKS[test["network"]]
    spec = fixtures.specification(name_of_fork)
    genesis = rlp.decode_to(spec.Block, bytes.fromhex(test["genesisRLP"][2:]))
    its_id = U64(fixtures.number(test["config"]["chainid"]))

    def chain_of(blocks, accounts):
        return fixtures.fork.BlockChain(blocks=blocks, state=fixtures.trie(accounts), chain_id=its_id)

    chain = chain_of([genesis], fixtures.accounts(test["pre"]))
    is_amsterdam = name_of_fork == "amsterdam"
    rules = f"{'a' if is_amsterdam else 'o'}:{fixtures.SCHEDULES[name_of_fork]}:{int(its_id):x}:{int(is_amsterdam)}"
    for i, item in enumerate(test["blocks"]):
        if "expectException" in item:
            return
        encoded = bytes.fromhex(item["rlp"][2:])
        header, sent, *others = rlp.decode(encoded)
        held, parent = fixtures.read(chain.state), chain.blocks[-1].header
        if any(map(is_legacy, sent)):
            hashes = fixtures.fork.get_last_256_block_hashes(chain)[-(int(parent.number) + 1) :]
            first = int(parent.number) + 1 - len(hashes)
            given = ",".join(f"{first + n:x}={fixtures.whole(it):x}" for n, it in enumerate(hashes))
            start = ["@", rules, rlp.encode(parent).hex(), given or "-"]
            strings = [rlp.encode(it) if is_legacy(it) else it for it in sent]
            cases = [("list", [header, sent, *others]), ("string", [header, strings, *others])]
            root = receipts_root(spec, chain_of(list(chain.blocks), held), encoded)
            if root:
                cases.append(("receipt", [[*header[:5], root, *header[6:]], strings, *others]))
            for what, block in cases:
                data = rlp.encode(block)
                valid, _ = fixtures.judge(spec, chain_of(list(chain.blocks), held), data)
                seen[f"{what}: execution-specs says {valid.split(':')[0]}"] += 1
                wanted = valid if what == "list" else "invalid"
                name_of_case = f"{name.replace(' ', '_')}#{i}~{what}"
                yield " ".join([*start, data.hex(), wanted, lines.show_accounts(held), name_of_case])
        fixtures.judge(spec, chain, encoded)


def main():
    out, folder = sys.argv[1], Path(sys.argv[2])
    files = [path for path in sorted(folder.rglob("*.json")) if ".meta" not in path.parts]
    files = files[: int(sys.argv[3])] if len(sys.argv) > 3 else files
    seen = Counter()
    with open(out, "w") as file:
        for path in files:
            for name, test in json.loads(path.read_text()).items():
                if len(fixtures.NETWORKS.get(test.get("network"), ())) == 1:
                    for line in blocks(test, name, seen):
                        print(line, file=file)
    for what, n in sorted(seen.items()):
        print(f"{n:6} {what}")


if __name__ == "__main__":
    sys.setrecursionlimit(50_000)
    threading.stack_size(512 * 2**20)
    work = threading.Thread(target=main)
    work.start()
    work.join()
