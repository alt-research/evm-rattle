# State tests from the command line

`evm.py statetest` runs Ethereum's state tests with the EVM here. It takes the options of `evm statetest` of geth and
`ethereum-spec-evm statetest` of execution-specs, and answers in the same form, so that tools made for those can drive
it. With `--json`, it also shows each step.

## Running it

You need Python 3.11 and execution-specs, set up as [CONTRIBUTING.md](../../CONTRIBUTING.md#testing) says. Then build
the program:

```sh
bazel build //tests/statetest
export PYTHONPATH=$(realpath ../execution-specs/src)
```

For a file of state tests:

```sh
tests/statetest/evm.py statetest FILE
tests/statetest/evm.py statetest --json FILE        # with each step
tests/statetest/evm.py -v                           # evm version 0.1 (evm-rattle)
```

Without FILE, it reads the names of files from standard input, one per line. It answers each before it reads the next,
so a tool can keep it running:

```sh
find fixtures/state_tests -name '*.json' | tests/statetest/evm.py statetest
```

The fork is Osaka. With `EVM_FORK=amsterdam` in the environment it is Amsterdam. Tests for other forks are left out.

Some tools want a program with the name `evm`. A link does: `ln -s $PWD/tests/statetest/evm.py ~/bin/evm`.

## What it prints

On standard error, for each test, the steps if you asked for them, how the message ended, and the state's root:

```json
{"pc":0,"op":96,"gas":"0xffadf8","stack":[],"depth":1}
{"pc":2,"op":96,"gas":"0xffadf5","stack":["0x1"],"depth":1}
{"pc":4,"op":85,"gas":"0xffadf2","stack":["0x1","0x0"],"depth":1}
{"pc":5,"op":0,"gas":"0xff579e","stack":[],"depth":1}
{"output":"","gasUsed":"0x565a"}
{"stateRoot": "0x6b4267d9ce94c1314036f184414bb7e814651dc524bd20520f7dc41bb22de73e"}
```

On standard output, for each file, a list. A test that doesn't pass also has an `error`:

```json
[
    {
        "name": "tests/osaka/eip7825_transaction_gas_limit_cap/test_eip_mainnet.py::test_tx_gas_limit_cap_at_maximum",
        "pass": true,
        "fork": "Osaka",
        "stateRoot": "0x6b4267d9ce94c1314036f184414bb7e814651dc524bd20520f7dc41bb22de73e"
    }
]
```

`pass` compares only the root. [`tests/official`](../official) compares the logs, the gas and the output too.

The steps follow [EIP-3155](https://eips.ethereum.org/EIPS/eip-3155), and are the same as those of execution-specs:

- A line says how things are before the opcode runs. So `gas` is what is left before the opcode takes its share, and an
  opcode that fails has a line too. So has a byte that is no opcode.
- The first frame has depth 1. The top of the stack comes last.
- Code that comes to its end has a last line with opcode 0, as if a `STOP` was there. An account without code has none.
- Precompiled contracts have no steps, and an invalid transaction has none either.
- `gasUsed` is the message's gas, without what the transaction cost before it. `error` is there if the message failed,
  and doesn't say why: to the proofs here, all errors are one.

The lines leave out the gas that each opcode costs, the refund, the size of the memory, what the memory holds and what
the last call gave back. `--nomemory` and `--noreturndata` are accepted, and change nothing.

## Comparing the steps with execution-specs

`compare.py` runs each test here and in execution-specs, at the same time. In each step, it compares the depth, the
place in the code, the opcode, the gas and the top six words of the stack:

```sh
python3 tests/statetest/compare.py fixtures/state_tests                    # all files
python3 tests/statetest/compare.py fixtures/state_tests 500 7              # COUNT files, chosen by SEED
python3 tests/statetest/compare.py FILE --only TEXT                        # the tests with TEXT in their names
EVM_FORK=amsterdam python3 tests/statetest/compare.py fixtures/state_tests
```

Of each test that differs it names the first step that does, with the step before. When we let a call with ether lend
2,301 gas instead of 2,300, in the specification and the code, it said:

```text
..::SuicidesAndInternalCallSuicidesSuccess[fork_Osaka-state_test-d0]: step 9 differs
    both before:   depth 1, pc 15, op 0xf1 (CALL), gas 0x1f738, stack [0x0 0x0 0x0 0x1 0x0 0x55f0]
    specification: depth 2, pc 0, op 0x60 (PUSH1), gas 0x5eec, stack []
    here:          depth 2, pc 0, op 0x60 (PUSH1), gas 0x5eed, stack []
```

With the official tests of release `tests@v21.0.3` of execution-specs:

| Fork | Tests | Steps | Differ | Another root than the test wants |
|---|---|---|---|---|
| Osaka | 14,664 | 12,670,982 | 0 | 0 |
| Amsterdam | 16,907 | 13,712,829 | 0 | 0 |

## Fuzzing against other clients

[goevmlab](https://github.com/holiman/goevmlab) makes random state tests, and lets several clients run each of them.
It stops at the first step in which two of them differ, and shows it. To goevmlab, `evm.py` is one more
`ethereum-spec-evm`:

```sh
generic-fuzzer --fork Osaka --outdir /tmp/fuzz --geth GETHS_EVM --revme REVME --eelsbatch $PWD/tests/statetest/evm.py
```

For Amsterdam, set `EVM_FORK=amsterdam` and give `--fork Amsterdam`.

The last run used the clients of the image `holiman/omnifuzz`, with digest
`sha256:d3ca6080fb06775091d1fe3c77417e9daa698be06d5166bdcbbc427c5cc21d77`, for half an hour for each fork:

| Fork | Together with | Tests | Differences |
|---|---|---|---|
| Osaka | geth, revm, evmone, Nethermind, Besu, Erigon | 75,753 | 0 |
| Amsterdam | geth, revm, Nethermind, Besu, Erigon | 71,240 | 0 |

The evmone of that image follows older rules of Amsterdam. To see that the fuzzer notices mistakes, a call with ether
lent one gas too much, in the specification and in the code. It stopped within seconds, at the step after a `CALL`.

## What it doesn't do

- The signatures of transactions are checked by execution-specs, and only if the test has the transaction's bytes
  (`txbytes`). Otherwise `sender` says who sent it.
- The state's root comes from execution-specs too, from the accounts and slots that the EVM here leaves. An account that
  is empty has no place in it, as [EIP-7523](https://eips.ethereum.org/EIPS/eip-7523) says.
- Nothing proves that a line says what the machine holds. The loop that asks for the lines is the proved one, though:
  [`Watch`](../../evm/src/watch.rt) lets a program see each opcode, and the result is proved whoever watches.
