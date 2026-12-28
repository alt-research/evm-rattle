---
name: evm-rattle
description: Run Ethereum contracts, transactions and blocks from a Rattle program with the evm-rattle crates - set up accounts and storage, send a message, a whole transaction or a whole block, and read its output, gas, logs and storage. Use it when a Rattle project needs an EVM, 256-bit words or Keccak-256, or when someone wants to try a contract on the proved interpreter.
---

# Using evm-rattle

## What it can do today

It runs one message, a call or a creation, with all the calls and creations that this leads to, a whole transaction
with its checks and fees, or a whole block. The precompiled contracts are here too. It reads signed transactions
from their bytes and finds the sender, reads and hashes block headers, splits a block's bytes into its parts, finds
a block's deposits and hashes its requests, and computes the roots of a block's lists and of the state, and checks a
header against the one before it. `whole::apply` does all of that for a block's bytes. There
is no RPC. It knows two forks, Osaka and
Amsterdam, and `env.fork` says which. It is research, and unaudited: say so to whoever wants to depend on it.

## Only to try a contract

```sh
bazel build //examples/run:run
bazel-bin/examples/run/run CODE [INPUT [GAS]]       # both in hexadecimal
```

CODE is what runs, not what a compiler gives for creation: for `solc`, take
`--bin-runtime`. The world is empty apart from the contract, and the block is all zeros.

## In a program of your own

You need x86-64 Linux, Bazel 9.3.1, and three folders beside each other: `rattle` at the
commit that this repository's README names, `evm-rattle`, and yours.

`MODULE.bazel`:

```python
module(name = "my_app")

bazel_dep(name = "rattle")
local_path_override(module_name = "rattle", path = "../rattle/rattle")

bazel_dep(name = "evm_rattle")
local_path_override(module_name = "evm_rattle", path = "../evm-rattle")
```

`.bazelrc`:

```
build --incompatible_strict_action_env
build --sandbox_default_allow_network=false
```

`.bazelversion` is `9.3.1`. `BUILD.bazel`:

```python
load("@rattle//bazel:rules.bzl", "rattle_binary")

rattle_binary(
    name = "my_app",
    o3 = True,
    whole_program = True,
    deps = [
        "@evm_rattle//evm",
        "@evm_rattle//precompiles",
        "@evm_rattle//tables",
        "@evm_rattle//word",
        "@evm_rattle//world",
        "@rattle//library/std",
    ],
)
```

`src/main.rs`. This contract adds 1 to its slot 0, and returns nothing:

```rust
use evm::{Env, Fork, Gas, Machine};
use precompiles::complete;
use tables::Table;
use word::U256;
use world::{Account, World};

fn main() {
    let zero = U256::from_u64(0);
    let contract = U256::from_u64(0xc0de);
    let caller = U256::from_u64(0xca11e4);
    // PUSH0 SLOAD PUSH1 1 ADD PUSH0 SSTORE
    let code = vec![0x5f, 0x54, 0x60, 0x01, 0x01, 0x5f, 0x55];

    let mut world = World::new();
    world.set_account(contract, Account::new(1, zero, code));
    world.start_storage(contract, zero, U256::from_u64(41));
    world.warm_up(contract);
    world.warm_up(caller);

    let env = Env {
        fork: Fork::Osaka,
        origin: caller,
        gas_price: zero,
        blobs: Vec::new(),
        coinbase: zero,
        timestamp: zero,
        number: zero,
        prev_randao: zero,
        gas_limit: U256::from_u64(60_000_000),
        chain_id: U256::from_u64(1),
        base_fee: zero,
        blob_base_fee: U256::from_u64(1),
        blob_limit: 9,
        slot_number: zero,
        hashes: Table::new(),
    };

    let gas = Gas::new(100_000, 0);
    let start = Machine::call(Fork::Osaka, &mut world, caller, contract, zero, Vec::new(), gas);
    let ending = complete(start, &env, &mut world);
    let now = world.storage(contract, zero).to_u64();
    println!("ok: {}, gas left: {}, slot 0: {:?}", ending.is_ok, ending.gas.left(), now);
}
```

Then:

```sh
bazel build //:my_app && bazel-bin/my_app
```

It prints `ok: true, gas left: 94990, slot 0: Some(42)`. The build proves your program free
of undefined behaviour too, and fails if it can't.

## A whole transaction

