<p align="center">
  <img src="docs/logo.svg" width="112" alt="" />
</p>

<h1 align="center">evm-rattle</h1>

<p align="center">
  <strong>An Ethereum Virtual Machine in Rattle, proved to do what its specification says, from opcodes to whole blocks</strong>
</p>

<p align="center">
  <a href="#formal-verification"><img src="https://img.shields.io/badge/opcodes_proved-153_of_153-brightgreen.svg" alt="Opcodes proved: 153 of 153"></a>
  <a href="#testing"><img src="https://img.shields.io/badge/official_tests-80%2C727_of_80%2C727-brightgreen.svg?logo=ethereum&logoColor=white" alt="Ethereum's official tests: 80,727 of 80,727 cases"></a>
  <a href="#testing"><img src="https://img.shields.io/badge/same_as_execution--specs-100%2C000_messages-627eea.svg?logo=ethereum&logoColor=white" alt="Same result as execution-specs on 100,000 random messages"></a>
  <a href="#security"><img src="https://img.shields.io/badge/status-research%2C_unaudited-orange.svg" alt="Status: research, unaudited"></a>
  <a href="#licence"><img src="https://img.shields.io/badge/license-GPL--3.0-blue.svg" alt="License: GPL-3.0"></a>
</p>

<p align="center">
  <a href="#forks"><img src="https://img.shields.io/badge/forks-Osaka_%26_Amsterdam-627eea.svg?logo=ethereum&logoColor=white" alt="Forks: Osaka and Amsterdam"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/proofs_on-x86--64_Linux-555.svg?logo=linux&logoColor=white" alt="Proofs on x86-64 Linux"></a>
  <img src="https://img.shields.io/badge/dependencies-none-555.svg" alt="Dependencies: none">
  <img src="https://img.shields.io/badge/axioms_added-none-555.svg" alt="Axioms added: none">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> &middot;
  <a href="#opcodes">Opcodes</a> &middot;
  <a href="#forks">Forks</a> &middot;
  <a href="#formal-verification">Verification</a> &middot;
  <a href="#testing">Testing</a> &middot;
  <a href="#design">Design</a> &middot;
  <a href="#related-work">Related work</a> &middot;
  <a href="#security">Security</a> &middot;
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

