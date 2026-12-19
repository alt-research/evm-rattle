# What the proofs show

This page says what is proved here, what that rests on, and what it leaves open.
Rattle's own
[threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md)
has the details of the tools.

## What is proved

**The opcodes.** `evm/specs` has a function for each of 143 opcodes. It takes a frame
(code, input, stack, memory, gas, program counter) and a world (accounts, storage,
transient storage, warm accounts and slots, logs, refund). It gives the next ones, or
says that the frame stops with an error. For every frame, world and block, the code
gives the same. An opcode that stops with an error has left the world as it was just
before that opcode.

**The table.** Each byte runs the opcode that `evm/specs/Running.antt` lists for it. A
byte that is no opcode stops the frame.

**The loop.** When `run` returns, the contract has ended, stopped with an error, or
wants to call or create another. And there is a number of steps after which the
specification has come to the same outcome, with the same frame and the same world.
After an error, or a `REVERT`, what the earlier opcodes did to the world is still
there. Whoever called `run` has to undo it, with a checkpoint taken before.

**The parts below.** 256-bit arithmetic equals arithmetic on whole numbers modulo
2^256. Keccak-256 equals the sponge of FIPS 202 with Keccak's own padding. Memory
costs what the formula says. Going back to a checkpoint gives back exactly the
tables of that moment.

**No crash and no endless work in a step.** All functions in the crates are total: they
neither panic nor run forever. The one exception is the loop, `run`.

**No undefined behaviour in the programs.** For `examples/run`, `tests/frames` and
`tests/words`, Rattle has checked a proof about the executable itself.

Nothing here sets `proved = False`, lists modules as `unproved`, adds an axiom, uses
`unsafe` or calls foreign code.

## What is not proved

| Question | What we have instead |
|---|---|
| Does our specification say what Ethereum does? | It names the function of [execution-specs](https://github.com/ethereum/execution-specs) beside each part, and 81,000 random contracts gave the same result in both |
| Does `run` always end? | Every opcode that goes on costs gas, so it should. Nobody has written that proof yet |
| Do calls, creations, precompiled contracts and transactions work? | They are not here yet |
| Do the test programs print the right thing? | Their own code has no contracts |
| Can it run out of memory? | Gas limits what a contract can use, but nothing proves that your machine has it |
| Is it fast? | It isn't measured |

## Where the specification differs from execution-specs

Each of these is meant to make no difference that anyone can see. That is an argument
on paper, and not a proof.

- **One kind of error.** execution-specs has an exception for each reason. They all take
  the gas and undo the changes, so here they are one. So the order in which an opcode
  checks its gas, its stack and the rest doesn't matter either.
- **Gas in parts.** execution-specs adds up what an opcode costs and charges it at once.
  Here memory and the rest are charged one after the other.
- **Warm accounts and slots** are part of the world here, and of the frame there.
- **An account that isn't there** is the same as an empty one. EIP-7523 says that no
  state has empty accounts, so whoever loads one must not either.
- **The refund** counts modulo 2^64, since a single step may make it smaller. Its final
  value is never below zero.
- **The base fee for blobs** is an input. Whoever starts the EVM works it out.

execution-specs is read at commit `10b6ce9c664e44099bca63387faf88504fa68e1f`, in its
fork `osaka`.

## What the proofs rest on

- **AnTT**, the proof assistant that checks them. It is new, and no person has read its
  kernel line by line.
- **Rattle's front end**, which turns source code into the form that proofs are about. It
  isn't proved, and is known to compile some programs wrongly.
- **The definitions**: the meaning of that form, the logic, and the contracts of the
  standard library.
- **The machine model**: an x86-64-v3 processor and Linux, as Rattle models them.
- **The build**: Rattle's own executable, Bazel and its caches. We build in folders that
  keep caches from earlier builds.

We prove with Rattle's commit `3237c1496` only.

## Check it yourself

`bazel build //...` ends with exit status 0 only if every proof was accepted. Beside each
program, `NAME.verdict` is the one that was verified, and `NAME` is a copy of it. If any
axioms were used, Rattle prints them and writes them to `NAME.verdict.axioms`. There
should be none.

Then change something small, such as a gas cost in `evm/src`, and build again. It should
fail.
