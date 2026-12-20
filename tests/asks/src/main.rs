// Finds the deposits in logs and hashes a block's requests, and compares both with Ethereum's own specification.
//
//     asks FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use lines::{bytes, hex, number, parts};
use requests::{deposits, requests_hash};
use world::Log;

fn read_log(text: &str) -> Log {
    let fields: Vec<&str> = text.split(':').collect();
    assert!(fields.len() == 3, "a log is ADDRESS:TOPICS:BYTES");
    let topics = parts(fields[1], ',').into_iter().map(number).collect();
    Log { address: number(fields[0]), topics, bytes: bytes(fields[2]) }
}

/// The hash of the requests. A kind of request is one byte, so there are fewer than 255 answers.
fn hashed(deposits: &[u8], answers: &[Vec<u8>]) -> [u8; 32] {
    if answers.len() >= 255 {
        panic!("too many answers");
    }
    requests_hash(deposits, answers)
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: asks FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let (mut cases, mut valid, mut wrong, mut nanos) = (0u128, 0, 0, 0);
    for line in text.lines() {
        let fields: Vec<&str> = line.split(' ').collect();
        assert!(fields.len() == 4, "a line is LOGS ANSWERS DEPOSITS HASH");
        let logs: Vec<Log> = parts(fields[0], '|').into_iter().map(read_log).collect();
        let answers: Vec<Vec<u8>> = fields[1].split(',').map(bytes).collect();
        let start = Instant::now();
        let found = match deposits(&logs) {
            Some(all) => {
                let hash = hashed(&all, &answers);
                format!("{} {}", hex(&all), hex(&hash))
            }
            None => "invalid -".to_string(),
        };
        nanos += start.elapsed().as_nanos();
        cases += 1;
        valid += !found.starts_with("invalid") as u64;
        if found != format!("{} {}", fields[2], fields[3]) {
            wrong += 1;
            if wrong <= 5 {
                println!("{} {}\n  wanted {} {}\n  found  {found}", fields[0], fields[1], fields[2], fields[3]);
            }
        }
    }
    println!("{cases} cases, {valid} of them valid, {wrong} differ, {} ns each", nanos / cases.max(1));
    if wrong > 0 {
        std::process::exit(1);
    }
}
