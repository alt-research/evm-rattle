---
name: evm-rattle
description: Run Ethereum contracts from a Rattle program with the evm-rattle crates - set up accounts and storage, give a contract its input and gas, run it, and read its output, gas, logs and storage. Use it when a Rattle project needs an EVM, 256-bit words or Keccak-256, or when someone wants to try a contract on the proved interpreter.
---

# Using evm-rattle

## What it can do today

It runs one message, a call or a creation, with all the calls and creations that this leads to.
There are no transactions and no RPC. There are no precompiled contracts either: when a
contract calls one, `run` stops with `Turn::Asks(address)`, and your program has to work out
the answer. The fork is Osaka. It is
research, and unaudited: say so to whoever wants to depend on it.

## Only to try a contract

```sh
bazel build //examples/run:run
bazel-bin/examples/run/run CODE [INPUT [GAS]]       # both in hexadecimal
```

CODE is what runs, not what a compiler gives for creation: for `solc`, take
`--bin-runtime`. The world is empty apart from the contract, and the block is all zeros. A call of
a precompiled contract ends the program, which names the address.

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
        "@evm_rattle//tables",
        "@evm_rattle//word",
        "@evm_rattle//world",
        "@rattle//library/std",
    ],
)
```

`src/main.rs`. This contract adds 1 to its slot 0, and returns nothing:

```rust
use evm::{Ending, Env, Machine, Turn};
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

    let (mut machine, mut turn) = Machine::call(&mut world, caller, contract, zero, Vec::new(), 100_000);
    let ending = loop {
        turn = match turn {
            Turn::GoesOn => machine.run(&env, &mut world),
            // No precompiled contracts: each call of one fails.
            Turn::Asks(_) => machine.finish(Ending { is_ok: false, gas: 0, output: Vec::new() }, &mut world),
            Turn::Done(ending) => break ending,
        };
    };
    let now = world.storage(contract, zero).to_u64();
    println!("ok: {}, gas left: {}, slot 0: {:?}", ending.is_ok, ending.gas, now);
}
```

Then:

```sh
bazel build //:my_app && bazel-bin/my_app
```

It prints `ok: true, gas left: 94990, slot 0: Some(42)`. The build proves your program free
of undefined behaviour too, and fails if it can't.

## What you have to take care of

- **Precompiled contracts.** After `Turn::Asks(address)`, read `machine.input()` and
  `machine.gas()`, work out the output and the gas that is left, and pass them to
  `machine.finish`. One that fails leaves no gas and no output. If you don't have a contract,
  stop, as the example program does. Saying that it failed, as above, isn't what Ethereum does.
- **Undoing.** `Machine` undoes what a failed call or creation did, also for the first message.
  Don't take a `checkpoint` of your own for that.
- **The transaction around it is yours:** its cost (21,000 and more), the refund, the nonce of the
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
