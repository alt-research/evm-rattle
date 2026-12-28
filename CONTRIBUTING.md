# Contributing

Bug reports, fixes, new opcodes and proofs are all welcome. For a security
problem, see [SECURITY.md](SECURITY.md) instead of opening an issue.

## Setting up

You need x86-64 Linux and Rattle beside this repository, at the commit that the
[README](README.md#quick-start) names. Then:

```sh
tools/check_rattle.sh              # are Rattle and Bazel the ones that the proofs were made with?
bazel build //...                  # the code, its proofs, the tests and the example
bazel run //evm:evm.dev            # a quick look at one crate's open goals
```

Only the first one counts. `.dev` takes seconds and says which goals are open, but
gives no verdict.

From a Mac, work on a Linux machine: `tools/sync.sh HOST` copies the checkout
there, to `evm-rattle` in your home folder. It deletes what is only there.

`MODULE.bazel.lock` has the hashes of all that Bazel fetches. If a build changes it although you
changed neither `MODULE.bazel` nor the version of Bazel or Rattle, something else than before was
fetched. Don't commit that before you know why.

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
pip install --require-hashes --only-binary :all: -r tests/requirements.txt

PYTHONPATH=../execution-specs/src python3 tests/official/test_scripts.py    # the scripts themselves

PYTHONPATH=../execution-specs/src python3 tests/frames/make.py frames.txt 10000 7    # OUT COUNT SEED
bazel-bin/tests/frames/frames frames.txt

PYTHONPATH=../execution-specs/src python3 tests/contracts/make.py contracts.txt ../execution-specs 100 7
bazel-bin/tests/contracts/contracts contracts.txt
```

They should end with `0 of them differ from the specification`, and with `0 differ` for each contract. Pick a seed of
your own. A run prints the first contracts that differ, with both results.

A contract is compiled to blocks of opcodes only once it has run for a while, and most contracts in these tests end
before that. If you change `code/src/plan.rt` or `evm/src/fast.rt`, run them again in a copy where `Code::warmed`
compiles at once: make its condition `heat > 0x7fff_ffff`.

Ethereum's official tests take 945 MB to fetch, and the folders used here 2 GB unpacked:

```sh
curl -LO https://github.com/ethereum/execution-specs/releases/download/tests%40v21.0.3/fixtures.tar.gz
echo 46bd48fb71a23da084218fe856fe442ab0c8d00c85c1c1aead0d2a965804fd24  fixtures.tar.gz | sha256sum -c
b=fixtures/blockchain_tests
tar xf fixtures.tar.gz fixtures/state_tests/for_osaka $b/for_osaka $b/for_bpo1 $b/for_bpo2 \
    $b/for_praguetoosakaattime15k $b/for_osakatobpo1attime15k $b/for_bpo1tobpo2attime15k

export PYTHONPATH=../execution-specs/src
python3 tests/official/make.py states fixtures/state_tests    # OUT FIXTURES
bazel-bin/tests/official/official states/*.txt
python3 tests/official/make.py chain $b
bazel-bin/tests/official/official chain/*.txt
```

They should end with `14639 passed, 0 failed` and `20657 passed, 0 failed`. The second `make.py` takes about 12 minutes
on 32 cores, and prints why it leaves some blocks out.

Every transaction in these tests, and 100,000 random ones and 100,000 with a mistake, from their bytes:

```sh
python3 tests/decoding/make.py signed.txt 100000 7 fixtures    # OUT COUNT SEED FIXTURES
bazel-bin/tests/decoding/decoding signed.txt
```

That should end with `0 differ`.

The roots of the transactions and withdrawals of every valid block in these tests, and of 20,000 random tries of each of
three kinds: with random keys, with the keys 0, 1, 2 and so on, and changed one entry at a time:

```sh
python3 tests/roots/make.py roots.txt 20000 7 fixtures    # OUT COUNT SEED FIXTURES
bazel-bin/tests/roots/roots roots.txt
```

That should end with `0 differ`, too.

Every block of these tests from its bytes alone, valid or not, and then also twice with one bit changed:

```sh
python3 tests/official/make.py --bytes bytes fixtures/blockchain_tests          # OUT FIXTURES
bazel-bin/tests/official/official bytes/*.txt
python3 tests/official/make.py --mutated 2 changed fixtures/blockchain_tests    # COUNT OUT FIXTURES
bazel-bin/tests/official/official changed/*.txt
```

Both should end with `0 failed`. Add `--amsterdam` in front for the tests of Amsterdam.

The headers of every block in these tests, read as a header of Osaka and as one of Amsterdam, and 100,000 random
headers of each fork, and as many with a mistake:

```sh
python3 tests/heads/make.py heads.txt 100000 7 fixtures    # OUT COUNT SEED FIXTURES
bazel-bin/tests/heads/heads heads.txt
```

That should end with `0 differ` as well. `make.py` also says for how many headers execution-specs gives another hash
than the test names, which should be 0.

Whether a header may follow its parent, for every block in these tests and 50,000 random pairs for each of four forks:

```sh
python3 tests/follows/make.py follows.txt 50000 7 fixtures    # OUT COUNT SEED FIXTURES
bazel-bin/tests/follows/follows follows.txt
```

That should end with `0 differ`, and with 0 official pairs without an answer. `make.py` also says how many blocks that
a test takes for valid execution-specs refuses by their header, which should be 0.

The bytes of every block in these tests, valid or not, 20,000 random blocks and as many with a mistake:

```sh
python3 tests/parts/make.py parts.txt 20000 7 fixtures    # OUT COUNT SEED FIXTURES
bazel-bin/tests/parts/parts parts.txt
```

That should end with `0 differ`. `make.py` also says how many blocks that a test takes for valid execution-specs can't
read, which should be 0.

Bytes that someone has spoiled on purpose, random blocks sealed from signed transactions, and blocks with a legacy
transaction as a string, which nobody may accept:

```sh
for of in decoding heads parts; do
    python3 tests/hostile/make.py $of hostile.txt 20000 7 fixtures    # OUT COUNT SEED FIXTURES
    bazel-bin/tests/$of/$of hostile.txt
done
python3 tests/hostile/sealed.py sealed.txt 1000 7 fixtures/blockchain_tests/for_osaka
bazel-bin/tests/official/official sealed.txt
python3 tests/parts/strings.py strings.txt fixtures/blockchain_tests/for_osaka/berlin
bazel-bin/tests/official/official strings.txt
```

They should end with `0 differ` and `0 failed`.

The deposits in 20,000 lists of random logs, and the hash of the requests:

```sh
python3 tests/asks/make.py asks.txt 20000 7    # OUT COUNT SEED
bazel-bin/tests/asks/asks asks.txt
```

That should end with `0 differ`.

The program for the official tests also runs random blocks:

```sh
python3 tests/official/make.py --random random 20000 7    # OUT COUNT SEED
bazel-bin/tests/official/official random/*.txt
python3 tests/official/make.py --random-blocks whole 20000 7
bazel-bin/tests/official/official whole/*.txt
```

Some 200 contracts try to take as long as they can for their gas, and a storage has hashes that all begin alike:

```sh
python3 tests/worst/make.py worst.txt    # OUT
bazel-bin/tests/worst/worst worst.txt
bazel-bin/tests/tries/tries 100000       # COUNT
```

The slowest of these contracts take about 16 ns for each unit of gas. If one takes far longer after your change, look for
work that no gas pays for.

All of this is for Osaka. For Amsterdam, give `tests/frames/make.py` and `tests/official/make.py` the option
`--amsterdam` first, as in `make.py --amsterdam --random random 20000 7`. The programs read from the file which fork it
is for. The official tests are in `fixtures/state_tests/for_amsterdam`, `$b/for_amsterdam` and
`$b/for_bpo2toamsterdamattime15k`, and should end with `16882 passed` and `28549 passed`.

Both kinds of random blocks should end with `0 failed`. COUNT is the number of blocks. The first kind has 1 to 5
transactions, most of them at some limit, and compares the world after each. The second kind is whole blocks, with
withdrawals and with the system contracts, some of them missing or broken. `make.py` prints how many reach each outcome.

### The tests of other clients

Other clients keep inputs of their own: vectors for the precompiled contracts, state tests, traced transactions, and
contracts within the sources of their unit tests. These scripts fetch some 250 MB of them from 15 repositories, at
fixed commits, and only read them. Execution-specs gives the answer to each. Where a client says what it expects under
the same rules, `make.py` compares that too, and prints each difference.

```sh
tests/clients/fetch.sh ../clients    # CLIENTS

export PYTHONPATH=../execution-specs/src
python3 tests/clients/make.py clients-osaka ../clients    # OUT CLIENTS
python3 tests/clients/make.py --amsterdam clients-amsterdam ../clients words tests transitions opcodes sources

python3 tests/clients/run.py clients-osaka clients-amsterdam    # OUT..
python3 tests/clients/run.py --spoil 20 clients-osaka clients-amsterdam
```

`run.py` prints for each client and kind how many cases there are, how many were left out, and how many passed. The
only failures should be 6 cases in Osaka and 7 in Amsterdam, whose state has an account with nonce 0, no ether and no
code. EIP-7523 rules that out, and so does `SOUNDNESS.md`. With `--spoil 20`, it first changes 20 answers in each file,
and has to find exactly those: `All is as it should be`.

The vectors for the precompiled contracts are the same in both forks. They take execution-specs some 45 minutes, nearly
all of it for one input of BLAKE2F with 8,000,000 rounds. All the rest took 9 minutes on 18 processors. The files stay
good for later versions: `run.py --bin FOLDER` runs the programs of another build on them.

### Blocks of a live chain

`node.py` takes blocks from a node of your own, with the status, gas and logs of each transaction, the root of the
receipts and the filter of the logs in the header, and all accounts and slots that the block touches before and after.
The root of the state isn't compared for these, since that takes all accounts. Then the same program runs them. It
needs a node that still knows the state at these blocks, such as an archive node, and that has
`debug_traceBlockByNumber` with geth's prestate tracer. We tried it with Erigon:

```sh
python3 tests/official/node.py blocks http://127.0.0.1:8545 4100000-4100099    # OUT URL BLOCK..
bazel-bin/tests/official/official blocks/*.txt
```

It works for chains with the rules of Osaka, and takes the limit of 21 blobs that mainnet has since BPO2, or another one
with `--blobs`.

For chains that follow Amsterdam there is `live.py`, which needs no tracing. The access list of a block says what the
block looks at and what it leaves there, so a public node will do, for blocks whose state it still has. The program gets
each block as it was sent, and checks all of it: the signatures, the header, the gas, the receipts, the requests, the
access list and the state that the block looks at. Only the root of the state in the header is another one, over these
accounts alone.

```sh
python3 tests/official/live.py live http://127.0.0.1:8545 12420280-12420289    # OUT URL FIRST-LAST..
bazel-bin/tests/official/official live/*.txt
```

If the node says that it has too much to do, `live.py` waits as long as the node wants.

### A chain from its genesis

`follow.py` needs no state from a node: only the chain's genesis file and the bytes of its blocks, as
`debug_getRawBlock` gives them, one block in a line and the genesis block first. The program applies each block to
what the one before has left, and checks it against its own header, with the root of the whole state. So it fits a
chain that is short enough to start from its genesis, such as a private network:

```sh
python3 tests/official/follow.py chain.txt genesis.json blocks.txt    # OUT GENESIS BLOCKS
bazel-bin/tests/official/official chain.txt
```

`--crew 7` gives the chain 7 more threads. They find who signed the transactions of each block and run them ahead,
as `apply_ahead` does.

After a block that is invalid, every later block of the file fails too. It builds the tries of the whole state for
the first block, which takes longer the larger the state is, and keeps them for the ones after.

### Step by step

To find the opcode where a state test goes wrong, let [`tests/statetest`](tests/statetest/README.md) compare each step
with execution-specs. It also makes the EVM here answer like geth's `evm statetest`, for fuzzers such as goevmlab.

## The specification comes first

A proof is worth as much as the specification that it is about, and that is where
mistakes hide. So a change to a file in `specs/`:

- names the function in execution-specs that it follows, in the forks `osaka` and
  `amsterdam`, and the EIP if there is one,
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
