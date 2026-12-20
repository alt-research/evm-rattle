# Contributing

Bug reports, fixes, new opcodes and proofs are all welcome. For a security
problem, see [SECURITY.md](SECURITY.md) instead of opening an issue.

## Setting up

You need x86-64 Linux and Rattle beside this repository, at the commit that the
[README](README.md#quick-start) names. Then:

```sh
bazel build //...                  # the code, its proofs, the tests and the example
bazel run //evm:evm.dev            # a quick look at one crate's open goals
```

Only the first one counts. `.dev` takes seconds and says which goals are open, but
gives no verdict.

From a Mac, work on a Linux machine: `tools/sync.sh HOST` copies the checkout
there, to `evm-rattle` in your home folder.

## Testing

There is no CI. Please run these before you open a pull request, and paste what
they printed.

```sh
bazel test //...

python3 tests/words/make.py 4000 5 > words.txt          # COUNT SEED
bazel-bin/tests/words/words words.txt
```

The comparison with Ethereum's own specification needs Python 3.11 or later:

```sh
git clone https://github.com/ethereum/execution-specs ../execution-specs
git -C ../execution-specs checkout 10b6ce9c664e44099bca63387faf88504fa68e1f
pip install 'ethereum-types>=0.4.1,<0.5' 'ethereum-rlp>=0.1.6,<0.2' 'pycryptodome>=3.22,<4' \
    'py-ecc>=8.0.0b2,<9' 'cryptography>=45.0.1,<46' 'spec256k1>=0.2.3,<0.3' 'platformdirs>=4.2,<5' typing_extensions

PYTHONPATH=../execution-specs/src python3 tests/frames/make.py frames.txt 10000 7    # OUT COUNT SEED
bazel-bin/tests/frames/frames frames.txt

PYTHONPATH=../execution-specs/src python3 tests/contracts/make.py contracts.txt ../execution-specs 100 7
bazel-bin/tests/contracts/contracts contracts.txt
```

They should end with `0 of them differ from the specification`, and with `0 differ` for each contract. Pick a seed of your
own. A run prints the first contracts that differ, with both results.

Ethereum's official state tests take 400 MB to fetch and 8 GB unpacked:

```sh
curl -LO https://github.com/ethereum/execution-spec-tests/releases/download/v5.4.0/fixtures_develop.tar.gz
echo 3e2b02d49fe903eda4fd8caca5cbf0d139c470e97e1de9a85299b1b034f97099  fixtures_develop.tar.gz | sha256sum -c
tar xf fixtures_develop.tar.gz

PYTHONPATH=../execution-specs/src python3 tests/official/make.py official fixtures/state_tests    # OUT FIXTURES
bazel-bin/tests/official/official official/*.txt
```

They should end with `19517 passed, 0 failed`.

The same program runs random blocks, whose transactions are mostly at some limit:

```sh
PYTHONPATH=../execution-specs/src python3 tests/official/make.py --random random 20000 7    # OUT COUNT SEED
bazel-bin/tests/official/official random/*.txt
```

It should end with `0 failed`. COUNT is the number of blocks, with 1 to 5 transactions each. `make.py` prints how many
transactions reach each outcome.

## The specification comes first

A proof is worth as much as the specification that it is about, and that is where
mistakes hide. So a change to a file in `specs/`:

- names the function in execution-specs that it follows, in the fork `osaka`, and the EIP
  if there is one,
- reads like that function, and not like our code,
- comes with a run of `tests/frames` that reaches the changed part.

If our specification does something in another way than execution-specs, a comment
says so, and why nobody can tell.

## Code and proofs

- Every public function has an `ensures` that says all it does. Every function is
  `#[total]` if it can be.
- Never get a proof to pass by a weaker contract, a stronger `requires`,
  `proved = False`, `unproved` or `axioms`. If something can't be proved, say so in
  the pull request.
- After you prove something, break the code on purpose and see the proof fail.
- An opcode checks everything that can fail before it changes the world.
- No dependencies, no `unsafe` and no assembly.
- Comments say what the code can't: where a rule comes from, or why it is safe to
  do otherwise.

## Commits and pull requests

- One change per pull request, against `main`. Nobody pushes to `main` directly, and
  its history is never rewritten.
- The subject says what the change does, such as `Charge EXTCODECOPY no base cost`.
- A fix comes with a test that fails without it.

By contributing, you agree that your work is under the
[GNU General Public License, version 3](LICENSE), like the rest. Only follow code
whose licence allows that, and name it in [THIRD_PARTY.md](THIRD_PARTY.md).
