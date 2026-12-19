---
name: evm-rattle
description: Run Ethereum contracts from a Rattle program with the evm-rattle crates - set up accounts and storage, give a contract its input and gas, run it, and read its output, gas, logs and storage. Use it when a Rattle project needs an EVM, 256-bit words or Keccak-256, or when someone wants to try a contract on the proved interpreter.
---

# Using evm-rattle

## What it can do today

It runs one contract that doesn't call or create another. `CALL`, `CALLCODE`,
`DELEGATECALL`, `STATICCALL`, `CREATE` and `CREATE2` end the run with `Outcome::Leaves`.
There are no precompiled contracts, no transactions and no RPC. The fork is Osaka. It is
research, and unaudited: say so to whoever wants to depend on it.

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
        "@evm_rattle//code",
        "@evm_rattle//evm",
        "@evm_rattle//tables",
        "@evm_rattle//word",
        "@evm_rattle//world",
        "@rattle//library/std",
    ],
)
```

`src/main.rs`. This contract adds 1 to its slot 0, and returns nothing:

```rust
use std::rc::Rc;

use code::Code;
use evm::{Env, Frame, Outcome};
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
    world.set_account(contract, Account::new(1, zero, code.clone()));
    world.start_storage(contract, zero, U256::from_u64(41));
    world.warm_up(contract);

    let env = Env {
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
        hashes: Table::new(),
    };

    world.checkpoint();
    let mut frame = Frame::new(Rc::new(Code::new(code)), Vec::new(), contract, caller, zero, false, 100_000);
    let outcome = frame.run(&env, &mut world);
    let is_ok = matches!(outcome, Outcome::Ends { is_ok: true, .. });
    if is_ok {
        world.commit();
    } else {
        world.revert();
    }
    let now = world.storage(contract, zero).to_u64();
    println!("ok: {is_ok}, gas left: {}, slot 0: {:?}", frame.meter.gas(), now);
}
```

Then:

```sh
bazel build //:my_app && bazel-bin/my_app
```

It prints `ok: true, gas left: 94990, slot 0: Some(42)`. The build proves your program free
of undefined behaviour too, and fails if it can't.

## What you have to take care of

- **Undo a failed run yourself.** `run` leaves the world as the failing opcode found it.
  Take a `checkpoint` first, then `commit` after success, and `revert` after `Halts` or an
  `Ends` with `is_ok: false`.
- **Gas.** After `Halts`, count all gas as used, whatever `frame.meter.gas()` says. The cost
  of a transaction itself (21,000 and more) and the refund are yours to work out.
- **`start_storage`** gives a slot its value from before the transaction, with no
  checkpoint open. `set_storage` writes during one, which changes what `SSTORE` costs.
- **`warm_up`** the sender, the contract, the coinbase and the access list, as a transaction
  does. Otherwise they cost more.
- **Addresses** are `U256` below 2^160.
- **No empty accounts.** An account with no nonce, balance or code counts as absent.

## Proving something about your program

A contract of yours can use what `run` promises: see its `ensures` in `evm/src/running.rt`, and
`specs.running.steps` in `evm/specs/Running.antt`. Claims about one opcode are easier: each
function in `evm/src` promises what the function of the same name in `evm/specs` says.
