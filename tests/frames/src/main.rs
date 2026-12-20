// Runs messages whose results Ethereum's own specification has worked out, and compares all that can be seen of them.
//
//     frames FILE
//
// `make.py` writes such a file, and has the block that all cases share.

use std::time::Instant;

use evm::{Env, Fork, Gas, Machine};
use precompiles::complete;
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
    let (fork, rest) = line.split_once(' ').expect("the first line starts with the fork");
    let n: Vec<U256> = rest.split(' ').map(number).collect();
    let mut hashes = Table::new();
    for block in 700..1000u64 {
        hashes.insert(U256::from_u64(block), U256::from_u64(block * 0x1_2345_6789));
    }
    Env {
        fork: if fork == "amsterdam" { Fork::Amsterdam } else { Fork::Osaka },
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
        blob_limit: 9,
        slot_number: n[10],
        hashes,
    }
}

fn flag(is: bool) -> char {
    if is { '1' } else { '0' }
}

fn words(text: &str) -> Vec<U256> {
    text.split(',').filter(|it| !it.is_empty()).map(number).collect()
}

/// The world before a case, from `ADDRESS:NONCE:BALANCE:CODE:KEY=VALUE,..` for each account
fn read_world(text: &str) -> World {
    let mut world = World::new();
    for account in text.split(';') {
        let parts: Vec<&str> = account.split(':').collect();
        let address = number(parts[0]);
        let nonce = number(parts[1]).to_u64().expect("a nonce fits 64 bits");
        world.set_account(address, Account::new(nonce, number(parts[2]), bytes(parts[3])));
        for slot in parts[4].split(',').filter(|it| !it.is_empty()) {
            let (key, value) = slot.split_once('=').expect("a slot is KEY=VALUE");
            world.start_storage(address, number(key), number(value));
        }
    }
    world
}

/// The gas of a case: what it is worth, and since Amsterdam what only new state can use
fn read_gas(text: &str) -> Gas {
    let (left, state) = text.split_once(',').expect("gas is LEFT,STATE");
    let small = |text| number(text).to_u64().expect("gas fits 64 bits");
    Gas::new(small(left), small(state))
}

/// What can be seen of one account, as `make.py` writes it
fn describe(world: &World, address: U256, failed: bool) -> String {
    let mut slots: Vec<String> = Vec::new();
    let mut flags = format!("{}{}", flag(world.is_warm(address)), flag(world.is_destroyed(address)));
    for key in 0..8 {
        slots.push(short(world.storage(address, U256::from_u64(key))));
        flags.push(flag(world.is_warm_slot(address, U256::from_u64(key))));
    }
    if failed {
        flags = "-".to_string();
    }
    let code = hex(world.code(address).bytes());
    let nonce = world.nonce(address);
    format!("{}:{nonce:x}:{}:{code}:{}:{flags}", short(address), short(world.balance(address)), slots.join(","))
}

fn logs(world: &World) -> String {
    let mut logs: Vec<String> = Vec::new();
    for log in world.tallies().logs() {
        let topics: Vec<String> = log.topics.iter().map(|topic| short(*topic)).collect();
        logs.push(format!("{}:{}:{}", short(log.address), topics.join(","), hex(&log.bytes)));
    }
    if logs.is_empty() { "-".to_string() } else { logs.join(";") }
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: frames FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let mut lines = text.lines();
    let env = read_env(lines.next().expect("the file is empty"));
    let sender = number("ee");
    let mut cases = 0;
    let mut wrong = 0;
    let mut nanos = 0;
    for line in lines {
        let parts: Vec<&str> = line.split(' ').collect();
        let (to, data, value) = (number(parts[0]), bytes(parts[1]), number(parts[3]));
        let mut world = read_world(parts[5]);
        let gas = read_gas(parts[2]);
        if parts[4] == "created" {
            world.start_creation(to);
        }
        world.warm_up(to);
        world.warm_up(sender);
        let start = Instant::now();
        let started = if parts[4] == "creates" {
            Machine::create(env.fork, &mut world, sender, to, value, data, gas)
        } else {
            Machine::call(env.fork, &mut world, sender, to, value, data, gas)
        };
        let ending = complete(started, &env, &mut world);
        nanos += start.elapsed().as_nanos() as usize;
        let wanted = parts[7..].join(" ");
        let accounts: Vec<String> = parts[12]
            .split(';')
            .map(|it| describe(&world, number(it.split(':').next().expect("an account has an address")), !ending.is_ok))
            .collect();
        let mut gas = format!("{:x}", ending.gas.left());
        if ending.is_ok && env.fork.is_amsterdam() {
            gas.push_str(&format!(",{:x},{:x}", ending.gas.state(), ending.gas.spilled()));
        }
        let (output, accounts) = (hex(&ending.output), accounts.join(";"));
        let found = if ending.is_ok {
            format!("ok {gas} {output} {:x} {} {accounts}", world.tallies().refund(), logs(&world))
        } else {
            let how = if parts[7] == "ok" { "fails" } else { parts[7] };
            format!("{how} {gas} {output} - - {accounts}")
        };
        cases += 1;
        if found != wanted {
            wrong += 1;
            if wrong <= 5 {
                println!("{}\n  wanted {wanted}\n  found  {found}", parts[..6].join(" "));
            }
        }
    }
    println!("{cases} messages, {wrong} of them differ from the specification, {} ns each", nanos / cases);
    if wrong > 0 {
        std::process::exit(1);
    }
}