Add `"@evm_rattle//transactions"` to the `deps`. This `src/main.rs` sends 5 wei to the contract above:

```rust
use evm::{Env, Fork};
use tables::Table;
use transactions::{Transaction, Used, execute};
use word::U256;
use world::{Account, World};

fn main() {
    let zero = U256::from_u64(0);
    let contract = U256::from_u64(0xc0de);
    let sender = U256::from_u64(0x5e4de4);
    // PUSH0 SLOAD PUSH1 1 ADD PUSH0 SSTORE
    let code = vec![0x5f, 0x54, 0x60, 0x01, 0x01, 0x5f, 0x55];

    let mut world = World::new();
    world.set_account(contract, Account::new(1, zero, code));
    world.set_account(sender, Account::new(0, U256::from_u64(1_000_000_000), Vec::new()));
    world.start_storage(contract, zero, U256::from_u64(41));

    let mut env = Env {
        fork: Fork::Osaka,
        origin: zero,
        gas_price: zero,
        blobs: Vec::new(),
        coinbase: U256::from_u64(0xc01bba5e),
        timestamp: zero,
        number: zero,
        prev_randao: zero,
        gas_limit: U256::from_u64(60_000_000),
        chain_id: U256::from_u64(1),
        base_fee: U256::from_u64(7),
        blob_base_fee: U256::from_u64(1),
        blob_limit: 9,
        slot_number: zero,
        hashes: Table::new(),
    };

    let transaction = Transaction {
        sender,
        nonce: 0,
        gas: 100_000,
        to: Some(contract),
        value: U256::from_u64(5),
        input: Vec::new(),
        max_fee: U256::from_u64(10),
        max_tip: U256::from_u64(1),
        chain_id: Some(U256::from_u64(1)),
        access_list: Vec::new(),
        blobs: None,
        authorizations: None,
    };

    let used = Used { gas: 0, state_gas: 0, blob_gas: 0 };
    match execute(&mut world, &mut env, &used, transaction) {
        None => println!("invalid"),
        Some(receipt) => {
            let now = world.storage(contract, zero).to_u64();
            let left = world.balance(sender).to_u64();
            println!("ok: {}, gas used: {}, slot 0: {:?}, balance: {:?}", receipt.is_ok, receipt.gas_used, now, left);
        }
    }
    world.next_transaction();
}
```

It prints `ok: true, gas used: 26010, slot 0: Some(42), balance: Some(999791915)`.

- **The signatures come first,** the transaction's own and those of its authorizations. `sender` and `authority` are
  what they give. The next section does that.
- **An invalid transaction** gives `None` and changes nothing.
- **Legacy transactions** have their gas price as `max_fee` and as `max_tip`.
- **The logs** are in `world.tallies()` until `world.next_transaction()`. Call that before the next
  transaction, and add `block_gas` and `state_gas` of the receipt, and the blobs' gas, to `used`.
- **`execute` warms accounts up by itself,** takes the fees, and deletes accounts.
- **The block's own work** isn't in `execute`: withdrawals, and the calls that the protocol makes.

## A signed transaction

Add `"@evm_rattle//signed"` to the `deps`. This makes a `Transaction` from the bytes that a wallet sends, such as those
that `eth_sendRawTransaction` takes:

```rust
match signed::transaction(&bytes) {
    None => println!("no valid transaction has these bytes"),
    Some(transaction) => println!("from {:?}", transaction.sender.to_be_bytes()),
}
```

- **All five types** work: legacy, with and without a chain (EIP-155), and EIPs 2930, 1559, 4844 and 7702. A blob
  transaction is without its blobs, as it is in a block.
- **`None`** means that the RLP, a size, the type or the signature is wrong. An authorization with a wrong signature is
  no mistake, and has `authority: None`.
- **What depends on the chain and the sender's account,** such as the chain's number, the nonce and the fees, `execute`
  checks.
- **To write RLP,** `@evm_rattle//rlp` has `put_number`, `put_fixed`, `put_string` and `put_list`.

## A root

Add `"@evm_rattle//trie"` to the `deps`. A block's header names its transactions and its withdrawals by the root of a
trie. `ordered_root` gives it, from each item's bytes in order:

```rust
let root: [u8; 32] = trie::ordered_root(&transactions);    // transactions: Vec<Vec<u8>>
```

