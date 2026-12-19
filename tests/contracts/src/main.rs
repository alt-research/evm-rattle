// Calls the precompiled contracts with inputs whose answers Ethereum's own specification has worked out.
//
//     contracts FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use precompiles::answer;
use word::U256;

fn digit(byte: u8) -> u8 {
    match byte {
        b'0'..=b'9' => byte - b'0',
        _ => byte - b'a' + 10,
    }
}

fn bytes(text: &str) -> Vec<u8> {
    let mut found = Vec::new();
    if text != "-" {
        for pair in text.as_bytes().chunks(2) {
            found.push(digit(pair[0]) * 16 + digit(pair[1]));
        }
    }
    found
}

fn hex(bytes: &[u8]) -> String {
    let mut text = String::new();
    for byte in bytes {
        text.push_str(&format!("{byte:02x}"));
    }
    if text.is_empty() { "-".to_string() } else { text }
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: contracts FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    // For each address: how many cases, how many differ, and the time for those that work
    let mut seen: Vec<(u64, usize, usize, u128, usize)> = Vec::new();
    for line in text.lines() {
        let mut parts = line.splitn(4, ' ');
        let address = u64::from_str_radix(parts.next().expect("an address"), 16).expect("an address");
        let gas = u64::from_str_radix(parts.next().expect("the gas"), 16).expect("the gas");
        let input = bytes(parts.next().expect("the input"));
        let wanted = parts.next().expect("the answer");
        let start = Instant::now();
        let ending = answer(U256::from_u64(address), &input, gas);
        let nanos = start.elapsed().as_nanos();
        let found = if ending.is_ok {
            format!("{:x} {}", ending.gas, hex(&ending.output))
        } else {
            "fails".to_string()
        };
        if !seen.iter().any(|it| it.0 == address) {
            seen.push((address, 0, 0, 0, 0));
        }
        for it in seen.iter_mut().filter(|it| it.0 == address) {
            it.1 += 1;
            if ending.is_ok {
                it.3 += nanos;
                it.4 += 1;
            }
            if found != wanted {
                it.2 += 1;
                if it.2 <= 2 {
                    println!("{line}\n  found  {found}");
                }
            }
        }
    }
    let mut wrong = 0;
    for (address, cases, differ, nanos, works) in &seen {
        wrong += differ;
        println!("{address:#05x}: {cases} cases, {differ} differ, {} ns each", nanos / (*works).max(1) as u128);
    }
    if wrong > 0 {
        std::process::exit(1);
    }
}
