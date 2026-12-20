<p align="center">
  <img src="docs/logo.svg" width="112" alt="" />
</p>

<h1 align="center">evm-rattle</h1>

<p align="center">
  <strong>An Ethereum Virtual Machine in Rattle, proved to do what its specification says, from opcodes to whole blocks</strong>
</p>

<p align="center">
  <a href="#formal-verification"><img src="https://img.shields.io/badge/opcodes_proved-149_of_149-brightgreen.svg" alt="Opcodes proved: 149 of 149"></a>
  <a href="#testing"><img src="https://img.shields.io/badge/official_tests-35%2C296_of_35%2C296-brightgreen.svg?logo=ethereum&logoColor=white" alt="Ethereum's official tests: 35,296 of 35,296 cases"></a>
  <a href="#testing"><img src="https://img.shields.io/badge/same_as_execution--specs-100%2C000_messages-627eea.svg?logo=ethereum&logoColor=white" alt="Same result as execution-specs on 100,000 random messages"></a>
  <a href="#security"><img src="https://img.shields.io/badge/status-research%2C_unaudited-orange.svg" alt="Status: research, unaudited"></a>
  <a href="#licence"><img src="https://img.shields.io/badge/license-GPL--3.0-blue.svg" alt="License: GPL-3.0"></a>
</p>

