// Runs transactions and whole blocks whose results Ethereum's own specification has worked out, and compares all that
// can be seen of the world after each: Ethereum's official state tests and blockchain tests, and random ones.
//
//     official [--only TEXT] [--all] [--ahead DEPTH] FILE..
//
// `make.py` writes such files, and `lines.py` describes them. Each file has a thread of its own. `--only` takes just
// the blocks with TEXT in their names, or in that of their first transaction. `--all` shows all failures instead of the
// first few. `--ahead` lets up to 2^DEPTH more threads for each file run the transactions of a chain's blocks ahead.

use std::thread;
use std::time::Instant;

use blocks::{Block, Executed, Withdrawal, execute_block};
use chain::Schedule;
use evm::{Env, Fork};
use headers::Header;
use lines::{bytes, hex, number, numbers, parts, read_block, read_transaction, read_world, short, small};
use receipts::{bloom, receipt};
use state::{places, state_root};
use tables::Table;
use transactions::{Receipt, Used, execute};
use trie::ordered_root;
use whole::{Rules, apply_ahead};
use word::U256;
use world::{AccountAccess, Log, World};

/// How many failures are shown without `--all`
const FEW: usize = 10;

fn join(texts: Vec<String>, by: &str) -> String {
    if texts.is_empty() { "-".to_string() } else { texts.join(by) }
}

fn show_logs(logs: &[Log]) -> String {
    let mut shown: Vec<String> = Vec::new();
    for log in logs {
        let topics: Vec<String> = log.topics.iter().map(|topic| short(*topic)).collect();
        shown.push(format!("{}:{}:{}", short(log.address), topics.join(","), hex(&log.bytes)));
    }
    join(shown, ";")
}

/// If the output isn't known, it is `?`.
fn show_receipt(receipt: &Receipt, fork: Fork, is_known: bool) -> String {
    let how = if receipt.is_ok { "ok" } else { "fails" };
    let mut gas = format!("{:x}", receipt.gas_used);
    if fork.is_amsterdam() {
        gas.push_str(&format!(",{:x},{:x}", receipt.block_gas, receipt.state_gas));
    }
    format!("{how}:{gas}:{}", if is_known { hex(&receipt.output) } else { "?".to_string() })
}

/// A block's access list
fn show_accesses(list: &[AccountAccess]) -> String {
    let mut shown: Vec<String> = Vec::new();
    for it in list {
        let reads: Vec<String> = it.reads.iter().map(|key| short(*key)).collect();
        let mut writes: Vec<String> = Vec::new();
        for (key, changes) in &it.writes {
            let mut text = short(*key);
            for (index, value) in changes {
                text.push_str(&format!("={index:x}={}", short(*value)));
            }
            writes.push(text);
        }
        let balances: Vec<String> = it.balances.iter().map(|(index, to)| format!("{index:x}={}", short(*to))).collect();
        let nonces: Vec<String> = it.nonces.iter().map(|(index, to)| format!("{index:x}={to:x}")).collect();
        let codes: Vec<String> = it.codes.iter().map(|(index, to)| format!("{index:x}={}", hex(to.bytes()))).collect();
        let parts = [reads, writes, balances, nonces, codes].map(|part| part.join(","));
        shown.push(format!("{}:{}", short(it.address), parts.join(":")));
    }
    join(shown, ";")
}

/// Long values, such as code, are cut. A `?` is something that nobody knows.
fn compare(what: &str, wanted: &str, found: &str, wrong: &mut Vec<String>) {
    if wanted != found && wanted != "?" {
        wrong.push(format!("{what}: wanted {wanted:.200}, found {found:.200}"));
    }
}

