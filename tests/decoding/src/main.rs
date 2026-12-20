// Reads signed transactions, and compares them with what Ethereum's own specification reads in the same bytes.
//
//     decoding FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use lines::{bytes, hex, short};
use signed::transaction;
use transactions::Transaction;
use word::U256;

fn join(texts: Vec<String>, by: &str) -> String {
    texts.join(by)
}

fn or_dash(word: Option<U256>) -> String {
    match word {
        Some(word) => short(word),
        None => "-".to_string(),
    }
}

fn numbers(words: &[U256]) -> String {
    join(words.iter().map(|it| short(*it)).collect(), ",")
}

/// The five fields that `tests/lines` reads
fn show(tx: &Transaction) -> String {
    let head = format!(
        "{},{:x},{:x},{},{},{},{},{}",
        short(tx.sender),
        tx.nonce,
        tx.gas,
        or_dash(tx.to),
        short(tx.value),
        short(tx.max_fee),
        short(tx.max_tip),
        or_dash(tx.chain_id),
    );
    let mut access = Vec::new();
    for it in &tx.access_list {
        access.push(format!("{}:{}", short(it.address), numbers(&it.keys)));
    }
    let access = if access.is_empty() { "-".to_string() } else { join(access, ";") };
    let blobs = match &tx.blobs {
        Some(it) => format!("{}:{}", short(it.max_fee), numbers(&it.hashes)),
        None => "-".to_string(),
    };
    let authorizations = match &tx.authorizations {
        Some(list) => {
            let mut all = Vec::new();
            for it in list {
                let authority = or_dash(it.authority);
                all.push(format!("{}:{}:{:x}:{}", short(it.chain_id), short(it.address), it.nonce, authority));
            }
            if all.is_empty() { ";".to_string() } else { join(all, ";") }
        }
        None => "-".to_string(),
    };
    format!("{head} {} {access} {blobs} {authorizations}", hex(&tx.input))
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: decoding FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let (mut cases, mut valid, mut wrong, mut nanos) = (0, 0, 0, 0);
    for line in text.lines() {
        let (encoded, wanted) = line.split_once(' ').expect("a line is BYTES TRANSACTION");
        let encoded = bytes(encoded);
        let start = Instant::now();
        let read = transaction(&encoded);
        nanos += start.elapsed().as_nanos();
        let found = match &read {
            Some(tx) => show(tx),
            None => "none".to_string(),
        };
        cases += 1;
        if wanted != "none" {
            valid += 1;
        }
        if found != wanted {
            wrong += 1;
            if wrong <= 5 {
                println!("{line}\n  found  {found}");
            }
        }
    }
    println!("{cases} cases, {valid} of them valid, {wrong} differ, {} ns each", nanos / cases.max(1));
    if wrong > 0 {
        std::process::exit(1);
    }
}
