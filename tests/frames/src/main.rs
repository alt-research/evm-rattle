// Runs contracts whose results Ethereum's own specification has worked out, and compares all that can be seen of them.
//
//     frames FILE
//
// `make.py` writes such a file, and has the accounts and the block that each case starts from.

use std::rc::Rc;
use std::time::Instant;

use code::Code;
use evm::{Env, Frame, Outcome};
use tables::Table;
use word::U256;
use world::{Account, World};

fn digit(byte: u8) -> u8 {
    match byte {
        b'0'..=b'9' => byte - b'0',
        _ => byte - b'a' + 10,
    }
}

fn number(text: &str) -> U256 {
    let mut digits = [0u64; 4];
    let bytes = text.as_bytes();
    let mut place = 0;
    while place < bytes.len() {
        let value = digit(bytes[bytes.len() - 1 - place]);
        digits[place / 16] |= (value as u64) << (4 * (place % 16) as u32);
        place += 1;
    }
    U256::new(digits[0], digits[1], digits[2], digits[3])
}

fn bytes(text: &str) -> Vec<u8> {
    let mut found = Vec::new();
    if text != "-" {
        for pair in text.as_bytes().chunks(2) {
            found.push(digit(pair[0]) * 16 + digit(pair[1]));
        }
    }
    found
}

fn hex(bytes: &[u8]) -> String {
    let mut text = String::new();
    for byte in bytes {
        text.push_str(&format!("{byte:02x}"));
    }
    if text.is_empty() { "-".to_string() } else { text }
}

fn short(word: U256) -> String {
    let text = hex(&word.to_be_bytes());
    let rest = text.trim_start_matches('0');
    if rest.is_empty() { "0".to_string() } else { rest.to_string() }
}

fn read_env(line: &str) -> Env {
    let n: Vec<U256> = line.split(' ').map(number).collect();
    let mut hashes = Table::new();
    for block in 700..1000u64 {
        hashes.insert(U256::from_u64(block), U256::from_u64(block * 0x1_2345_6789));
    }
    Env {
        origin: n[0],
        gas_price: n[1],
        blobs: vec![U256::new(5, 0, 0, 1 << 56), U256::new(6, 0, 0, 1 << 56)],
        coinbase: n[3],
        timestamp: n[4],
        number: n[2],
        prev_randao: n[5],
        gas_limit: n[6],
        chain_id: n[7],
        base_fee: n[8],
        blob_base_fee: n[9],
        hashes,
    }
}

fn flag(is: bool) -> char {
    if is { '1' } else { '0' }
}

/// What can be seen of the world after a run that ended well, in the order that `make.py` uses
fn describe(world: &World, me: U256, known: &[U256]) -> String {
    let mut logs: Vec<String> = Vec::new();
    for log in world.tallies().logs() {
        let topics: Vec<String> = log.topics.iter().map(|topic| short(*topic)).collect();
        logs.push(format!("{}:{}:{}", short(log.address), topics.join(","), hex(&log.bytes)));
    }
    if logs.is_empty() {
        logs.push("-".to_string());
    }
    let mut slots: Vec<String> = Vec::new();
    let mut balances: Vec<String> = Vec::new();
    let mut flags = String::new();
    for address in known {
        balances.push(short(world.balance(*address)));
        flags.push(flag(world.is_warm(*address)));
    }
    for key in 0..8 {
        slots.push(short(world.storage(me, U256::from_u64(key))));
        flags.push(flag(world.is_warm_slot(me, U256::from_u64(key))));
    }
    for address in known {
        flags.push(flag(world.is_destroyed(*address)));
    }
    let refund = world.tallies().refund();
    format!("{refund:x} {} {} {} {flags}", logs.join(";"), slots.join(","), balances.join(","))
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: frames FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let mut lines = text.lines();
    let env = read_env(lines.next().expect("the file is empty"));
    let known = [
        number("aa00000000000000000000000000000000000000"),
        number("bb"),
        number("ffffffffffffffffffffffffffffffffffffffff"),
        number("dd00000000000000000000"),
        number("ee"),
    ];
    let me = known[0];
    let mut cases = 0;
    let mut wrong = 0;
    let mut nanos = 0;
    for line in lines {
        let parts: Vec<&str> = line.split(' ').collect();
        let code = bytes(parts[0]);
        let mut world = World::new();
        world.set_account(me, Account::new(1, U256::from_u64(1000), code.clone()));
        world.set_account(known[1], Account::new(1, U256::from_u64(5), bytes("6001600055600a60005260206000f3fe5b")));
        world.set_account(known[2], Account::new(0, U256::from_u64(7), Vec::new()));
        world.set_account(known[4], Account::new(3, U256::from_u64(1_000_000_000_000_000_000), Vec::new()));
        if parts[5] != "-" {
            for slot in parts[5].split(',') {
                let (key, value) = slot.split_once(':').expect("a slot is KEY:VALUE");
                world.start_storage(me, number(key), number(value));
            }
        }
        if parts[4].ends_with('1') {
            world.start_creation(me);
        }
        world.warm_up(me);
        world.warm_up(known[4]);
        let gas = number(parts[2]).to_u64().expect("gas fits 64 bits");
        let is_static = parts[4].starts_with('1');
        let mut frame =
            Frame::new(Rc::new(Code::new(code)), bytes(parts[1]), me, known[4], number(parts[3]), is_static, gas);
        let start = Instant::now();
        let outcome = frame.run(&env, &mut world);
        nanos += start.elapsed().as_nanos() as usize;
        let gas = frame.meter.gas();
        let found = match outcome {
            Outcome::GoesOn => "goes on".to_string(),
            Outcome::Leaves(op) => format!("wants to call, with {op:x}"),
            Outcome::Halts => "halt".to_string(),
            Outcome::Ends { is_ok: false, output } => format!("revert {gas:x} {}", hex(&output)),
            Outcome::Ends { is_ok: true, output } => {
                format!("ok {gas:x} {} {}", hex(&output), describe(&world, me, &known))
            }
        };
        cases += 1;
        let wanted = parts[7..].join(" ");
        if found != wanted {
            wrong += 1;
            if wrong <= 5 {
                println!("{}\n  wanted {wanted}\n  found  {found}", parts[..6].join(" "));
            }
        }
    }
    println!("{cases} contracts, {wrong} of them differ from the specification, {} ns each", nanos / cases);
    if wrong > 0 {
        std::process::exit(1);
    }
}