/// Compares each account and slot that a line lists with the world.
fn compare_world(world: &World, wanted: &str, wrong: &mut Vec<String>) {
    for account in parts(wanted, ';') {
        let its: Vec<&str> = account.split(':').collect();
        let address = number(its[0]);
        let name = its[0];
        compare(&format!("nonce of {name}"), its[1], &format!("{:x}", world.nonce(address)), wrong);
        compare(&format!("balance of {name}"), its[2], &short(world.balance(address)), wrong);
        compare(&format!("code of {name}"), its[3], &hex(world.code(address).bytes()), wrong);
        for slot in parts(its[4], ',') {
            let (key, value) = slot.split_once('=').expect("a slot is KEY=VALUE");
            let found = short(world.storage(address, number(key)));
            compare(&format!("slot {key} of {name}"), value, &found, wrong);
        }
    }
}

/// The root of the receipts, the filter of all logs and the root of the state, as the block's header names them
fn compare_header(wanted: &str, results: &[Executed], world: &World, wrong: &mut Vec<String>) {
    let parts: Vec<&str> = wanted.split(':').collect();
    assert!(parts.len() == 4, "a header is TYPES:RECEIPTS_ROOT:BLOOM:STATE_ROOT");
    let kinds = parts[0].as_bytes();
    assert!(kinds.len() == results.len(), "each transaction has a type");
    let (mut encoded, mut logs, mut paid) = (Vec::new(), Vec::new(), 0);
    for (kind, it) in kinds.iter().zip(results) {
        paid += it.receipt.gas_used;
        encoded.push(receipt(kind - b'0', it.receipt.is_ok, U256::from_u64(paid), &it.logs));
        for log in &it.logs {
            logs.push(Log { address: log.address, topics: log.topics.clone(), bytes: log.bytes.clone() });
        }
    }
    compare("receipts root", parts[1], &hex(&ordered_root(&encoded)), wrong);
    compare("bloom", parts[2], &hex(&bloom(&logs)), wrong);
    if parts[3] != "?" {
        compare("state root", parts[3], &hex(&state_root(world, &places(world))), wrong);
    }
}

/// Runs the whole block of a line. Says what is wrong, and how long it took.
fn run_whole(fields: &[&str]) -> (Vec<String>, u128) {
    let mut env = read_block(fields[1], fields[2]);
    let fork = env.fork;
    let mut world = read_world(fields[11]);
    let roots = numbers(fields[3]);
    let mut transactions = Vec::new();
    for transaction in parts(fields[4], '|') {
        let its: Vec<&str> = transaction.split('/').collect();
        transactions.push(read_transaction(&its));
    }
    let mut withdrawals = Vec::new();
    for withdrawal in parts(fields[5], ';') {
        let (address, amount) = withdrawal.split_once(':').expect("a withdrawal is ADDRESS:AMOUNT");
        withdrawals.push(Withdrawal { address: number(address), amount: small(amount) });
    }
    let block = Block { parent_hash: roots[0], beacon_root: roots[1], transactions, withdrawals };
    let start = Instant::now();
    let outcome = execute_block(&mut world, &mut env, block);
    let nanos = start.elapsed().as_nanos();
    let mut wrong = Vec::new();
    let Some(outcome) = outcome else {
        compare("receipts", fields[6], "invalid", &mut wrong);
        return (wrong, nanos);
    };
    let is_known = !fields[6].ends_with('?');
    let receipts = outcome.results.iter().map(|it| show_receipt(&it.receipt, fork, is_known)).collect();
    let logs = outcome.results.iter().map(|it| show_logs(&it.logs)).collect();
    let requests: Vec<String> = outcome.requests.iter().map(|it| hex(it)).collect();
    compare("receipts", fields[6], &join(receipts, ";"), &mut wrong);
    compare("logs", fields[7], &join(logs, "|"), &mut wrong);
    compare_header(fields[8], &outcome.results, &world, &mut wrong);
    compare("requests", fields[9], &requests.join(":"), &mut wrong);
    compare("accesses", fields[10], &show_accesses(&outcome.accesses), &mut wrong);
    compare_world(&world, fields[12], &mut wrong);
    (wrong, nanos)
}

