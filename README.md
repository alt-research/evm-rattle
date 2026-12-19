# evm-rattle

The Ethereum Virtual Machine, written in [Rattle](https://github.com/anthropics/rattle) and proved against a
specification that follows Ethereum's
[execution-specs](https://github.com/ethereum/execution-specs) for the Osaka fork.

Work in progress: it can't run a contract yet. These parts are written and proved:

| Crate | What it is |
|---|---|
| [`word/`](word) | 256-bit words and their arithmetic |
| [`code/`](code) | A contract's code and its jump destinations |
| [`memory/`](memory) | A frame's memory and gas |
| [`tables/`](tables) | Hash tables that a clause sees as functions |
| [`keccak/`](keccak) | Keccak-256 |
| [`world/`](world) | Accounts, storage, logs and refunds, with checkpoints to return to |
| [`evm/`](evm) | The stack, and the opcodes that concern only their own frame |

## License

Copyright (C) 2026 the evm-rattle authors. This is free software under the
[GNU General Public License, version 3](LICENSE), and comes with no warranty.
