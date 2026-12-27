// Times the state's root after a change to one slot of a contract that has very many.
//
//     tries COUNT
//
// Whoever chooses a contract's keys can choose their hashes too, for a few tries each. So the hashes of all keys may
// begin alike, or a contract may have had very many slots that are empty again.

use std::time::Instant;

use keccak::keccak256;
use word::U256;
use world::{Account, World};

fn milli(start: Instant) -> f64 {
    start.elapsed().as_nanos() as f64 / 1e6
}

/// The next change and its root, as at the end of a block
fn change(world: &mut World, address: U256, key: U256, value: u64) -> f64 {
    world.next_block();
    world.set_storage(address, key, U256::from_u64(value));
    world.note_changes(1);
    world.next_transaction();
    let start = Instant::now();
    assert!(world.root().is_some());
    milli(start)
}

fn main() {
    let count: usize = std::env::args().nth(1).expect("usage: tries COUNT").parse().expect("COUNT is a number");
    let address = U256::from_u64(0xc0de);
    println!("{:34} {:>12} {:>16} {:>14}", "storage", "first ms", "one change ms", "emptied ms");
    for (name, alike) in [("any keys", 0usize), ("hashes that begin with 0", 1), ("hashes that begin with 00", 2)] {
        let mut keys = Vec::new();
        let mut number = 0u64;
        while keys.len() < count {
            let key = U256::from_u64(number);
            let hash = keccak256(&key.to_be_bytes());
            if alike == 0 || hash[0] < 16 && (alike == 1 || hash[0] == 0) {
                keys.push(key);
            }
            number += 1;
        }
        let mut world = World::new();
        world.set_account(address, Account::new(1, U256::from_u64(1), vec![0]));
        for key in &keys {
            world.set_storage(address, *key, U256::from_u64(1));
        }
        world.note_changes(1);
        world.next_transaction();
        let start = Instant::now();
        assert!(world.root().is_some());
        let first = milli(start);
        let mut one = f64::MAX;
        for value in 2..5u64 {
            let time = change(&mut world, address, keys[0], value);
            one = if time < one { time } else { one };
        }
        // Now all but one slot are given up.
        world.next_block();
        for key in &keys[1..] {
            world.set_storage(address, *key, U256::from_u64(0));
        }
        world.note_changes(1);
        world.next_transaction();
        assert!(world.root().is_some());
        let mut emptied = f64::MAX;
        for value in 5..8u64 {
            let time = change(&mut world, address, keys[0], value);
            emptied = if time < emptied { time } else { emptied };
        }
        println!("{name:34} {first:>12.2} {one:>16.3} {emptied:>14.3}");
    }
}
