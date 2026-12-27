//! Reads what the programs in `tests` get as text: numbers are hexadecimal, and `-` is nothing.
//! `tests/official/lines.py` describes blocks, transactions and accounts.

use evm::{Env, Fork};
use tables::Table;
use transactions::{Access, Authorization, Blobs, Transaction};
use word::U256;
use world::{Account, World};

fn digit(byte: u8) -> u8 {
    match byte {
        b'0'..=b'9' => byte - b'0',
        _ => byte - b'a' + 10,
    }
}

/// A number in hexadecimal
pub fn number(text: &str) -> U256 {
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

pub fn small(text: &str) -> u64 {
    number(text).to_u64().expect("a number with at most 64 bits")
}

pub fn maybe(text: &str) -> Option<U256> {
    if text == "-" { None } else { Some(number(text)) }
}

pub fn bytes(text: &str) -> Vec<u8> {
    let mut found = Vec::new();
    if text != "-" {
        for pair in text.as_bytes().chunks(2) {
            found.push(digit(pair[0]) * 16 + digit(pair[1]));
        }
    }
    found
}

/// The parts of a list, where `-` is one without any
pub fn parts(text: &str, by: char) -> Vec<&str> {
    if text == "-" { Vec::new() } else { text.split(by).filter(|it| !it.is_empty()).collect() }
}

pub fn numbers(text: &str) -> Vec<U256> {
    parts(text, ',').into_iter().map(number).collect()
}

pub fn hex(bytes: &[u8]) -> String {
    let mut text = String::new();
    for byte in bytes {
        text.push_str(&format!("{byte:02x}"));
    }
    if text.is_empty() { "-".to_string() } else { text }
}

/// A number in hexadecimal, without zeros in front
pub fn short(word: U256) -> String {
    let text = hex(&word.to_be_bytes());
    let rest = text.trim_start_matches('0');
    if rest.is_empty() { "0".to_string() } else { rest.to_string() }
}

/// A block from its number and so on, and the hashes of those before it
pub fn read_block(text: &str, hashes: &str) -> Env {
    let n = numbers(text);
    let is_amsterdam = n.len() > 9;
    let mut table = Table::new();
    for pair in parts(hashes, ',') {
        let (block, hash) = pair.split_once('=').expect("a hash is NUMBER=HASH");
        table.insert(number(block), number(hash));
    }
    Env {
        fork: if is_amsterdam { Fork::Amsterdam } else { Fork::Osaka },
        // These three are the transaction's.
        origin: U256::from_u64(0),
        gas_price: U256::from_u64(0),
        blobs: Vec::new(),
        number: n[0],
        timestamp: n[1],
        coinbase: n[2],
        gas_limit: n[3],
        base_fee: n[4],
        prev_randao: n[5],
        blob_base_fee: n[6],
        blob_limit: n[8].to_u64().expect("a small number") as u32,
        slot_number: if is_amsterdam { n[9] } else { U256::from_u64(0) },
        chain_id: n[7],
        hashes: table,
    }
}

/// The transaction from its five fields
pub fn read_transaction(fields: &[&str]) -> Transaction {
    let head: Vec<&str> = fields[0].split(',').collect();
    let mut access_list = Vec::new();
    for item in parts(fields[2], ';') {
        let (address, keys) = item.split_once(':').expect("an access is ADDRESS:KEYS");
        access_list.push(Access { address: number(address), keys: numbers(keys) });
    }
    let blobs = if fields[3] == "-" {
        None
    } else {
        let (max_fee, hashes) = fields[3].split_once(':').expect("blobs are MAX_FEE:HASHES");
        Some(Blobs { hashes: numbers(hashes), max_fee: number(max_fee) })
    };
    let authorizations = if fields[4] == "-" {
        None
    } else {
        let mut list = Vec::new();
        for item in parts(fields[4], ';') {
            let its: Vec<&str> = item.split(':').collect();
            list.push(Authorization {
                chain_id: number(its[0]),
                address: number(its[1]),
                nonce: small(its[2]),
                authority: maybe(its[3]),
            });
        }
        Some(list)
    };
    Transaction {
        sender: number(head[0]),
        nonce: small(head[1]),
        gas: small(head[2]),
        to: maybe(head[3]),
        value: number(head[4]),
        input: bytes(fields[1]),
        max_fee: number(head[5]),
        max_tip: number(head[6]),
        chain_id: maybe(head[7]),
        access_list,
        blobs,
        authorizations,
    }
}

/// The world from `ADDRESS:NONCE:BALANCE:CODE:KEY=VALUE,..` for each account. It leaves out slots that are 0, since
/// no state holds those.
pub fn read_world(text: &str) -> World {
    let mut world = World::new();
    for account in parts(text, ';') {
        let its: Vec<&str> = account.split(':').collect();
        let address = number(its[0]);
        world.set_account(address, Account::new(small(its[1]), number(its[2]), bytes(its[3])));
        for slot in parts(its[4], ',') {
            let (key, value) = slot.split_once('=').expect("a slot is KEY=VALUE");
            let value = number(value);
            if !value.is_zero() {
                world.start_storage(address, number(key), value);
            }
        }
    }
    world
}