- **A transaction's bytes** are as it is signed, with its type in front. A withdrawal's are its RLP.
- **For other keys,** `trie::root` takes entries. Each is `Entry { path: trie::nibbles(&key), value }`, the keys have to
  differ, and no value may be empty. For the state, the key is the Keccak-256 hash of the address or of the storage key.
- **It builds the whole trie each time.** For a trie that changes, with hashes for keys, use `trie::Kept`. It hashes
  only what has changed since the last root:

```rust
let mut kept = trie::Kept::new();
kept.put(trie::key_of(&hash), value);    // hash: [u8; 32], the Keccak-256 hash of the key
kept.remove(&trie::key_of(&other));
let root: [u8; 32] = kept.root();
```

## The root of the state

Add `"@evm_rattle//state"` to the `deps`. A block's header names the state after the block by a root:

```rust
let root: [u8; 32] = state::state_root(&world, &state::places(&world));
```

- **The world has to hold every account,** with all of its storage, not only what a block touches. Fill it with
  `set_account` and `start_storage`.
- **`places` lists** the accounts and storage keys of which the world knows anything: all of them and no other, in
  rising order, which is proved. `state_root` leaves out empty accounts and slots that hold 0, as Ethereum does.
- **`state::storage_root`** gives the root of one account's storage, from its keys.
- **It builds all tries each time,** so it is slow for a large state. After each block, use `next_root`. It gives the
  same root and hashes only what has changed since the last one. The first one still builds all tries:

```rust
let root: [u8; 32] = state::next_root(&mut world, 4);    // on up to 2^4 threads, if it has to go the long way
```

## A header

Add `"@evm_rattle//headers"` to the `deps`. `decode` reads a header from its bytes, `encode` writes one, and `hash`
gives the hash that names its block. Each takes whether the header has the two fields of Amsterdam:

```rust
let header: headers::Header = headers::decode(&bytes, false)?;    // false: a header of Osaka
let name: [u8; 32] = headers::hash(&header, false);
```

- **`decode` gives nothing** unless the bytes are a header of that fork and nothing else: each field with its size, in
  the shortest encoding, and no byte after the end.
- **The fields** are `U256`, and `bloom` and `extra` are bytes. In a header of Osaka, `access_list_hash` and
  `slot_number` are 0.
- **It doesn't check the header.** `chain::valid` does that, as the next section says.

## Whether a header may follow its parent

Add `"@evm_rattle//chain"` to the `deps`. `valid` checks a header against the one before it, as `validate_header` of
execution-specs does:

```rust
let schedule = chain::Schedule::osaka();    // or bpo1(), or bpo2(), which is also that of Amsterdam
match chain::valid(&schedule, false, &parent, &header) {    // false: the parent has the fields of Osaka
    Some(true) => {}
    Some(false) => return Err("the header can't follow its parent"),
    None => return Err("no answer"),
}
```

- **`None` is no answer,** and not "valid". It comes where the price of blob gas or the base fee is far above any
  real one. Treat it as a refusal.
- **`chain::base_fee`, `chain::excess` and `chain::blob_price`** give what the next header has to name. Each gives
  nothing in the same cases.
- **It checks the header alone:** not the block's transactions, and not the roots that the header names.

## The parts of a block

Add `"@evm_rattle//bodies"` to the `deps`. `decode` splits a block's bytes into its header, its transactions and its
withdrawals:

```rust
let body = bodies::decode(&bytes)?;                                   // None: these bytes aren't a block
let header = headers::decode(&bodies::listed(&body.header), false)?;  // true for a header of Amsterdam
for entry in &body.transactions {
    let transaction = signed::transaction(&bodies::sent(entry))?;     // None: not a transaction, or badly signed
}
```

- **`body.header`** has the encodings of the header's fields, without the list around them. `listed` puts the list
  around them, and those are the bytes that `headers::decode` and `headers::hash` take.
- **`sent(entry)`** gives a transaction's bytes as `signed` reads them and as the trie of transactions holds them.
  `withdrawal_bytes` does the same for a withdrawal.
- **It doesn't look into the header or into a legacy transaction.** So `decode` can give a block whose header or
  whose transaction is then refused.
- **A block with ommers** gives `None`. There are none since the Merge.

## A whole block from its bytes

Add `"@evm_rattle//whole"`, `"@evm_rattle//chain"`, `"@evm_rattle//headers"` and `"@evm_rattle//tables"` to the
`deps`. `apply` reads a block's bytes, checks its header against the one before, runs it in `world`, and compares all
that the header says with what came of it:

