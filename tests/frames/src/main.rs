// Runs messages whose results Ethereum's own specification has worked out, and compares all that can be seen of them.
//
//     frames FILE
//
// `make.py` writes such a file, and has the block that all cases share.

use std::time::Instant;

use evm::{Env, Fork, Gas, Machine};
use lines::{bytes, hex, number, numbers, read_world, short, small};
use precompiles::complete;
use tables::Table;
use word::U256;
use world::World;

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

/// The gas of a case: what it is worth, and since Amsterdam what only new state can use
fn read_gas(text: &str) -> Gas {
    let (left, state) = text.split_once(',').expect("gas is LEFT,STATE");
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
