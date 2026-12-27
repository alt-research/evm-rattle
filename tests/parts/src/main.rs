// Reads blocks from their bytes, and compares them with what Ethereum's own specification reads.
//
//     parts FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use bodies::{decode, listed, sent, withdrawal_bytes, Body, Entry};
use lines::{bytes, short};

fn plain(all: &[u8]) -> String {
    all.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn or_none(all: Vec<String>) -> String {
    if all.is_empty() { "-".to_string() } else { all.join(",") }
}

fn show_entry(it: &Entry) -> String {
    let sent = sent(it);
    if !it.is_typed {
        format!("l{}", plain(&sent))
    } else if sent.is_empty() && !it.bytes.is_empty() {
        format!("x{}", plain(&it.bytes))
    } else {
        format!("t{}", plain(&sent))
    }
}

fn show(body: &Body) -> String {
    let transactions = body.transactions.iter().map(show_entry);
    let withdrawals = body.withdrawals.iter().map(|it| {
        let numbers = [it.index, it.validator, it.address, it.amount].map(short).join(":");
        format!("{numbers}:{}", plain(&withdrawal_bytes(it)))
    });
    format!("{} {} {}", plain(&listed(&body.header)), or_none(transactions.collect()), or_none(withdrawals.collect()))
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: parts FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let (mut cases, mut valid, mut wrong, mut nanos) = (0u128, 0, 0, 0);
    for line in text.lines() {
        let (encoded, wanted) = line.split_once(' ').expect("a line is BYTES BLOCK");
        let encoded = bytes(encoded);
        let start = Instant::now();
        let body = decode(&encoded);
        nanos += start.elapsed().as_nanos();
        let found = match &body {
            Some(body) => show(body),
            None => "none".to_string(),
        };
        cases += 1;
        valid += body.is_some() as u64;
        if found != wanted {
            wrong += 1;
            if wrong <= 5 {
                println!("{}\n  wanted {wanted}\n  found  {found}", plain(&encoded));
            }
        }
    }
    println!("{cases} cases, {valid} of them blocks, {wrong} differ, {} ns each", nanos / cases.max(1));
    if wrong > 0 {
        std::process::exit(1);
    }
}