/// A chain whose blocks have a line each, from their bytes: each block is applied to what the one before has left
#[derive(Drop)]
struct Chain {
    rules: Rules,
    is_amsterdam: bool,
    /// The header of the block before
    parent: Header,
    /// The numbers and the hashes of the blocks before, the oldest first, and 256 at most
    hashes: Vec<(U256, U256)>,
    world: World,
    /// Whether every block so far was valid. After an invalid one the world is of no use.
    is_whole: bool,
    /// Up to 2^ahead other threads run the transactions ahead.
    ahead: u32,
}

impl Chain {
    /// Reads the rules, the header before, the hashes before and the world of a line that starts with `@`.
    fn new(fields: &[&str], ahead: u32) -> Chain {
        let its: Vec<&str> = fields[1].split(':').collect();
        assert!(its.len() == 4, "the rules are FORK:SCHEDULE:CHAIN:PARENT");
        let (fork, is_amsterdam) = if its[0] == "a" { (Fork::Amsterdam, true) } else { (Fork::Osaka, false) };
        let schedule = match its[1] {
            "0" => Schedule::osaka(),
            "1" => Schedule::bpo1(),
            _ => Schedule::bpo2(),
        };
        let rules = Rules { fork, parent_is_amsterdam: its[3] == "1", schedule, chain_id: number(its[2]) };
        let parent = headers::decode(&bytes(fields[2]), rules.parent_is_amsterdam).expect("the header before is none");
        let mut hashes = Vec::new();
        for pair in parts(fields[3], ',') {
            let (block, hash) = pair.split_once('=').expect("a hash is NUMBER=HASH");
            hashes.push((number(block), number(hash)));
        }
        Chain { rules, is_amsterdam, parent, hashes, world: read_world(fields[6]), is_whole: true, ahead }
    }

    /// Applies the block with these bytes to what the block before has left. Says what is wrong, and how long it
    /// took.
    fn run(&mut self, encoded: &[u8], wanted: &str) -> (Vec<String>, u128) {
        let mut wrong = Vec::new();
        if !self.is_whole {
            wrong.push("a block before this one was invalid".to_string());
            return (wrong, 0);
        }
        let mut hashes = Table::new();
        for pair in &self.hashes {
            hashes.insert(pair.0, pair.1);
        }
        let start = Instant::now();
        let header = apply_ahead(&mut self.world, &self.rules, &self.parent, hashes, encoded, self.ahead);
        let nanos = start.elapsed().as_nanos();
        let found = match header {
            Some(header) => {
                let hash = hex(&headers::hash(&header, self.is_amsterdam));
                if self.hashes.len() >= 256 {
                    self.hashes.remove(0);
                }
                self.hashes.push((header.number, number(&hash)));
                self.parent = header;
                self.rules.parent_is_amsterdam = self.is_amsterdam;
                format!("valid:{hash}")
            }
            None => {
                self.is_whole = false;
                "invalid".to_string()
            }
        };
        compare("block", wanted, &found, &mut wrong);
        (wrong, nanos)
    }
}

/// A block whose transactions have a line each
#[derive(Drop)]
struct Open {
    env: Env,
    world: World,
    used: Used,
}

impl Open {
    fn new(fields: &[&str]) -> Open {
        let used = Used { gas: 0, state_gas: 0, blob_gas: 0 };
        Open { env: read_block(fields[0], fields[1]), world: read_world(fields[9]), used }
    }