evm-rattle is an Ethereum Virtual Machine written in
[Rattle](https://github.com/anthropics/rattle), a Rust-like language whose
compiler checks proofs about the programs it builds. Its proofs go beyond
memory safety: for every input, an opcode leaves exactly the stack, memory,
gas, storage, logs and refund that a short specification says, and a transaction
the receipt, balances, nonces and code. That specification follows Ethereum's own
[execution-specs](https://github.com/ethereum/execution-specs), function by
function, for two forks: Osaka, whose rules mainnet runs today, and Amsterdam, the next one.

> [!WARNING]
> **This is an experiment, and not finished.** It runs whole blocks, with every
> opcode and every precompiled contract, reads signed transactions, block headers and the parts of a block from their bytes, finds a block's deposits and hashes its requests, and computes the roots of
> a block's lists, its receipts and the state, and checks a header against the one before it. One function, `whole::apply`, takes a block's bytes and checks all of it against its header: it is proved that every block that it accepts is valid by our specification of a block. It is also proved to accept every valid block, but for blocks that ask one of the five contracts below that have no proof and for an absurd price of blobs. The contracts for pairings and for maps to
> the curve BLS12-381 are tested but not proved. Nobody has audited it, and Rattle is itself a research
> preview with known holes.

## Highlights

- 🧮 **Proved to follow a specification, not only to be safe.** That holds for all
  153 opcodes, the table that picks one by its byte, the loop, and the frames that
  wait while others run.
- 🧾 **Whole transactions.** Which ones are valid, what they cost, access lists, blobs,
  delegations (EIP-7702), refunds and fees are proved to follow the specification too.
- ✍️ **Signed transactions, from their bytes.** All five types are read from RLP, and the
  signature gives the sender. It is proved that no other transaction has the same bytes,
  and that bytes are refused only if no valid one has them.
- 🧊 **Whole blocks.** The protocol's own calls at the start and the end, the
  transactions in order, and the withdrawals are proved to follow it as well. How many
  blobs fit is an input, so it also covers the forks BPO1 and BPO2 that mainnet had since.
- 🔭 **Ready for the next fork.** [Amsterdam](#forks) changes most prices, charges for new
  state apart, and gives each block a list of all that it reads and writes. All of that is
  proved and tested like the rest.
- 🏁 **Passes Ethereum's official tests** for Osaka, BPO1, BPO2 and Amsterdam: 31,521 transactions
  and 49,206 whole blocks. From their bytes alone, all 54,705 blocks of these tests are judged as
  Ethereum judges them, the 7,672 invalid ones too.
- 🧩 **All 18 precompiled contracts.** Thirteen are proved: `ECRECOVER`, P-256 signatures,
  addition and multiplication on BN254, sums and sums of products on BLS12-381, SHA-256,
  RIPEMD-160, modular exponentiation, BLAKE2 and the identity. The others are tested,
  with proved prices.
- 📖 **A specification you can read.** 8,000 lines. Comments name the functions in
  execution-specs that they follow, and the EIPs.
- ⚡ **Compiled where it pays.** A contract that runs for long is compiled to blocks of opcodes, which
  check their gas and their stack once, and it is proved that they do just what the single opcodes do.
- ⚖️ **Compared with Ethereum's own.** 360,000 random transactions, 120,000 random blocks
  and 100,000 random messages give the same result here and in execution-specs.
- 🔍 **See every opcode.** A tracer or a debugger can watch the proved loop itself, and
  [one is here](tests/statetest). It speaks the format of EIP-3155, so fuzzers can drive it.
- 🔐 **Keccak-256 included,** proved from the permutation up, also where it hashes four messages at once.
- ⏪ **Undo without copies.** execution-specs copies the state before each call.
  Here a list of changes does the same job, and a proof says that nobody can
  tell the difference.
- 🧱 **Nothing to trust beyond Rattle.** No dependencies, no `unsafe`, no assembly,
  no added axioms and no skipped proofs.

## What is proved, and what is tested

| Claim | Basis |
|---|---|
| ✅ Each opcode here does what our specification says, gas included, for every input | **Proved** |
| ✅ A message with all its calls and creations is some number of the specification's steps, one after another | **Proved** |
| ✅ Thirteen precompiled contracts, 0x01 to 0x07, 0x09, 0x0b to 0x0e and 0x100, answer what our specification says, and all 18 take the gas that it says | **Proved** |
| 🧪 The other five, which are pairings and maps to the curve BLS12-381, compute the right thing | **Tested** against execution-specs, also with the official inputs |
| ✅ The sums, differences, products, inverses and square roots under these five, modulo the primes of BN254 and BLS12-381, are the right numbers, and both moduli are prime. So are the products, squares and inverses in the extensions by a root of minus one, and the products, squares, inverses and maps of Frobenius of degree 12 that the pairings use, by lines too. The easy part of the final exponentiation lands where the cheaper squares of its hard part are the squares. The sums and doubles of points in both groups of BLS12-381 and in G2 of BN254 follow the rules for x and y, and so do their multiples. Both pairings check with proved code that the points of the input are on their curves and in their subgroups | **Proved** |
| ✅ A transaction is refused or runs as our specification says: its checks, what it pays, the message, the refund, the fees, and the accounts that it deletes | **Proved**. That the code ends is not, since it may wait for another thread |
| ✅ The bytes of a signed transaction give the one transaction that has these bytes, its sender, and who signed its authorizations. Other bytes are refused | **Proved** |
| ✅ The root of a trie is what our specification says, from all of its keys and values: leaves, extensions and branches, and the hashes of the nodes of 32 bytes and more. A trie that takes changes one at a time, and hashes only what has changed, gives the same root | **Proved** |
| ✅ What is found for a key in a trie on a disk is what the trie with this root holds, whatever the disk gives, since every node is checked against its hash. Changes to a trie of which only a part is loaded give the same answers and the same root as if all of it were. The bytes of an account or a slot give its fields, or are refused. No other crate uses this yet | **Proved**, as long as the disk holds no other bytes with the hash of one of the trie's nodes |
| ✅ A block is refused or applied as our specification says: the calls of EIP-4788 and EIP-2935, each transaction after the one before, the withdrawals, the requests of EIP-7002, EIP-7251 and EIP-8282, and the access list of EIP-7928 | **Proved**, with the same exception |
| ✅ By our specification, a block has one outcome and one world only, unless it asks one of the five contracts without a proof. So `execute_block` refuses no other valid block | **Proved** |
| ✅ When a frame fails, the world goes back to the last checkpoint, exactly | **Proved** |
| ✅ Nothing panics or runs forever: no opcode, and no run, since each turn uses gas up. That covers the five contracts without a proof too, but not waiting for another thread, nor running out of memory or stack | **Proved** |
| ✅ By our specification, every message and every transaction comes to an outcome | **Proved** |
| ✅ The programs have no undefined behaviour, down to the executable, on a processor and a Linux that behave as Rattle models them | **Proved** |
| 🧪 Our specification says what Ethereum does | **Tested** with Ethereum's official tests and against execution-specs, and read beside it |
| ✅ A receipt's bytes and the filter of a block's logs are what our specification says | **Proved** |
| ✅ The bytes of a header give the one header that has these bytes, and other bytes are refused. A header's bytes and its hash, which names the block, are what our specification says | **Proved** |
| ✅ The root of the state, from given accounts and storage keys, is what our specification says. So is the one that a block makes from the tries of the block before, by hashing only what has changed | **Proved** |
| ✅ The list of accounts and keys under a block's state root is the one list that has every account and every key of which the world holds anything, and no other, in rising order | **Proved** |
| ✅ The bytes of a block give its header, its transactions and its withdrawals, in the one way that these bytes can be read, and other bytes are refused | **Proved** |
| ✅ The deposits in a block's logs are found, a deposit's log of another shape is refused, and the hash of a block's requests is the one that its header must name (EIP-6110 and EIP-7685) | **Proved** |
| ✅ Whether a header may follow the one before it, with its base fee, its gas limit and its excess blob gas, is what our specification says, wherever the check gives an answer | **Proved** |
| 🧪 It gives an answer unless the price of blob gas or the base fee is far above any real one | **Tested** |
| ✅ One function takes a block's bytes, and whatever it accepts is a valid block by our specification: the bytes are few enough and are a block, the header may follow the one before, each transaction is well signed, the block runs to an outcome, and the header names the gas, the roots, the filter and the hashes of that outcome | **Proved**, with the specification in [`whole/specs`](whole/specs/Lib.antt) |
| ✅ That function accepts every valid block, with two exceptions: blocks that ask one of the five contracts without a proof, and blob gas at 2^192 wei or more | **Proved**, for when it returns, and tested with every block of the official tests from its bytes, valid or not, and with one bit changed |
| ✅ The bytes of a block's access list, whose hash the header names (EIP-7928), are what our specification says | **Proved** |

[SOUNDNESS.md](SOUNDNESS.md) says what each of these is worth.

### Is it proved against the EIPs?

No. The EIPs are prose and execution-specs is Python, so there is nothing formal to
prove against. The proofs are about our own specification, which follows both. If it
has the same mistake as the code, the proof is happy.

That happened. Our first version charged `EXTCODECOPY` 3 gas too much, in the code
and in the specification, and the proof passed. Only the comparison with
execution-specs showed it: 44 of the first 500 random contracts used more gas here
than there. Later an audit found a legacy transaction that was accepted as a string of
bytes, which other clients refuse. No proof and no test had noticed. The authors of
[eita](https://github.com/valeryz/eita-evm) met this too. Their proofs held, and the
mistakes were in their specification.

## Quick start

You need x86-64 Linux, [Bazel](https://bazel.build) 9.3.1, and Rattle beside this
repository:

```sh
git clone https://github.com/anthropics/rattle
git -C rattle checkout 3237c1496
git clone https://github.com/alt-research/evm-rattle
```

Build Rattle's compiler first, as
[its README](https://github.com/anthropics/rattle/blob/main/rattle/README.md#bootstrapping)
says. That takes hours, but only once. Then build and prove everything here:

```sh
cd evm-rattle
tools/check_rattle.sh      # is it the Rattle that the proofs were made with?
bazel build //...
```

It should end with `INFO: Build completed successfully` and exit status 0.
Anything else means that a proof is missing. We use a machine with 8 cores and
32 GB of memory, and allow Bazel 24 GB (`--local_resources=memory=24000`). The
first build also proves Rattle's standard library, and took 13 minutes there.

Now run a contract. This one returns the factorial of its input, here 20:

```console
$ bazel-bin/examples/run/run 60015f355b8015610017578091029060019003610004565b505f5260205ff3 \
    0000000000000000000000000000000000000000000000000000000000000014
ended, 1124 gas used, 0 logs, output 0x00000000000000000000000000000000000000000000000021c3677c82b40000
```

## Opcodes

| Opcodes | Proved |
|---|:---:|
| `ADD` `MUL` `SUB` `DIV` `SDIV` `MOD` `SMOD` `ADDMOD` `MULMOD` `EXP` `SIGNEXTEND` | ✅ |
| `LT` `GT` `SLT` `SGT` `EQ` `ISZERO` `AND` `OR` `XOR` `NOT` `BYTE` `SHL` `SHR` `SAR` `CLZ` | ✅ |
| `KECCAK256` | ✅ |
| `ADDRESS` `ORIGIN` `CALLER` `CALLVALUE` `CALLDATALOAD` `CALLDATASIZE` `CALLDATACOPY` `CODESIZE` `CODECOPY` `GASPRICE` `RETURNDATASIZE` `RETURNDATACOPY` | ✅ |
| `BALANCE` `SELFBALANCE` `EXTCODESIZE` `EXTCODECOPY` `EXTCODEHASH` | ✅ |
| `BLOCKHASH` `COINBASE` `TIMESTAMP` `NUMBER` `PREVRANDAO` `GASLIMIT` `CHAINID` `BASEFEE` `BLOBHASH` `BLOBBASEFEE` | ✅ |
| `POP` `MLOAD` `MSTORE` `MSTORE8` `MSIZE` `MCOPY` `PC` `GAS` `JUMP` `JUMPI` `JUMPDEST` | ✅ |
| `SLOAD` `SSTORE` `TLOAD` `TSTORE` | ✅ |
| `PUSH0` to `PUSH32`, `DUP1` to `DUP16`, `SWAP1` to `SWAP16` | ✅ |
| `LOG0` to `LOG4` | ✅ |
| `SLOTNUM` `DUPN` `SWAPN` `EXCHANGE`, only in Amsterdam | ✅ |
| `STOP` `RETURN` `REVERT` `SELFDESTRUCT`, and every byte that is no opcode | ✅ |
| `CALL` `CALLCODE` `DELEGATECALL` `STATICCALL` `CREATE` `CREATE2` | ✅ |

## Precompiled contracts

| Address | Contract | Price and accepted sizes | Result |
|---|---|:---:|:---:|
| `0x02` `0x03` | SHA-256, RIPEMD-160 | ✅ | ✅ |
| `0x04` | Identity | ✅ | ✅ |
| `0x05` | Modular exponentiation, up to 1,024 bytes (EIP-7823, EIP-7883) | ✅ | ✅ |
| `0x09` | BLAKE2 compression | ✅ | ✅ |
| `0x01` `0x100` | ECRECOVER and P-256 signatures | ✅ | ✅ |
| `0x06` `0x07` | BN254: addition and multiplication | ✅ | ✅ |
| `0x08` | BN254: pairing | ✅ | 🧪 |
| `0x0a` | KZG point evaluation | ✅ | 🧪 |
| `0x0b` to `0x0e` | BLS12-381: sums, and sums of products, in G1 and G2 (EIP-2537) | ✅ | ✅ |
| `0x0f` to `0x11` | BLS12-381: pairing, maps to the curve (EIP-2537) | ✅ | 🧪 |

✅ is proved, and 🧪 is tested. A contract of the second kind may fail, as far as the
proofs go. If it doesn't, it took the right price.

## Forks

`Env.fork` says whose rules a message, a transaction or a block follows. BPO1 and BPO2, which
mainnet had after Osaka, only changed how many blobs fit in a block, and that is an input here.

| Amsterdam's change | EIP |
|---|---|
| New accounts, slots and code are paid from gas of their own | [8037](https://eips.ethereum.org/EIPS/eip-8037) |
| Looking at state and writing to it has other prices | [8038](https://eips.ethereum.org/EIPS/eip-8038) |
| A transaction starts at 12,000 gas, plus what its target and value need | [2780](https://eips.ethereum.org/EIPS/eip-2780) |
| Calldata and access lists cost more | [7976](https://eips.ethereum.org/EIPS/eip-7976), [7981](https://eips.ethereum.org/EIPS/eip-7981) |
| Refunds don't make room in the block | [7778](https://eips.ethereum.org/EIPS/eip-7778) |
| Ether that moves leaves a log | [7708](https://eips.ethereum.org/EIPS/eip-7708) |
| `SELFDESTRUCT` never burns ether | [8246](https://eips.ethereum.org/EIPS/eip-8246) |
| `SLOTNUM`, `DUPN`, `SWAPN` and `EXCHANGE` | [7843](https://eips.ethereum.org/EIPS/eip-7843), [8024](https://eips.ethereum.org/EIPS/eip-8024) |
| Code of up to 64 KiB | [7954](https://eips.ethereum.org/EIPS/eip-7954) |
| Two more contracts that ask something of the beacon chain | [8282](https://eips.ethereum.org/EIPS/eip-8282) |
| Each block has a list of the accounts and slots that it reads and writes | [7928](https://eips.ethereum.org/EIPS/eip-7928) |

Amsterdam is live on the test networks Sepolia and Hoodi, and not on mainnet yet. This follows it as
of the commit that [SOUNDNESS.md](SOUNDNESS.md) names.

## Formal verification

The specification is a set of plain functions in
[AnTT](https://github.com/anthropics/rattle/tree/main/antt), the proof assistant
that Rattle uses. This is all of `SLOAD`:

```antt
-- EELS: sload. EIP-2929
load_slot f w = pop f λ key f.
    then (pay (cond (is_warm_slot w f.address key) 100 2100) f) λ f.
    then (push (storage w f.address key) f) λ f. some (f, touch_slot f.address key w)
```

The code promises the same in its contract, and Rattle refuses to build it
unless the promise is proved:

```rust
pub fn load_slot(&mut self, world: &mut World) -> Option<()>
    ensures {
        specs.after result (self.new, world.new) ≡ specs.shared.load_slot self.old world.old
    }
    ensures kept { result ≡ None → world.new ≡ world.old }
```

```mermaid
flowchart LR
  eels["execution-specs<br/>Ethereum's own, in Python"]
  spec["<b>Specification</b><br/>specs/*.antt"]
  code["<b>Code</b><br/>src/*.rt"]
  exe["x86-64 executable"]
  eels -- "read side by side,<br/>and compared on<br/>random messages" --> spec
  spec <== "proved equal,<br/>for every input" ==> code
  code -- "Rattle's compiler,<br/>proved free of<br/>undefined behaviour" --> exe
```

Rattle's tactics close most goals by themselves. The rest took about 44,000 lines of
lemmas, for 31,000 lines of code with its tests and 8,000 of specification. The crate `curves`,
1,900 lines, isn't counted, since only its safety is proved, and that it ends.

To see that the proofs notice mistakes, we planted some: `GT` in place of `LT`,
a jump without its condition, a wrong rotation and a wrong padding byte in
Keccak, a warm slot that survives a revert, an original value that outlives a
creation, a static call that sends ether, a failed call that keeps its changes,
one frame too many, a loop that stops early, wrong prices, swapped words in
BLAKE2, a sender whose nonce stays, a refund of more than a fifth, a base fee that
goes to the block's author, 20 in the rules of Amsterdam, such as a callee that the
block's access list leaves out, and 18 in reading signed transactions, such as a number with
a zero in front, a type 5, one byte after the end, or the wrong one of the two keys, and
16 in the roots of tries, such as a branch with 15 children, a node of 32 bytes that isn't
hashed, or a key that starts at 1, and 11 in a trie that changes, such as an old encoding
that stays, or a split that leaves out a nibble, and 12 in receipts, such as a filter of
1024 bits, 1 for a failure, or a log's bytes before its topics, and 18 in headers, such as a
filter of 255 bytes, one byte after the last field, or the fields of Amsterdam in a header
of Osaka, and 12 in the root of the state, such as a storage key that isn't hashed, an
address of 21 bytes, or the balance before the nonce, and 24 in the checks of a header
against its parent, such as a base fee that changes by a quarter, extra data of 33 bytes, or
a gas limit that grows by a full 1024th, and 15 in reading a block's parts, such as bytes
after the block, ommers that are let through, or a legacy transaction that is said to have a
type, and 23 in a block's requests, such as a deposit's log of 575 bytes, a log of another
contract, or a kind of request that isn't hashed, and 5 in the list of the state's accounts,
such as a root over no accounts, one account more, every account with the keys of another,
or the accounts in falling order, and 39 in the tries that are kept from block to block, such as
a second key with the hash of the first, a changed slot whose account keeps its old root, a new
balance that counts as the old one, or a block whose changes are forgotten, and 21 in the threads that
help with a block, such as a transaction that is taken for another one, a block that runs without the
hashes of the blocks before, or an answer that isn't there yet but counts as a refusal, and 20 in taking
over transactions that ran ahead, such as a storage slot that has changed since and isn't compared, a
created account that had storage, or a refund that is lost on the way, and 20 in hashing four messages at
once and in its uses, such as two lanes that get each other's bytes, a lane that isn't waited for, or a
child with the hash of another, and 14 in running each transaction as soon as its signer is known, such as
a result from another block or of another transaction, or withdrawals that nobody pays, and 37 in the blocks of
opcodes and the search for places to jump to, such as a block that runs without gas for all of it, a jump that goes
the other way, a word from the wrong place of the stack, or the blocks of another contract. Rattle refused each one.

Of 26 more in reading a trie from a disk, such as a node whose hash isn't compared in full, or damage that
counts as a missing key, Rattle refused 23. The tests found the other three. These only change where the next
node is looked for, or which bytes a record leaves out, and no contract promises anything about that.

Of 33 more in changing a trie of which only a part is loaded, such as a record that is taken for another one, or a
hash that is kept after a change, Rattle refused 27. The tests found the other six, which change which record is
asked for, or whether `fill` says that it took one.

Of 12 more in reading an account or a slot, such as a nonce of 9 bytes, a missing check of the end, or
fields in the wrong order, Rattle refused each one.

Then we planted one in the code and the specification at once: a call with ether
lends 2,301 gas instead of 2,300. Every proof passed. The comparison below found
it at once, in 846 of 4,000 messages. That is why both are needed.

Ethereum's official tests found one that we hadn't planted. In Amsterdam, a precompiled
contract that fails takes the gas that its message had for new state too. Our specification
gave a part of it back, in 3 of the 16,882 state tests.

## Testing

[`tests/frames`](tests/frames) makes random contracts with jumps, loops, storage
and logs, which call each other and themselves, and create new ones. It sends them
a message in execution-specs. Then it does the same here, and compares the gas, the
output, storage, logs, the refund, balances, nonces, code, the sets of warm accounts
and slots, and the accounts to delete. The random messages reach every line of
execution-specs' call and creation opcodes.

[`tests/official`](tests/official) runs Ethereum's own tests,
[release 21.0.3](https://github.com/ethereum/execution-specs/releases/tag/tests%40v21.0.3).
A state test is one transaction, valid or not, and a blockchain test is a chain of whole
blocks. It compares the gas used, the output, the logs, the requests, and all balances,
nonces, code and storage. It also invents transactions, most of them at some limit, and
whole blocks with withdrawals and broken system contracts, and takes execution-specs'
word for what they do.

| Test | What it compares | Result |
|---|---|---|
| [`tests/official`](tests/official) | whole transactions, with Ethereum's official state tests | Osaka: 14,639 of 14,639 pass<br>Amsterdam: 16,882 of 16,882 pass |
| [`tests/official`](tests/official) | whole blocks from their bytes alone, valid or not, with Ethereum's official blockchain tests: is the block valid, and which hash has its header | Osaka, BPO1 and BPO2: 21,475 of 21,475 pass, 1,878 of them invalid<br>Amsterdam: 33,230 of 33,230 pass, 5,794 of them invalid |
| [`tests/official`](tests/official) | the same blocks with one bit changed, twice each, with execution-specs | 109,410 blocks, of which 4,121 are still valid: 0 failed |
| [`tests/official`](tests/official) | whole blocks, with Ethereum's official blockchain tests, and the root of the receipts, the filter of the logs and the root of the state after the block with each block's header | Osaka, BPO1 and BPO2: 20,657 of 20,657 pass<br>Amsterdam: 28,549 of 28,549 pass |
| [`tests/official`](tests/official) `--random` | whole transactions in random blocks, with execution-specs | Osaka: 60,000 blocks with 180,137 transactions, 0 failed<br>Amsterdam: 60,000 blocks with 179,878 transactions, 0 failed |
| [`tests/official`](tests/official) `--random-blocks` | random whole blocks, with execution-specs | Osaka: 60,000 blocks with 147,604 transactions, 0 failed<br>Amsterdam: 60,000 blocks with 148,103 transactions, 0 failed |
| [`tests/official/node.py`](tests/official/node.py) | whole blocks of the public testnet Hoodi, with what an Erigon node says of them | 2,997 blocks with 106,102 transactions, 0 failed |
| [`tests/official/live.py`](tests/official/live.py) | whole Amsterdam blocks of the public testnets Sepolia and Hoodi, as they were sent, with what a public node says of them. All that `apply` checks is checked, but the root of the state is over the accounts that a block looks at | 210 blocks with 24,649 transactions of all five types, 0 failed |
| [`tests/official/follow.py`](tests/official/follow.py) | a chain from its genesis, by the bytes of its blocks alone: each block is applied to what the one before has left, and checked against its own header, whose state root is over the whole state. The chain is a private network of geth, reth and Nethermind with spammers and fuzzers | 400 blocks with 28,696 transactions of all five types, 6,353 withdrawals and 1,489 requests, 0 failed |
| [`tests/decoding`](tests/decoding) | signed transactions from their bytes, with execution-specs: all in the official tests, random ones, and random ones with a mistake | 25,969 official transactions, 500,000 random ones and 500,000 with a mistake: 0 differ |
| [`tests/parts`](tests/parts) | a block's parts from its bytes, with execution-specs: every block of the official tests, valid or not, random ones, and random ones with a mistake | 39,199 official blocks, 100,000 random ones and 100,000 with a mistake: 0 differ |
| [`tests/hostile`](tests/hostile) | bytes that someone has spoiled on purpose, with execution-specs: wrong sizes, zeros in front, lists in lists, items twice or missing. Also random blocks with new signed transactions of all five types | 300,000 transactions, 300,000 headers and 100,000 blocks: 0 differ<br>19,504 sealed blocks, 11,081 of them valid: 0 failed |
| [`tests/asks`](tests/asks) | the deposits in logs and the hash of a block's requests, with execution-specs: random logs, most of them deposits and some with a mistake, and random answers of the protocol's contracts | 200,000 cases: 0 differ |
| [`tests/roots`](tests/roots) | the roots of tries: the transactions and withdrawals of the official blocks with the roots in their headers, and random tries with execution-specs, also ones that change one entry at a time | 20,265 lists of official blocks and 60,000 random tries, with 4,332,685 entries and changes: 0 differ |
| [`tests/heads`](tests/heads) | block headers from their bytes, with execution-specs: those of all blocks in the official tests with the hashes that the tests name, random ones, and random ones with a mistake | 39,199 official headers, each read as either fork, 200,000 random ones and 200,000 with a mistake: 0 differ |
| [`tests/follows`](tests/follows) | whether a header may follow its parent, with `validate_header` of execution-specs: every block of the official tests with the block before it, and random pairs, half of them with one thing wrong | 29,256 pairs of official headers and 200,000 random ones: 0 differ |
| [`tests/frames`](tests/frames) | whole messages, with execution-specs | Osaka: 50,000 messages, 0 differ<br>Amsterdam: 50,000 messages, 0 differ |
| [`tests/statetest`](tests/statetest) | each step of Ethereum's official state tests, with execution-specs | Osaka: 14,664 tests with 12,670,982 steps, 0 differ<br>Amsterdam: 16,907 tests with 13,712,829 steps, 0 differ |
| [`tests/contracts`](tests/contracts) | each precompiled contract, with execution-specs: 965 official inputs and 15,901 random ones, each with several amounts of gas | 30,762 cases, 0 differ |
| [`tests/clients`](tests/clients) | the inputs that 15 other projects keep for their own tests, among them geth, Nethermind, Besu, Erigon, revm, evmone and Wycheproof, with execution-specs | Osaka: 74,255 cases, 6 failed<br>Amsterdam: 66,252 cases, 7 failed<br>Precompiled contracts: 52,716 cases, 0 failed<br>All 13 start from a state with an empty account, which [EIP-7523 rules out](SOUNDNESS.md#where-the-specification-differs-from-execution-specs) |
| [`tests/words`](tests/words) | 24 operations on 256-bit words, with Python's integers | 96,000 cases, 0 wrong |
| [`keccak`](keccak), [`sha256`](sha256), [`ripemd160`](ripemd160), [`blake2`](blake2), [`modexp`](modexp), [`rlp`](rlp), [`signed`](signed), [`trie`](trie), [`disk`](disk), [`receipts`](receipts), [`headers`](headers), [`tables`](tables), [`hashed`](hashed), [`state`](state), [`chain`](chain), [`bodies`](bodies), [`requests`](requests), [`precompiles`](precompiles), [`whole`](whole) and the curves | known answers | all pass |

The official blocks are those for these four forks, and for the changes between them. Where
a block is run from its parts, 5,565 more are left out, with 25 state tests for each of Osaka
and Amsterdam, because the block or transaction is wrong in something that `execute_block`
doesn't see. Most have a header with the wrong excess blob gas. Others have a bad signature,
another access list than the header says, a wrong root or hash, or a bad deposit. 66 belong
to Prague, which isn't here, and 181 to BPO2 in the tests of Amsterdam's first block. Where a
block is run from its bytes, only the 66 of Prague are left out.

`whole::apply` is proved to accept only valid blocks, and every valid one but for two
exceptions that [SOUNDNESS.md](SOUNDNESS.md) names. It is tested, too.
41 mistakes were planted in it, one at a time: each comparison with the header left out or made
with another field, a block of one byte more, a header read with the other fork's fields, the
parent's timestamp or base fee, a price of blob gas from the parent's excess, a receipt with
the wrong type or the wrong gas, a badly signed transaction that is passed over, and six in the
bytes of the access list. Rattle refused 40 of them. The one that it let through checks a
header against itself and not against its parent: then no block is accepted at all, which the
proved claim allowed then, and which every valid block of these tests shows. Now that the other
direction is proved, Rattle refuses that one too, and six more that make the code refuse valid
blocks. Before there was a proof, 24 mistakes were planted against the tests alone, and each made at least two of them
fail.

[CONTRIBUTING.md](CONTRIBUTING.md#testing) says how to run them all. There is no CI, to
save its cost. Run the build yourself before you rely on a commit.

## Design

An opcode is one step from a frame and a world to the next ones. A call or a
creation puts a new frame on top, and the one below waits:

```mermaid
flowchart TB
  op["byte at pc<br/>of the top frame"] --> table{"opcode table"}
  table -- "143 opcodes" --> step["pay gas, pop, work, push"]
  step -- "goes on" --> op
  table -- "CALL, CREATE<br/>and variants" --> enter["take a checkpoint,<br/>put a new frame on top"]
  enter --> op
  table -- "STOP, RETURN, REVERT,<br/>SELFDESTRUCT" --> ends["frame ends<br/>with an output"]
  step -- "error" --> halt["frame fails<br/>all its gas is lost"]
  ends --> settle["keep or undo its changes"]
  halt --> settle
  settle -- "a frame waits" --> op
  settle -- "none waits" --> done["message is done"]
```

A contract that has run for a while is compiled to blocks of opcodes. A block checks its gas and its stack once,
joins a constant with the opcode that takes it, and knows where its jumps go. Where a block can't go on, as at a
call or when memory has to grow, the loop above takes over. Whoever watches each opcode sees the loop above only.

A transaction goes around that. An invalid one changes nothing:

```mermaid
flowchart LR
  check{"valid?"} -- "no" --> none["nothing happens"]
  check -- "yes" --> pay["sender pays<br/>for all its gas"]
  pay --> warm["warm accounts<br/>and delegations"]
  warm --> message["the message,<br/>as above"]
  message --> back["unused gas and<br/>refund go back"]
  back --> tip["tip to the<br/>block's author"]
  tip --> delete["delete what<br/>is destroyed"]
```

| Crate | What it is |
|---|---|
| [`word/`](word) | 256-bit words and their arithmetic |
| [`code/`](code) | A contract's code, where it may jump, and the blocks of opcodes that it is compiled to |
| [`memory/`](memory) | A frame's memory and gas |
| [`tables/`](tables) | Hash tables that a proof sees as functions, and that threads can start from without a copy. The list of changes that undoes them and says which places a block may have changed |
| [`keccak/`](keccak) | Keccak-256, of one message, or of many at once, four at a time |
| [`world/`](world) | Accounts, storage, logs and refunds, with checkpoints to return to |
| [`evm/`](evm) | The stack, the opcodes, the blocks of opcodes, calls and creations, and the loop |
| [`sha256/`](sha256), [`ripemd160/`](ripemd160), [`blake2/`](blake2), [`modexp/`](modexp) | What four of the precompiled contracts compute |
| [`field/`](field), [`weierstrass/`](weierstrass) | Arithmetic modulo a prime, and the points of a curve over it. The rules for points over an extension of degree 2 |
| [`secp256k1/`](secp256k1), [`p256/`](p256), [`bn254/`](bn254), [`bls12381/`](bls12381) | What `ECRECOVER`, `P256VERIFY`, `ECADD`, `ECMUL` and the sums on BLS12-381 compute |
| [`fp256k1/`](fp256k1) | Arithmetic modulo the prime of secp256k1, which is made for that prime, and sums and multiples of points |
| [`fp254/`](fp254), [`fp381/`](fp381) | Arithmetic modulo the primes of BN254 and BLS12-381, with inverses and square roots, and in their extensions of degree 2, 6 and 12, for the pairings. Sums of points in G1 and G2 of BLS12-381, and in G2 of BN254 |
| [`curves/`](curves) | Pairings, and maps to the curve BLS12-381. Tested, not proved, but for the arithmetic, and for the reading of a pairing's points |
| [`precompiles/`](precompiles) | The precompiled contracts with their prices, a table of their answers for many threads, and messages from start to end |
| [`transactions/`](transactions) | Whole transactions: their checks, costs and fees |
| [`rlp/`](rlp) | RLP, Ethereum's encoding: reading and writing strings, numbers and lists |
| [`signed/`](signed) | Signed transactions: from their bytes to the sender and all that the EVM needs |
| [`trie/`](trie) | The root of a Merkle Patricia trie, as for a block's transactions and withdrawals, at once or after changes one at a time |
| [`disk/`](disk) | How a node of a trie is written to a disk, how a key's value is read back, and how a trie is changed of which only a part is loaded, with every node checked against its hash. These are the first parts of keeping the state on disk, and no other crate uses them yet |
| [`receipts/`](receipts) | A receipt's bytes, and the filter of a block's logs |
| [`headers/`](headers) | Block headers: from their bytes, to their bytes, and their hash |
| [`hashed/`](hashed) | A trie under the hashes of its keys, which refuses a second key with the same hash |
| [`state/`](state) | The root of the state: of all accounts, each with the root of its storage. Also an account's fields and a slot's value from the bytes that their tries hold |
| [`chain/`](chain) | Whether a header may follow the one before it: the base fee, the gas limit, the excess blob gas and the rest |
| [`bodies/`](bodies) | A block from its bytes: the header's bytes, each transaction's bytes, and the withdrawals |
| [`requests/`](requests) | The deposits in a block's logs, and the hash of its requests |
| [`whole/`](whole) | A whole block from its bytes: read, checked against the header before it, run, and compared with its header. Proved to accept only valid blocks, and every valid one with two exceptions. It finds who signed the transactions on up to 16 threads, can have a crew of threads do that and run them ahead, so that the block only takes over what they did, and compares the header on two |
| [`blocks/`](blocks) | Whole blocks: the protocol's own calls, the transactions and the withdrawals |
| [`examples/run`](examples/run) | The program of the quick start |

```mermaid
flowchart BT
  word --> tables & memory & code
  keccak --> world
  tables --> world
  code --> world
  memory --> evm
  world --> evm
  hashes["sha256, ripemd160,<br/>blake2, modexp"] --> precompiles
  field --> primes["fp256k1, fp254, fp381"] --> points
  weierstrass --> primes
  word --> field --> weierstrass --> points["secp256k1, p256,<br/>bn254, bls12381"] --> precompiles
  points --> curves --> precompiles
  evm --> precompiles
  precompiles --> transactions
  transactions --> blocks --> official["tests/official"]
  rlp --> receipts --> official
  trie --> hashed --> world
  trie --> disk
  rlp --> disk
  tables --> hashed
  trie --> state --> official
  world --> state
  trie --> official
  transactions --> steps["tests/statetest"]
  rlp --> signed
  points --> signed
  transactions --> signed
  signed --> decoding["tests/decoding"]
  rlp --> headers --> heads["tests/heads"]
  keccak --> headers
  headers --> chain --> follows["tests/follows"]
  rlp --> bodies --> parts["tests/parts"]
  world --> requests --> asks["tests/asks"]
  blocks --> whole --> official["tests/official"]
  precompiles --> whole
  bodies --> whole
  chain --> whole
  requests --> whole
  rlp --> trie --> roots["tests/roots"]
  keccak --> trie
  precompiles --> run["examples/run"]
  precompiles --> tests["tests/frames,<br/>tests/contracts"]
```

In each crate, `src/` has the code with its contracts, `specs/` what it has to
do, and `proofs/` why it does. To judge the claims here you only need `specs/`
and the contracts.

### Skills for coding agents

[`skills/`](skills) has two skills, in the common `SKILL.md` format:

| Skill | For |
|---|---|
| [`evm-rattle`](skills/evm-rattle/SKILL.md) | Running contracts and transactions from your own Rattle program |
| [`evm-rattle-dev`](skills/evm-rattle-dev/SKILL.md) | Adding or changing an opcode here, proving it and testing it |

In Claude Code, install both with:

```text
/plugin marketplace add alt-research/evm-rattle
/plugin install evm-rattle@evm-rattle
```

For other agents, copy the two folders to where yours looks for skills.

## Related work

Many have formalised the EVM, and this project learned from them. We read their
sources and papers but did not rebuild their proofs.

| Project | What it is |
|---|---|
| [KEVM](https://github.com/runtimeverification/evm-semantics), [evm-dafny](https://github.com/Consensys/evm-dafny), [eth-isabelle](https://github.com/pirapira/eth-isabelle), [EVMYulLean](https://github.com/NethermindEth/EVMYulLean) | Executable models of the whole EVM, to prove contracts with |
| [Verifereum](https://github.com/verifereum/verifereum), [Jaune](https://github.com/skbaek/jaune) | Models in HOL4 and Lean that pass the official tests |
| [rocq-of-rust](https://github.com/formal-land/rocq-of-rust) | Instructions of revm, proved equal to versions in Rocq |
| [eita](https://github.com/valeryz/eita-evm) | A fast EVM for every fork. Its opcodes in machine code, its gas and the effects of calls and transactions are proved in Lean against a spec that follows `execution-specs`. Its host, arithmetic in C and cryptography are trusted |
| [evm-asm](https://github.com/Verified-zkEVM/evm-asm) | Opcodes in RISC-V machine code, proved in Lean |
| [evm-interpreter-verified](https://github.com/yihuang/evm-interpreter-verified) | An interpreter in EVM bytecode, proved in Lean for most opcodes, without calls and gas |
| [rattlesnake](https://github.com/BastianMIllan/rattlesnake) | Not an EVM but Solana's virtual machine, also in Rattle, proved from start to end and compared with Agave |

We found no finished EVM that is proved, as a whole, to follow a specification
written apart from it, and this isn't one yet either. As far as we could find in
December 2026, it is the first EVM written in Rattle.

## Security

Don't use this for anything that matters. It is unfinished and unaudited, and the
proofs rest on a compiler and a proof assistant that are both new. Releases before
v0.3.0 have flaws that let anyone stall them, so don't use those. Please
report vulnerabilities in private, as [SECURITY.md](SECURITY.md) says.

### What production use would need

A proof says that the code does what our specification says. It doesn't make this ready for a
node that holds money. As far as we know, this is missing:

- **An audit by people who didn't write it,** first of `specs/` beside execution-specs, since a
  mistake there passes every proof.
- **Proofs of the five contracts** in `curves`. It is proved that they end and don't panic, but
  only tests say that a pairing comes out right.
- **A bound on time.** Nothing proves how long a block takes. Somebody who writes contracts for it
  can look for the slowest one. `tests/worst` times some, and there may be worse ones.
- **A tool chain that has been used for longer.** Rattle and AnTT are research previews. Rattle's
  front end isn't proved and has known bugs, and its compiler is an executable that you make
  yourself.
- **The rest of a node:** a state on disk instead of in memory, a way back to an earlier block, the
  network, and the interface to a consensus client.
- **A limit from outside.** A program that runs out of memory or stack dies, and a wait for a
  thread isn't proved to end. So it needs a process of its own, with a limit on time and memory,
  that something starts again.
- **Time beside a real node.** Run it for months next to another client on mainnet's blocks, and
  stop at the first difference. So far it has seen a few thousand blocks of public test networks.
- **The final rules of Amsterdam,** which may still change.

## Have a question?

Please open a GitHub issue for bugs, questions and ideas.

## Licence

[GNU General Public License, version 3](LICENSE). If you pass on a program that
contains these crates, you have to pass on its whole source code too, under the
same licence. That doesn't apply to programs that you only run yourself.
[THIRD_PARTY.md](THIRD_PARTY.md) names what this follows.
