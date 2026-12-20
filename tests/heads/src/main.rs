// Reads block headers from their bytes, and compares them with what Ethereum's own specification reads.
//
//     heads FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use headers::{decode, encode, hash, Header};
use lines::{bytes, hex, short};

fn show(header: &Header, is_amsterdam: bool) -> String {
    let numbers = |all: &[word::U256]| all.iter().map(|it| short(*it)).collect::<Vec<String>>().join(",");
    [
        hex(&hash(header, is_amsterdam)),
        numbers(&[
            header.parent_hash, header.ommers_hash, header.coinbase, header.state_root, header.transactions_root,
            header.receipts_root,
        ]),
        hex(&header.bloom),
        numbers(&[header.difficulty, header.number, header.gas_limit, header.gas_used, header.timestamp]),
        hex(&header.extra),
        numbers(&[
            header.prev_randao, header.nonce, header.base_fee, header.withdrawals_root, header.blob_gas_used,
            header.excess_blob_gas, header.beacon_root, header.requests_hash, header.access_list_hash,
            header.slot_number,
        ]),
    ]
    .join(",")
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: heads FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let (mut cases, mut valid, mut wrong, mut nanos) = (0u128, 0, 0, 0);
    for line in text.lines() {
        let fields: Vec<&str> = line.split(' ').collect();
        assert!(fields.len() == 3, "a line is FORK BYTES HEADER");
        let is_amsterdam = fields[0] == "amsterdam";
        let encoded = bytes(fields[1]);
        let start = Instant::now();
        let header = decode(&encoded, is_amsterdam);
        nanos += start.elapsed().as_nanos();
        let found = match &header {
            // Writing it again has to give the same bytes.
            Some(header) if encode(header, is_amsterdam) != encoded => "written differently".to_string(),
            Some(header) => show(header, is_amsterdam),
            None => "none".to_string(),
        };
        cases += 1;
        valid += header.is_some() as u64;
        if found != fields[2] {
            wrong += 1;
            if wrong <= 5 {
                println!("{} {}\n  wanted {}\n  found  {found}", fields[0], fields[1], fields[2]);
            }
        }
    }
    println!("{cases} cases, {valid} of them headers, {wrong} differ, {} ns each", nanos / cases.max(1));
    if wrong > 0 {
        std::process::exit(1);
    }
}
