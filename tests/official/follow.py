"""Writes a chain for `official` from its genesis and the bytes of its blocks, as a node gives them. For the format see
`lines.py`.

    python follow.py [--amsterdam] [--schedule N] OUT GENESIS BLOCKS

GENESIS is the chain's genesis file in geth's format: the chain's id is `config.chainId`, and `alloc` has the nonce, the
balance, the code and the storage of each account. BLOCKS has one block in a line, as hexadecimal bytes: first the
genesis block, then the blocks after it in their order. `debug_getRawBlock` of a node gives them. N is 0 for Osaka's
room for blobs, 1 for BPO1's and 2 for BPO2's, which is also Amsterdam's.

The first line of OUT is the first block after the genesis block, with the genesis state. Each line after it is the next
block, and has only its bytes: `official` applies it to what the block before has left. So nothing but the genesis and
the bytes is taken from the node, and each block is checked against its own header, whose state root is over the whole
state. The hash in a line is that of the header in the bytes.

It needs https://github.com/ethereum/execution-specs on PYTHONPATH, for Keccak-256 and RLP only.
"""

import argparse
import json

from ethereum.crypto.hash import keccak256
from ethereum_rlp import rlp

import lines


def number(text):
    """A number of a genesis file: decimal, or hexadecimal after 0x"""
    if isinstance(text, int):
        return text
    return int(text, 16) if text.startswith("0x") else int(text)


def accounts(alloc):
    state = {}
    for name, it in alloc.items():
        code = bytes.fromhex(it.get("code", "0x").removeprefix("0x"))
        slots = {int(key.removeprefix("0x"), 16): number(value) for key, value in it.get("storage", {}).items()}
        slots = {key: value for key, value in slots.items() if value}
        nonce, balance = number(it.get("nonce", "0x0")), number(it.get("balance", "0x0"))
        state[int(name.removeprefix("0x"), 16)] = (nonce, balance, code, slots)
    return state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--amsterdam", action="store_true")
    parser.add_argument("--schedule", type=int, default=0)
    parser.add_argument("out")
    parser.add_argument("genesis")
    parser.add_argument("blocks")
    options = parser.parse_args()
    genesis = json.load(open(options.genesis))
    blocks = [bytes.fromhex(line.strip().removeprefix("0x")) for line in open(options.blocks) if line.strip()]
    headers = [rlp.encode(rlp.decode(block)[0]) for block in blocks]
    hashes = [keccak256(header).hex() for header in headers]
    fork = "a" if options.amsterdam else "o"
    rules = f"{fork}:{options.schedule}:{number(genesis['config']['chainId']):x}:{int(options.amsterdam)}"
    before = lines.show_accounts(accounts(genesis["alloc"]))
    with open(options.out, "w") as out:
        for n in range(1, len(blocks)):
            wanted = f"valid:{hashes[n]}"
            if n == 1:
                given = f"0={int(hashes[0], 16):x}"
                shown = ["@", rules, headers[0].hex(), given, blocks[1].hex(), wanted, before, "block-1"]
            else:
                shown = [">", blocks[n].hex(), wanted, f"block-{n}"]
            out.write(" ".join(shown) + "\n")
    print(f"{len(blocks) - 1} blocks after the genesis block, which has {len(genesis['alloc'])} accounts")


if __name__ == "__main__":
    main()