    /// Runs the transaction of a line. Says what is wrong, and how long it took.
    fn run(&mut self, fields: &[&str]) -> (Vec<String>, u128) {
        let transaction = read_transaction(&fields[2..7]);
        let blobs = transaction.blobs.as_ref().map_or(0, |it| it.hashes.len());
        let start = Instant::now();
        let receipt = execute(&mut self.world, &mut self.env, &self.used, transaction);
        let nanos = start.elapsed().as_nanos();
        let result = match receipt {
            None => "invalid".to_string(),
            Some(receipt) => {
                self.used.gas += receipt.block_gas;
                self.used.state_gas += receipt.state_gas;
                self.used.blob_gas += (blobs as u64) << 17;
                show_receipt(&receipt, self.env.fork, true)
            }
        };
        let mut wrong = Vec::new();
        compare("result", fields[7], &result, &mut wrong);
        compare("logs", fields[8], &show_logs(self.world.tallies().logs()), &mut wrong);
        compare_world(&self.world, fields[10], &mut wrong);
        (wrong, nanos)
    }
}

#[derive(Drop)]
struct Report {
    cases: usize,
    nanos: u128,
    /// The failures, each with its name and what is wrong
    failures: Vec<(String, Vec<String>)>,
}

fn run_file(path: &str, only: &str, ahead: u32) -> Report {
    let text = std::fs::read_to_string(path).expect("the file can't be read");
    let mut report = Report { cases: 0, nanos: 0, failures: Vec::new() };
    let mut block: Option<Open> = None;
    let mut chain: Option<Chain> = None;
    for line in text.lines() {
        let fields: Vec<&str> = line.split(' ').collect();
        let name = fields[fields.len() - 1];
        if fields[0] == "+" {
            if let Some(block) = &mut block {
                block.world.next_transaction();
            }
        } else {
            let has_lines = fields[0] != "=" && fields[0] != "@" && fields[0] != ">";
            block = if has_lines && name.contains(only) { Some(Open::new(&fields)) } else { None };
        }
        let (wrong, nanos) = if let Some(block) = &mut block {
            block.run(&fields)
        } else if fields[0] == "=" && name.contains(only) {
            run_whole(&fields)
        } else if fields[0] == "@" && name.contains(only) {
            let mut first = Chain::new(&fields, ahead);
            let result = first.run(&bytes(fields[4]), fields[5]);
            chain = Some(first);
            result
        } else if fields[0] == ">" {
            // The block after the one of the line before, whatever its name
            match &mut chain {
                Some(chain) => chain.run(&bytes(fields[1]), fields[2]),
                None => (vec!["no block is before this one".to_string()], 0),
            }
        } else {
            continue;
        };
        report.cases += 1;
        report.nanos += nanos;
        if !wrong.is_empty() {
            report.failures.push((name.to_string(), wrong));
        }
    }
    report
}

fn main() {
    let mut paths: Vec<String> = Vec::new();
    let mut only = String::new();
    let mut shown = FEW;
    let mut ahead = 0;
    let mut arguments = std::env::args().skip(1);
    while let Some(argument) = arguments.next() {
        match argument.as_str() {
            "--only" => only = arguments.next().expect("--only needs a text"),
            "--all" => shown = usize::MAX,
            "--ahead" => {
                let depth = arguments.next().and_then(|it| it.parse().ok());
                ahead = depth.expect("--ahead needs a number");
            }
            _ => paths.push(argument),
        }
    }
    assert!(!paths.is_empty(), "usage: official [--only TEXT] [--all] [--ahead DEPTH] FILE..");
    let mut threads = Vec::new();
    for path in paths {
        let only = only.clone();
        threads.push(thread::spawn(move || run_file(&path, &only, ahead)));
    }
    let mut cases = 0;
    let mut nanos = 0;
    let mut failures = Vec::new();
    for thread in threads {
        let mut report = thread.join().expect("a thread has panicked");
        cases += report.cases;
        nanos += report.nanos;
        failures.append(&mut report.failures);
    }
    failures.sort();
    for (name, wrong) in failures.iter().take(shown) {
        println!("{name}");
        for what in wrong {
            println!("    {what}");
        }
    }
    println!("{} passed, {} failed, {} ns each", cases - failures.len(), failures.len(), nanos / cases.max(1) as u128);
    if !failures.is_empty() || cases == 0 {
        std::process::exit(1);
    }
}