<p align="center">
  <a href="#opcodes"><img src="https://img.shields.io/badge/fork-Osaka-627eea.svg?logo=ethereum&logoColor=white" alt="Fork: Osaka"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/proofs_on-x86--64_Linux-555.svg?logo=linux&logoColor=white" alt="Proofs on x86-64 Linux"></a>
  <img src="https://img.shields.io/badge/dependencies-none-555.svg" alt="Dependencies: none">
  <img src="https://img.shields.io/badge/axioms_added-none-555.svg" alt="Axioms added: none">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> &middot;
  <a href="#opcodes">Opcodes</a> &middot;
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
[execution-specs](https://github.com/ethereum/execution-specs) for the Osaka
fork, function by function.

> [!WARNING]
> **This is an experiment, and not finished.** It runs whole blocks, with every
> opcode and every precompiled contract. It doesn't check signatures, headers or the
> roots of the state, and the contracts for pairings and for the curve BLS12-381 are
> tested but not proved. Nobody has audited it, and Rattle is itself a research
> preview with known holes.

## Highlights

- 🧮 **Proved to follow a specification, not only to be safe.** That holds for all
  149 opcodes, the table that picks one by its byte, the loop, and the frames that
  wait while others run.
- 🧾 **Whole transactions.** Which ones are valid, what they cost, access lists, blobs,
  delegations (EIP-7702), refunds and fees are proved to follow the specification too.
- 🧊 **Whole blocks.** The protocol's own calls at the start and the end, the
  transactions in order, and the withdrawals are proved to follow it as well. How many
  blobs fit is an input, so it also covers the forks BPO1 and BPO2 that mainnet had since.
- 🏁 **Passes Ethereum's official tests** for Osaka, BPO1 and BPO2: 14,639 transactions
  and 20,657 whole blocks. [Some blocks are left out](#testing), since we don't check headers.
- 🧩 **All 18 precompiled contracts.** Nine are proved: `ECRECOVER`, P-256 signatures,
  addition and multiplication on BN254, SHA-256, RIPEMD-160, modular exponentiation,
  BLAKE2 and the identity. The others are tested, with proved prices.
- 📖 **A specification you can read.** 2,130 lines. Comments name the functions in
  execution-specs that they follow, and the EIPs.
- ⚖️ **Compared with Ethereum's own.** 700,000 random transactions, 160,000 random blocks
  and 100,000 random messages give the same result here and in execution-specs.
- 🔐 **Keccak-256 included,** proved from the permutation up.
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
| ✅ Nine precompiled contracts, 0x01 to 0x07, 0x09 and 0x100, answer what our specification says, and all 18 take the gas that it says | **Proved** |
| 🧪 The other nine, which are pairings and all of BLS12-381, compute the right thing | **Tested** against execution-specs, also with the official inputs |
| ✅ A transaction is refused or runs as our specification says: its checks, what it pays, the message, the refund, the fees, and the accounts that it deletes | **Proved**. That the code ends is not, if it calls one of the nine contracts without a proof |
| ✅ A block is refused or applied as our specification says: the calls of EIP-4788 and EIP-2935, each transaction after the one before, the withdrawals, and the requests of EIP-7002 and EIP-7251 | **Proved**, with the same exception |
| ✅ When a frame fails, the world goes back to the last checkpoint, exactly | **Proved** |
| ✅ Nothing panics or runs forever: no opcode, and no run, since each turn uses gas up. The nine contracts without a proof aren't covered | **Proved** |
| ✅ By our specification, every message and every transaction comes to an outcome | **Proved** |
| ✅ The programs have no undefined behaviour, down to the executable | **Proved** |
| 🧪 Our specification says what Ethereum does | **Tested** with Ethereum's official tests and against execution-specs, and read beside it |
| ⏳ Signatures of transactions, RLP, headers, and the roots of state and receipts | Not here yet |

[SOUNDNESS.md](SOUNDNESS.md) says what each of these is worth.

### Is it proved against the EIPs?

No. The EIPs are prose and execution-specs is Python, so there is nothing formal to
prove against. The proofs are about our own specification, which follows both. If it
has the same mistake as the code, the proof is happy.

That happened. Our first version charged `EXTCODECOPY` 3 gas too much, in the code
and in the specification, and the proof passed. Only the comparison with
execution-specs showed it: 44 of the first 500 random contracts used more gas here
than there. The authors of [eita](https://github.com/valeryz/eita-evm) met this too.
Their proofs held, and the mistakes were in their specification.

## Quick start

You need x86-64 Linux, [Bazel](https://bazel.build) 9.3.1, and Rattle beside this
repository:

```sh
git clone https://github.com/anthropics/rattle
git -C rattle checkout 3237c1496
git clone https://github.com/jiayaoqijia/evm-rattle
```

Build Rattle's compiler first, as
[its README](https://github.com/anthropics/rattle/blob/main/rattle/README.md#bootstrapping)
says. That takes hours, but only once. Then build and prove everything here:

```sh
cd evm-rattle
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
| `STOP` `RETURN` `REVERT` `SELFDESTRUCT`, and every byte that is no opcode | ✅ |
| `CALL` `CALLCODE` `DELEGATECALL` `STATICCALL` `CREATE` `CREATE2` | ✅ |

## Precompiled contracts

| Address | Contract | Price and accepted sizes | Result |
|---|---|:---:|:---:|
| `0x02` `0x03` | SHA-256, RIPEMD-160 | ✅ | ✅ |
| `0x04` | Identity | ✅ | ✅ |
| `0x05` | Modular exponentiation, up to 1,024 bytes (EIP-7823, EIP-7883) | ✅ | ✅ |
| `0x09` | BLAKE2 compression | ✅ | ✅ |
| `0x01` `0x100` | ECRECOVER and P-256 signatures | ✅ | 🧪 |
| `0x06` to `0x08` | BN254: addition, multiplication, pairing | ✅ | 🧪 |
| `0x0a` | KZG point evaluation | ✅ | 🧪 |
| `0x0b` to `0x11` | BLS12-381 (EIP-2537) | ✅ | 🧪 |

✅ is proved, and 🧪 is tested. A contract of the second kind may fail, as far as the
proofs go. If it doesn't, it took the right price.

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
  eels -- "read side by side,<br/>and compared on<br/>100,000 messages" --> spec
  spec <== "proved equal,<br/>for every input" ==> code
  code -- "Rattle's compiler,<br/>proved free of<br/>undefined behaviour" --> exe
```

Rattle's tactics close most goals by themselves. The rest took about 10,700 lines of
lemmas, for 7,700 lines of code with its tests and 2,130 of specification. The crate `curves`,
2,300 lines, isn't counted, since only its safety is proved.

To see that the proofs notice mistakes, we planted some: `GT` in place of `LT`,
a jump without its condition, a wrong rotation and a wrong padding byte in
Keccak, a warm slot that survives a revert, an original value that outlives a
creation, a static call that sends ether, a failed call that keeps its changes,
one frame too many, a loop that stops early, wrong prices, swapped words in
BLAKE2, a sender whose nonce stays, a refund of more than a fifth, and a base fee that
goes to the block's author. Rattle refused each one.

Then we planted one in the code and the specification at once: a call with ether
lends 2,301 gas instead of 2,300. Every proof passed. The comparison below found
it at once, in 846 of 4,000 messages. That is why both are needed.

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
| [`tests/official`](tests/official) | whole transactions, with Ethereum's official state tests | 14,639 of 14,639 pass |
| [`tests/official`](tests/official) | whole blocks, with Ethereum's official blockchain tests | 20,657 of 20,657 pass |
| [`tests/official`](tests/official) `--random` | whole transactions in random blocks, with execution-specs | 240,000 blocks with 719,873 transactions, 0 failed |
| [`tests/official`](tests/official) `--random-blocks` | random whole blocks, with execution-specs | 164,000 blocks with 402,920 transactions, 0 failed |
| [`tests/frames`](tests/frames) | whole messages, with execution-specs | 100,000 messages, 0 differ |
| [`tests/contracts`](tests/contracts) | each precompiled contract, with execution-specs: 968 official inputs and 20,850 random ones, each with several amounts of gas | 31,186 cases, 0 differ |
| [`tests/words`](tests/words) | 24 operations on 256-bit words, with Python's integers | 96,000 cases, 0 wrong |
| [`keccak`](keccak), [`sha256`](sha256), [`ripemd160`](ripemd160), [`blake2`](blake2), [`modexp`](modexp) | known answers | all pass |

The official blocks are those for Osaka, BPO1 and BPO2, and for the changes between these
forks. 884 more are left out, with 25 state tests, because the block or transaction is
wrong in something that isn't here yet. Most have a header with the wrong excess blob
gas. Others have a bad signature, a wrong root or hash, or a bad deposit. 66 belong to
Prague, the fork before.

[CONTRIBUTING.md](CONTRIBUTING.md#testing) says how to run them all. There is no CI, to
save its cost. Run the build yourself before you rely on a commit.

## Design

An opcode is one step from a frame and a world to the next ones. A call or a
creation puts a new frame on top, and the one below waits:

```mermaid
flowchart TB
  op["byte at pc<br/>of the top frame"] --> table{"opcode table"}
  table -- "139 opcodes" --> step["pay gas, pop, work, push"]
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
| [`code/`](code) | A contract's code and where it may jump |
| [`memory/`](memory) | A frame's memory and gas |
| [`tables/`](tables) | Hash tables that a proof sees as functions, and the list of changes that undoes them |
| [`keccak/`](keccak) | Keccak-256 |
| [`world/`](world) | Accounts, storage, logs and refunds, with checkpoints to return to |
| [`evm/`](evm) | The stack, the opcodes, calls and creations, and the loop |
| [`sha256/`](sha256), [`ripemd160/`](ripemd160), [`blake2/`](blake2), [`modexp/`](modexp) | What four of the precompiled contracts compute |
| [`field/`](field), [`weierstrass/`](weierstrass) | Arithmetic modulo a prime, and the points of a curve over it |
| [`secp256k1/`](secp256k1), [`p256/`](p256), [`bn254/`](bn254) | What `ECRECOVER`, `P256VERIFY`, `ECADD` and `ECMUL` compute |
| [`curves/`](curves) | Pairings, and the curve BLS12-381. Tested, not proved |
| [`precompiles/`](precompiles) | The precompiled contracts with their prices, and messages from start to end |
| [`transactions/`](transactions) | Whole transactions: their checks, costs and fees |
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
  hashes["sha256, ripemd160,<br/>blake2, modexp, curves"] --> precompiles
  word --> field --> weierstrass --> points["secp256k1,<br/>p256, bn254"] --> precompiles
  evm --> precompiles
  precompiles --> transactions
  transactions --> blocks --> official["tests/official"]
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
/plugin marketplace add jiayaoqijia/evm-rattle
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
proofs rest on a compiler and a proof assistant that are both new. The hash
tables use a hash with a fixed seed, so someone who picks the keys can make them
slow. Please report vulnerabilities in private, as [SECURITY.md](SECURITY.md)
says.

## Have a question?

Please open a GitHub issue for bugs, questions and ideas.

## Licence

[GNU General Public License, version 3](LICENSE). If you pass on a program that
contains these crates, you have to pass on its whole source code too, under the
same licence. That doesn't apply to programs that you only run yourself.
[THIRD_PARTY.md](THIRD_PARTY.md) names what this follows.
