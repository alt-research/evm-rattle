// Runs transactions for `evm.py`, one after the other, each in a world of its own:
//
//     statetest [--json]
//
// Each line of standard input is a transaction, with the fields from `block` to `before` that `tests/official/lines.py`
// describes, but for the result and the logs. Its answer on standard output is a line with two of those fields: the
// result, and the accounts afterwards. With `--json`, the steps of the EVM come before it on standard error.

mod tracing;

use std::io::Write;

use lines::{hex, read_block, read_transaction, read_world, short};
use tracing::Tracer;
use transactions::{Receipt, Used, execute, execute_watched};
use word::U256;
use world::World;

fn show_result(receipt: Option<Receipt>) -> String {
    match receipt {
        None => "invalid".to_string(),
        Some(receipt) => {
            let how = if receipt.is_ok { "ok" } else { "fails" };
            format!("{how}:{:x}:{}", receipt.gas_used, hex(&receipt.output))
        }
    }
}

/// All accounts and slots, without those that are the same as none
fn show_world(world: &World) -> String {
    let zero = U256::from_u64(0);
    let mut accounts: Vec<String> = Vec::new();
    for address in world.addresses() {
        let mut slots: Vec<String> = Vec::new();
        for key in world.keys(address) {
            let value = world.storage(address, key);
            if !value.is(&zero) {
                slots.push(format!("{}={}", short(key), short(value)));
            }
        }
        if !world.is_empty(address) || !slots.is_empty() {
            let (nonce, balance) = (world.nonce(address), short(world.balance(address)));
            let code = hex(world.code(address).bytes());
            accounts.push(format!("{}:{nonce:x}:{balance}:{code}:{}", short(address), slots.join(",")));
        }
    }
    if accounts.is_empty() { "-".to_string() } else { accounts.join(";") }
}

fn main() {
    let is_traced = std::env::args().any(|argument| argument == "--json");
    for line in std::io::stdin().lines() {
        let line = line.expect("standard input can't be read");
        let fields: Vec<&str> = line.split(' ').collect();
        let mut env = read_block(fields[0], fields[1]);
        let mut world = read_world(fields[7]);
        let transaction = read_transaction(&fields[2..7]);
        let used = Used { gas: 0, state_gas: 0, blob_gas: 0 };
        let receipt = if is_traced {
            let mut tracer = Tracer::new();
            let receipt = execute_watched(&mut world, &mut env, &used, transaction, &mut tracer);
            tracer.finish();
            receipt
        } else {
            execute(&mut world, &mut env, &used, transaction)
        };
        let mut out = std::io::stdout();
        writeln!(out, "{} {}", show_result(receipt), show_world(&world)).expect("standard output can't be written");
        out.flush().expect("standard output can't be written");
    }
}
