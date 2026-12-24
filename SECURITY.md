# Security

This is an experiment, not a product. It is unfinished, it has had no
independent audit, and nothing should depend on it. The README's
[security section](README.md#security) lists the known weaknesses, and
[SOUNDNESS.md](SOUNDNESS.md) says what the proofs leave open.

## Reporting a vulnerability

Please don't open a public issue. Use
[GitHub's private form](https://github.com/alt-research/evm-rattle/security/advisories/new),
and say which crate and commit you looked at, how to reproduce the problem (the
contract, its input and the gas, in hexadecimal), and what you expected instead.

Reports are handled as time allows. We fix problems on `main` only, and will
credit you in the advisory unless you would rather not be named.

## What counts

- A contract whose result here differs from Ethereum's: its gas, output, storage,
  logs, refund, or the accounts that it touches
- A contract or input that makes a program here panic, or run on after its gas is
  used up
- A contract that takes far more time than its gas should buy
- Undefined behaviour in a build that Rattle has proved
- A proof that passes although the claim beside it is false

## What doesn't

- What the README lists as missing, such as signatures of transactions and headers of blocks
- Running out of memory on a machine that is too small for the gas allowed
- Bugs in Rattle itself, which go to
  [its own repository](https://github.com/anthropics/rattle)
- Mistakes in Ethereum's rules, which go to
  [execution-specs](https://github.com/ethereum/execution-specs)
