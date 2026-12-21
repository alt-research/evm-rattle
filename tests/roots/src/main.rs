// Computes the roots of tries, and compares them with those of Ethereum's own specification and of official blocks.
//
//     roots FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use lines::{bytes, hex};
use trie::{key_of, nibbles, ordered_root, root, Entry, Kept};

fn items(text: &str) -> Vec<&str> {
    if text == "-" { Vec::new() } else { text.split(',').collect() }
}

/// The root after some changes, or the first one on the way that differs
fn changed(items: &[&str]) -> ([u8; 32], Option<String>) {
    let mut kept = Kept::new();
    for item in items {
        if let Some(wanted) = item.strip_prefix('?') {
            let found = hex(&kept.root());
            if found != wanted {
                return (kept.root(), Some(format!("{found} instead of {wanted}")));
            }
            continue;
        }
        let (key, value) = item.split_once('=').expect("a change is KEY=VALUE");
        let key = bytes(key);
        assert!(key.len() == 32, "a key has 32 bytes");
        let mut hash = [0; 32];
        hash.copy_from_slice(&key);
        let path = key_of(&hash);
        if value.is_empty() { kept.remove(&path) } else { kept.put(path, bytes(value)) }
    }
    (kept.root(), None)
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
        } else if fields[0] == "changes" {
            let changes = items(fields[2]);
            entries += changes.len();
            let start = Instant::now();
            let (found, early) = changed(&changes);
            nanos += start.elapsed().as_nanos();
            if let Some(early) = early {
                println!("on the way: {early}");
                [0; 32]
            } else {
                found
            }
        } else {
            assert!(fields[0] == "keys", "a kind is `keys`, `ordered` or `changes`");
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
