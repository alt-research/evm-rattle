// Runs a contract in an empty world:
//
//     run CODE [INPUT [GAS]]
//
// CODE and INPUT are in hexadecimal. A contract that calls or creates another stops there, since `evm` can't do that yet.

use std::rc::Rc;

use code::Code;
use evm::{Env, Frame, Outcome};
use tables::Table;
use word::U256;
use world::{Account, World};

fn digit(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        b'A'..=b'F' => Some(byte - b'A' + 10),
        _ => None,
    }
}

fn bytes(text: &str) -> Option<Vec<u8>> {
    let digits = text.strip_prefix("0x").unwrap_or(text).as_bytes();
    if digits.len() % 2 != 0 {
        return None;
    }
    let mut found = Vec::new();
    for pair in digits.chunks(2) {
        found.push(digit(pair[0])? * 16 + digit(pair[1])?);
    }
    Some(found)
}

fn hex(bytes: &[u8]) -> String {
    let mut text = String::from("0x");
    for byte in bytes {
        text.push_str(&format!("{byte:02x}"));
    }
    text
}

fn env() -> Env {
    let zero = U256::from_u64(0);
    Env {
        origin: U256::from_u64(0xca11e4),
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
    }
}

fn main() {
    let usage = "usage: run CODE [INPUT [GAS]], with CODE and INPUT in hexadecimal";
    let args: Vec<String> = std::env::args().collect();
    let code = args.get(1).and_then(|text| bytes(text)).expect(usage);
    let input = args.get(2).map_or(Some(Vec::new()), |text| bytes(text)).expect(usage);
    let gas: u64 = args.get(3).map_or(Some(30_000_000), |text| text.parse().ok()).expect(usage);

    let me = U256::from_u64(0xc0de);
    let caller = U256::from_u64(0xca11e4);
    let mut world = World::new();
    world.set_account(me, Account::new(1, U256::from_u64(0), code.clone()));
    world.warm_up(me);
    let mut frame = Frame::new(Rc::new(Code::new(code)), input, me, caller, U256::from_u64(0), false, gas);
    let outcome = frame.run(&env(), &mut world);
    let used = gas - frame.meter.gas();
    match outcome {
        Outcome::GoesOn => println!("still running"),
        Outcome::Halts => println!("stopped by an error, all {gas} gas used"),
        Outcome::Leaves(op) => println!("wants to call or create a contract (opcode {op:#04x}), which isn't here yet"),
        Outcome::Ends { is_ok, output } => {
            let how = if is_ok { "ended" } else { "reverted" };
            println!("{how}, {used} gas used, {} logs, output {}", world.tallies().logs().len(), hex(&output));
        }
    }
}
