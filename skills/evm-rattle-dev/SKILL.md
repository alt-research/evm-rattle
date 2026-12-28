---
name: evm-rattle-dev
description: Work on the evm-rattle repository itself - add or change an opcode, a gas rule or a part of the world, write its specification from Ethereum's execution-specs, prove it in Rattle, and compare it with execution-specs on random contracts. Use it when changing code, specs or proofs of evm-rattle, or when reviewing such a change.
---

# Working on evm-rattle

`CONTRIBUTING.md` has the rules and the setup, and `SOUNDNESS.md` says what is claimed. This
page is the order of work. For Rattle and AnTT themselves, use the `rattle` and `antt` skills
that come with Rattle.

## Where things are

| You change | Specification | Code | Proofs |
|---|---|---|---|
| 256-bit arithmetic | `word/specs/Lib.antt` | `word/src` | `word/proofs`, `word/specs/Lemmas` |
| Memory and gas | `memory/specs/Lib.antt` | `memory/src` | `memory/proofs` |
| Accounts, storage, logs, refunds | `world/specs/Lib.antt` | `world/src` | `world/proofs`, `tables/proofs` |
| An opcode that only needs the frame | `evm/specs/Opcodes.antt` | `evm/src/{arithmetic,control,copying}.rt` | `evm/proofs` |
| An opcode that needs the world | `evm/specs/Shared.antt` | `evm/src/{storage,accounts}.rt` | `evm/proofs` |
| Which byte is which opcode | `evm/specs/Running.antt` | `evm/src/running.rt` | None needed |
| What a call or creation costs, and the frame that it starts | `evm/specs/Calls.antt` | `evm/src/calls.rt` | `evm/proofs/Calls.antt` |
| Blocks of opcodes, which contracts are compiled to | `code/specs/Plans.antt`, `evm/specs/Blocks.antt` | `code/src/plan.rt`, `evm/src/fast.rt` | `code/proofs`, `evm/proofs/Fast.antt` |
| Frames that wait, how one ends, the loop | `evm/specs/Machines.antt` | `evm/src/machine.rt` | `evm/proofs/Machine.antt` |
| Precompiled contracts: prices, and what they answer | `precompiles/specs`, and the specs of `sha256`, `ripemd160`, `blake2` and `modexp` | `precompiles/src` | `precompiles/proofs` |
| Which transactions are valid, what they cost, and what comes before and after their message | `transactions/specs/Lib.antt` | `transactions/src` | `transactions/proofs` |

## The order of work

1. **Read execution-specs first**, in `src/ethereum/forks/osaka` and `forks/amsterdam` at the
   commit that `SOUNDNESS.md` names, and the EIP. Not our code, and not another EVM. A number
   that depends on the fork goes into `evm/specs/Forks.antt` and `evm/src/fork.rt`.
2. **Write the specification** as a plain function, with a comment `-- EELS: name. EIP-n`.
   An opcode takes the frame (and the world) and gives an `Option`: `none` is any error. Use
   `pop`, `push`, `pay`, `reach` and `then` like the functions around it.
3. **Write the code**, with `ensures { specs.after result self.new ≡ specs.op.NAME self.old }`.
   If it changes the world, check everything that can fail first, so that the clause
   `kept { result ≡ None → world.new ≡ world.old }` holds.
4. **Prove it.** Run `bazel run //evm:evm.dev -- --only PREFIX` after each edit, with the
   prefix of a goal, such as `storage-impl-Frame-load_slot`. Most opcodes need no proof by hand.
5. **Add the byte** to both tables, in `evm/specs/Running.antt` and `evm/src/running.rt`.
6. **Compare with execution-specs.** Let `tests/frames/make.py` use the opcode often, with
   operands that reach each branch. It prints the opcodes that never ran, and how many calls and
   creations ended well. If most fail, the contracts are too wild to test much.
7. **Break it on purpose**, in the code only: another cost, a missing check. The build has to
   refuse it. If it doesn't, the contract is too weak.

## When the comparison finds a difference

`frames` prints the accounts, the message and both results. The proof holds, so the mistake is in our
specification, in `make.py`, or in how `main.rs` sets up the world. Read the specification beside
execution-specs again. Fix the specification first, see the proof fail, and then fix the code.

A difference only in gas points to a cost: look at which opcodes the contract has in common
with the others that differ.

If a state test fails, `tests/statetest/compare.py` names the first step that differs from
execution-specs, with both sides. For blocks of a live chain, `tests/official/node.py` takes them from
a node that you can ask. For random state tests against other clients, see `tests/statetest/README.md`.

## Traps

- `.dev` gives no verdict. Only `bazel build //...` with exit status 0 does.
- A clause can be true of useless code. `run` once promised only that some number of steps led
  to its result, and zero steps would have done. Ask what the laziest code could get away with.
- A planted mistake that fails because a goal's name is gone proves nothing. Look for an open
  goal that says what is wrong.
- If `grind_qf` runs out of steps, prove the specification's side as a lemma of its own, which
  doesn't mention the code, and use that in one typed step.
- A whole frame in a goal makes it slow. Put the part that needs thought into a small function
  on numbers or lists, with its own `ensures`.
- EELS charges an opcode's gas at once, and changes the sets of warm accounts before it fails.
  Neither can be seen from outside, since an error undoes everything. Say so in a comment if you
  rely on it.

## Before a pull request

- [ ] `bazel build //...` exits with 0
- [ ] `tests/frames` with a new seed and at least 10,000 messages: 0 differ
- [ ] `tests/official`: 0 failed, with the official tests, and with `--random` and `--random-blocks` of a new seed
- [ ] `tests/contracts` with a new seed, if you touched a precompiled contract: 0 differ
- [ ] The README's table and numbers, and `SOUNDNESS.md`, still say the truth
- [ ] No new `proved = False`, `unproved`, axiom or `unsafe`