```rust
use chain::Schedule;
use whole::{Rules, apply};

let rules = Rules {
    fork: Fork::Osaka,
    parent_is_amsterdam: false,        // which fields the header before has
    schedule: Schedule::bpo2(),        // blobs: osaka(), bpo1() or bpo2(), which is also Amsterdam's
    chain_id: U256::from_u64(1),
};
let mut hashes = Table::new();         // the hashes of the 256 blocks before, by their numbers
hashes.insert(parent.number, U256::read(&headers::hash(&parent, false), 0));
match apply(&mut world, &rules, &parent, hashes, &bytes) {
    Some(header) => println!("valid, and its number is {:?}", header.number.to_u64()),
    None => println!("invalid"),       // and `world` is of no use any more
}
```

- **`world`** is what the block before has left, with the system contracts, as for `execute_block`. `apply` doesn't
  compare it with `parent.state_root`. If you have loaded it from somewhere, compare `state::state_root` with that once.
- **`parent`** has to be a header that you trust, from `apply` or from `headers::decode`. `SOUNDNESS.md` lists all that
  is left to the caller.
- **What it accepts is proved valid**: `specs.Accepted` in `whole/specs/Lib.antt` holds of every header that it gives.
  It is proved to accept every valid block too, with two exceptions: blocks that ask one of the five contracts
  without a proof, and blob gas at 2^192 wei or more.
- **Which fork a block has** is yours to say: on mainnet the block's time decides it. The same goes for the schedule.
- **It may not return.** Waiting for another thread isn't proved to end, and no time is promised for a block. Where the
  bytes come from strangers, run it in a process of its own, with a limit on time and memory.
- **More threads**: `apply_ahead(&crew, ..)` takes a `whole::Crew` in front of the other arguments. Make one with
  `Crew::new(threads)` and keep it for all blocks, since its threads stay alive. They find who signed the transactions
  and run them ahead. The block takes over what a transaction did there if all that it looked at is still the same, and
  runs it again if not. What comes out is the same. One thread less than the processor has cores is a good number. With one or two cores, use
  `apply`. Blocks that use less than 4,000,000 gas aren't run ahead.

## What a block asks of the beacon chain

Add `"@evm_rattle//requests"` to the `deps`. A header names the hash of the block's requests (EIP-7685): the deposits
in its logs (EIP-6110), and what the protocol's contracts answer, which `execute_block` returns.

```rust
let mut logs = Vec::new();                           // all logs of the block, in their order
for it in &outcome.results {
    for log in &it.logs {
        logs.push(Log { address: log.address, topics: log.topics.clone(), bytes: log.bytes.clone() });
    }
}
let deposits = requests::deposits(&logs)?;           // None: a deposit's log of another shape: an invalid block
let hash = requests::requests_hash(&deposits, &outcome.requests);
```

- **`deposits`** takes only the logs of the deposit contract of mainnet whose first topic is the deposit's event.
- **`requests_hash`** takes fewer than 255 answers. Osaka has two and Amsterdam four.
- Comparing the hash with the header's `requests_hash` is yours.

## Receipts

Add `"@evm_rattle//receipts"` to the `deps`. A block's header also names the root of its receipts, and a filter of all
its logs. Both come from what `execute_block` returns:

```rust
let (mut encoded, mut logs, mut gas) = (Vec::new(), Vec::new(), 0);
for (kind, it) in kinds.iter().zip(&outcome.results) {    // kinds: each transaction's type, 0 to 4
    gas += it.receipt.gas_used;
    encoded.push(receipts::receipt(*kind, it.receipt.is_ok, U256::from_u64(gas), &it.logs));
    for log in &it.logs {
        logs.push(Log { address: log.address, topics: log.topics.clone(), bytes: log.bytes.clone() });
    }
}
let root: [u8; 32] = trie::ordered_root(&encoded);
let filter: [u8; 256] = receipts::bloom(&logs);
```

- **The gas** in a receipt is what the block's transactions have used up to and with this one.
- **The type** is the first byte of a signed transaction, and 0 for a legacy one, whose first byte is 0xc0 or more.

## A whole block

Add `"@evm_rattle//blocks"` to the `deps`. `env` is as above, and `world` is what the block before has left:

```rust
use blocks::{Block, Withdrawal, execute_block};

let block = Block {
    parent_hash,                 // the hash of the block before
    beacon_root,                 // the header's parent_beacon_block_root
    transactions: vec![transaction],
    withdrawals: vec![Withdrawal { address: sender, amount: 3 }],     // 3 * 10^9 wei
};
match execute_block(&mut world, &mut env, block) {
    None => println!("invalid"),
    Some(outcome) => {
        for it in &outcome.results {
            println!("{} gas, {} logs", it.receipt.gas_used, it.logs.len());
        }
    }
}
```

- **An invalid block** gives `None`, and the world is then of no use. Keep another if you need the one before.
- **The contracts of EIP-7002 and EIP-7251 have to be in the world**, with their code, and in Amsterdam the two of
  EIP-8282. Without them every block is invalid. The calls of EIP-4788 and EIP-2935 do nothing if their contracts are
  missing.
- **In Amsterdam,** `outcome.accesses` is the block's access list (EIP-7928). Comparing its hash with the header's is
  yours.
- **Yours:** the header with its hashes and roots, `base_fee` and `blob_base_fee`, and the deposits, which
  `requests::deposits` finds in the logs (EIP-6110).

## Which fork

Set `fork: Fork::Osaka` or `fork: Fork::Amsterdam` in `Env`, and give `Machine::call` and `Machine::create` the same one.
`blob_limit` is how many blobs fit in a block: 9 in Osaka, 15 since BPO1, and 21 since BPO2 and in Amsterdam.

Amsterdam pays for new state with gas of its own. `Gas::new(left, state)` has `left` for work and `state` for new state,
which takes from `left` once `state` is used up. In Osaka, `state` is 0. `slot_number` is what `SLOTNUM` gives, and only
Amsterdam has that opcode.

## See each opcode

To trace or debug a run, write a type that implements `evm::Watch`. The proved loop calls its `step` before each opcode.
`machine` shows `pc()`, `op()`, `gas()`, `stack()` from the bottom up, `depth()` and `input()`:

```rust
use evm::{Machine, Watch};

struct Printer;

impl Watch for Printer {
    fn step(&mut self, machine: &Machine) {
        println!("{} {:02x?} {}", machine.pc(), machine.op(), machine.gas());
    }
}
```

Then call `complete_watched(start, &env, &mut world, &mut Printer)` or, for a transaction,
`execute_watched(&mut world, &mut env, &used, transaction, &mut Printer)`. They are proved to come to the same as
`complete` and `execute`. For transactions, `Watch` also has `start` with the message's gas, and `end` with its ending.
A run that is watched takes longer, since it goes opcode by opcode. If yours needs only `start` and `end`, let its
`sees_steps` give `false`.

[`tests/statetest`](../../tests/statetest) writes traces in the format of EIP-3155, and compares them with
execution-specs.

## What you have to take care of

This is for messages that you send without a transaction around them.

- **Your own precompiled contracts.** `complete` answers those of Ethereum. To add some, write the
  loop yourself: `machine.run(env, world, &mut ())` stops with `Turn::Asks(address)`, and then
  `machine.reply` takes what the contract answered. `precompiles/src/run.rt` shows it, with
  `answer` for the others.
- **Undoing.** `Machine` undoes what a failed call or creation did, also for the first message.
  Don't take a `checkpoint` of your own for that.
- **What a transaction does is yours:** its cost (21,000 and more), the refund, the nonce of the
  sender, the fee, and deleting the accounts in `world.is_destroyed`.
- **To create a contract**, take its address from `created_address(creator, nonce)`, with the nonce
  from before the transaction, and start with `Machine::create`.
- **`start_storage`** gives a slot its value from before the transaction, with no
  checkpoint open. `set_storage` writes during one, which changes what `SSTORE` costs.
- **`warm_up`** the sender, the contract, the coinbase and the access list, as a transaction
  does. Otherwise they cost more.
- **Addresses** are `U256` below 2^160. Don't put code at those of precompiled contracts, 1 to 0x11
  and 0x100.
- **No empty accounts.** An account with no nonce, balance or code counts as absent.

## Proving something about your program

A contract of yours can use what `Machine::run` promises: see its `ensures` in
`evm/src/machine.rt`, and `specs.machines.turns` in `evm/specs/Machines.antt`. Claims about one opcode are easier: each
function in `evm/src` promises what the function of the same name in `evm/specs` says.
