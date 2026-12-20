// Checks block headers against the ones before them, and compares that with Ethereum's own specification.
//
//     follows FILE
//
// `make.py` writes such a file.

use std::time::Instant;

use chain::{valid, Schedule};
use headers::decode;
use lines::bytes;
use word::U256;

fn main() {
    let path = std::env::args().nth(1).expect("usage: follows FILE");
    let text = std::fs::read_to_string(&path).expect("the file can't be read");
    let (mut cases, mut valids, mut wrong, mut nanos) = (0u128, 0, 0, 0);
    // Where `valid` gives no answer and execution-specs has one, and how often it gives none for an official block
    let (mut open, mut open_official) = (0, 0);
    // 2^192
    let large = U256::new(0, 0, 0, 1);
    for line in text.lines() {
        let fields: Vec<&str> = line.split(' ').collect();
        assert!(fields.len() == 6, "a line is FORK WAS PARENT HEADER ANSWER KIND");
        let schedule = match fields[0] {
            "osaka" => Schedule::osaka(),
            "bpo1" => Schedule::bpo1(),
            "bpo2" | "amsterdam" => Schedule::bpo2(),
            other => panic!("no fork {other}"),
        };
        let was_amsterdam = fields[1] == "amsterdam";
        let parent = decode(&bytes(fields[2]), was_amsterdam).expect("the parent is no header");
        let header = decode(&bytes(fields[3]), fields[0] == "amsterdam").expect("the header is no header");
        let start = Instant::now();
        let found = valid(&schedule, was_amsterdam, &parent, &header);
        nanos += start.elapsed().as_nanos();
        cases += 1;
        valids += (found == Some(true)) as u64;
        let shown = match found {
            Some(true) => "valid",
            Some(false) => "invalid",
            None => {
                // It has an answer unless the price of blob gas or the base fee is far above any real one.
                let most = U256::from_u64(150 * schedule.fraction);
                if !most.is_below(parent.excess_blob_gas) && parent.base_fee.is_below(large) && fields[4] != "error" {
                    wrong += 1;
                    println!("no answer for {} {}\n  {}", fields[0], fields[2], fields[3]);
                }
                open += (fields[4] != "error") as u64;
                open_official += (fields[5] == "official") as u64;
                continue;
            }
        };
        // `error` is where execution-specs stops with another error than that the block is invalid.
        if fields[4] != shown && fields[4] != "error" {
            wrong += 1;
            if wrong <= 5 {
                let (fork, was, parent, header) = (fields[0], fields[1], fields[2], fields[3]);
                println!("{fork} {was} {parent}\n  {header}\n  wanted {}, found {shown}", fields[4]);
            }
        }
    }
    println!(
        "{cases} cases, {valids} of them valid, {open} without an answer, {open_official} of those official, \
         {wrong} differ, {} ns each",
        nanos / cases.max(1)
    );
    if wrong > 0 || open_official > 0 {
        std::process::exit(1);
    }
}
