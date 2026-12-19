// Runs a contract in an empty world:
//
//     run CODE [INPUT [GAS]]
//
// CODE and INPUT are in hexadecimal. The precompiled contracts aren't here yet, so a call of one stops the run.

use evm::{Env, Machine, Turn};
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
    world.set_account(me, Account::new(1, U256::from_u64(0), code));
    world.warm_up(me);
    world.warm_up(caller);
    let (mut machine, mut turn) = Machine::call(&mut world, caller, me, U256::from_u64(0), input, gas);
    if let Turn::GoesOn = turn {
        turn = machine.run(&env(), &mut world);
    }
    match turn {
        Turn::GoesOn => println!("still running"),
        Turn::Asks(address) => println!("calls the precompiled contract at {}", hex(&address.to_be_bytes())),
        Turn::Done(ending) => {
            let used = gas - ending.gas;
            let how = if ending.is_ok { "ended" } else if used == gas { "stopped by an error" } else { "reverted" };
            let logs = world.tallies().logs().len();
            println!("{how}, {used} gas used, {logs} logs, output {}", hex(&ending.output));
        }
    }
}
