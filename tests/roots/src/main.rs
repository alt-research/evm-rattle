// Computes the roots of tries, and compares them with those of Ethereum's own specification and of official blocks.
//
//     roots FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use lines::{bytes, hex};
use trie::{nibbles, ordered_root, root, Entry};

fn items(text: &str) -> Vec<&str> {
    if text == "-" { Vec::new() } else { text.split(',').collect() }
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: roots FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let (mut cases, mut entries, mut wrong, mut nanos) = (0u128, 0, 0, 0);
    for line in text.lines() {
        let fields: Vec<&str> = line.split(' ').collect();
        assert!(fields.len() == 3, "a line is KIND ROOT ITEMS");
        let found = if fields[0] == "ordered" {
            let values: Vec<Vec<u8>> = items(fields[2]).iter().map(|it| bytes(it)).collect();
            entries += values.len();
            let start = Instant::now();
            let found = ordered_root(&values);
            nanos += start.elapsed().as_nanos();
            found
        } else {
            let mut all = Vec::new();
            for item in items(fields[2]) {
                let (key, value) = item.split_once('=').expect("an entry is KEY=VALUE");
                all.push(Entry { path: nibbles(&bytes(key)), value: bytes(value) });
            }
            entries += all.len();
            let start = Instant::now();
            let found = root(&all);
            nanos += start.elapsed().as_nanos();
            found
        };
        cases += 1;
        if hex(&found) != fields[1] {
            wrong += 1;
            if wrong <= 5 {
                println!("{}\n  found  {}", &line[..line.len().min(300)], hex(&found));
            }
        }
    }
    println!("{cases} tries with {entries} entries, {wrong} differ, {} ns each", nanos / cases.max(1));
    if wrong > 0 {
        std::process::exit(1);
    }
}
