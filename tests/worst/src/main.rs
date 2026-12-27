// Times contracts that try to make the EVM work as long as they can for their gas.
//
//     worst FILE [NAME [FORK [COUNT]]]
//
// `make.py` writes such a file. Each line is NAME GAS CODE INPUT ACCOUNTS, where ACCOUNTS is a list of ADDRESS:CODE,
// and all of it is in hexadecimal but for the gas. With a NAME, only the contracts whose names start with it run.
// FORK is osaka or amsterdam. COUNT is how many transactions of one block call the contract, 1 if it isn't given: 12 of
// them fill a block of 200 million gas, and then the most memory that the program had counts, too.

use std::time::Instant;

use evm::{Env, Fork, Gas, Machine};
use precompiles::complete;
use tables::Table;
use word::U256;
use world::{Account, World};

/// How often each contract runs. The fastest time counts.
const TIMES: usize = 3;

fn digit(byte: u8) -> u8 {
    match byte {
        b'0'..=b'9' => byte - b'0',
        b'a'..=b'f' => byte - b'a' + 10,
        _ => panic!("a line has something that isn't a hexadecimal digit"),
    }
}

fn bytes(text: &str) -> Vec<u8> {
    let mut found = Vec::new();
    for pair in text.as_bytes().chunks(2) {
        found.push(digit(pair[0]) * 16 + digit(pair[1]));
    }
    found
}

fn env(fork: Fork) -> Env {
    let zero = U256::from_u64(0);
    let mut hashes = Table::new();
    for block in 700..1000u64 {
        hashes.insert(U256::from_u64(block), U256::from_u64(block * 0x1_2345_6789));
    }
    Env {
        fork,
        origin: U256::from_u64(0xca11e4),
        gas_price: zero,
        blobs: Vec::new(),
        coinbase: zero,
        timestamp: zero,
        number: U256::from_u64(1000),
        prev_randao: zero,
        gas_limit: U256::from_u64(200_000_000),
        chain_id: U256::from_u64(1),
        base_fee: zero,
        blob_base_fee: U256::from_u64(1),
        blob_limit: 9,
        slot_number: zero,
        hashes,
    }
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: worst FILE [NAME [FORK [COUNT]]]");
    let only = std::env::args().nth(2).unwrap_or(String::new());
    let fork = match std::env::args().nth(3).as_deref() {
        None | Some("osaka") => Fork::Osaka,
        Some("amsterdam") => Fork::Amsterdam,
        Some(_) => panic!("FORK is osaka or amsterdam"),
    };
    let count: u64 = std::env::args().nth(4).map_or(1, |it| it.parse().expect("COUNT is a number"));
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    println!("{:28} {:>10} {:>9} {:>8} {:>9}", "contract", "gas", "ms", "ns/gas", "root ms");
    for line in text.lines() {
        let fields: Vec<&str> = line.split(' ').collect();
        assert!(fields.len() == 5, "a line is NAME GAS CODE INPUT ACCOUNTS");
        if !fields[0].starts_with(&only) {
            continue;
        }
        let gas: u64 = fields[1].parse().expect("the gas is a number");
        let (mut best, mut best_root, mut used) = (u128::MAX, u128::MAX, 0);
        for _ in 0..TIMES {
            let me = U256::from_u64(0xc0de);
            let caller = U256::from_u64(0xca11e4);
            let mut world = World::new();
            let rich = U256::new(0, 1 << 40, 0, 0);
            world.set_account(me, Account::new(1, rich, bytes(fields[2])));
            for account in fields[4].split(',') {
                if let Some((address, code)) = account.split_once(':') {
                    let address = U256::read_padded(&bytes(address), U256::from_u64(0));
                    world.set_account(address, Account::new(1, rich, bytes(code)));
                }
            }
            let _ = world.root();
            world.next_block();
            let env = env(fork);
            used = 0;
            let start = Instant::now();
            for index in 1..count + 1 {
                world.warm_up(me);
                world.warm_up(caller);
                let input = bytes(fields[3]);
                let first = Machine::call(fork, &mut world, caller, me, U256::from_u64(0), input, Gas::new(gas, 0));
                used += gas - complete(first, &env, &mut world).gas.left();
                if index < count {
                    world.note_changes(index);
                    world.next_transaction();
                }
            }
            let nanos = start.elapsed().as_nanos();
            let start = Instant::now();
            world.note_changes(count);
            world.next_transaction();
            let _ = world.root();
            let root = start.elapsed().as_nanos();
            best = if nanos < best { nanos } else { best };
            best_root = if root < best_root { root } else { best_root };
        }
        let milli = |nanos: u128| nanos as f64 / 1e6;
        println!(
            "{:28} {used:>10} {:>9.2} {:>8.2} {:>9.2}",
            fields[0], milli(best), best as f64 / used as f64, milli(best_root),
        );
    }
}
