// Compares the words' operations with a file of results from elsewhere, and times them.
//
//     words FILE
//
// Each line of the file is an operation's name, three operands and the result, in hexadecimal.

use std::time::Instant;

use word::U256;

fn parse(text: &str) -> U256 {
    let mut digits = [0u64; 4];
    let bytes = text.as_bytes();
    let mut place = 0;
    while place < bytes.len() {
        let byte = bytes[bytes.len() - 1 - place];
        let value = match byte {
            b'0'..=b'9' => byte - b'0',
            _ => byte - b'a' + 10,
        };
        digits[place / 16] |= (value as u64) << (4 * (place % 16) as u32);
        place += 1;
    }
    U256::new(digits[0], digits[1], digits[2], digits[3])
}

fn apply(name: &str, a: U256, b: U256, c: U256) -> U256 {
    match name {
        "add" => a.add(b),
        "mul" => a.mul(b),
        "sub" => a.sub(b),
        "div" => a.div(b),
        "sdiv" => a.sdiv(b),
        "mod" => a.rem(b),
        "smod" => a.smod(b),
        "addmod" => a.add_mod(b, c),
        "mulmod" => a.mul_mod(b, c),
        "exp" => a.exp(b),
        "signextend" => b.sign_extend(a),
        "lt" => U256::from_bool(a.is_below(b)),
        "slt" => U256::from_bool(a.is_below_signed(b)),
        "eq" => U256::from_bool(a.is(&b)),
        "iszero" => U256::from_bool(a.is_zero()),
        "and" => a.and(b),
        "or" => a.or(b),
        "xor" => a.xor(b),
        "not" => a.not(),
        "byte" => b.byte(a),
        "shl" => b.shl(a),
        "shr" => b.shr(a),
        "sar" => b.sar(a),
        "clz" => a.clz(),
        _ => panic!("unknown operation: {name}"),
    }
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: words FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let mut cases: Vec<(&str, U256, U256, U256, U256)> = Vec::new();
    for line in text.lines() {
        let parts: Vec<&str> = line.split(' ').collect();
        cases.push((parts[0], parse(parts[1]), parse(parts[2]), parse(parts[3]), parse(parts[4])));
    }
    let mut wrong = 0;
    for (name, a, b, c, result) in &cases {
        if !apply(name, *a, *b, *c).is(result) {
            wrong += 1;
            if wrong <= 20 {
                println!("wrong: {name}");
            }
        }
    }
    println!("{} cases, {wrong} wrong", cases.len());
    let mut names: Vec<&str> = Vec::new();
    for case in &cases {
        if !names.contains(&case.0) {
            names.push(case.0);
        }
    }
    for wanted in names {
        let chosen: Vec<_> = cases.iter().filter(|case| case.0 == wanted).collect();
        let mut kept = U256::from_u64(0);
        let mut worst = 0;
        let start = Instant::now();
        for _ in 0..200 {
            for case in &chosen {
                kept = kept.xor(apply(wanted, case.1, case.2, case.3));
            }
        }
        let each = start.elapsed().as_nanos() as usize / (200 * chosen.len());
        for case in &chosen {
            let start = Instant::now();
            kept = kept.xor(apply(wanted, case.1, case.2, case.3));
            worst = worst.max(start.elapsed().as_nanos() as usize);
        }
        println!("{wanted}: {each} ns each, slowest {worst} ns{}", if kept.is_zero() { " " } else { "" });
    }
    if wrong > 0 {
        std::process::exit(1);
    }
}
