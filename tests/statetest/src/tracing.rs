// Writes a line of JSON about each opcode before it runs, in the format of EIP-3155.

use std::io::{BufWriter, Stderr, Write};

use evm::{Ending, Gas, Machine, Watch};
use word::U256;

/// Adds a word in hexadecimal, without zeros in front.
fn push_word(text: &mut Vec<u8>, word: U256) {
    text.extend_from_slice(b"\"0x");
    let start = text.len();
    for byte in word.to_be_bytes() {
        for digit in [byte >> 4, byte & 15] {
            if digit > 0 || text.len() > start {
                text.push(b"0123456789abcdef"[digit as usize]);
            }
        }
    }
    if text.len() == start {
        text.push(b'0');
    }
    text.push(b'"');
}

#[derive(Drop)]
pub struct Tracer {
    out: BufWriter<Stderr>,
    /// What the message had of gas at first
    gas: u64,
}

impl Tracer {
    pub fn new() -> Tracer {
        Tracer { out: BufWriter::new(std::io::stderr()), gas: 0 }
    }

    pub fn finish(&mut self) {
        self.out.flush().expect("the trace can't be written");
    }
}

impl Watch for Tracer {
    fn start(&mut self, gas: Gas) {
        self.gas = gas.left();
    }

    /// The line says how things are before the opcode runs, so an opcode that fails has one too. Code that has come to
    /// its end stops by itself, which counts as a STOP. An account without code has no steps at all.
    fn step(&mut self, machine: &Machine) {
        let pc = machine.pc();
        let op = match machine.op() {
            Some(op) => op,
            None if pc == 0 => return,
            None => 0,
        };
        let gas = machine.gas();
        let mut text = format!("{{\"pc\":{pc},\"op\":{op},\"gas\":\"0x{gas:x}\",\"stack\":[").into_bytes();
        for (i, word) in machine.stack().iter().enumerate() {
            if i > 0 {
                text.push(b',');
            }
            push_word(&mut text, *word);
        }
        text.extend_from_slice(format!("],\"depth\":{}}}\n", machine.depth() + 1).as_bytes());
        self.out.write_all(&text).expect("the trace can't be written");
    }

    /// Like execution-specs and geth, this leaves out what the transaction cost before the message.
    fn end(&mut self, ending: &Ending) {
        let output = lines::hex(&ending.output);
        let output = output.trim_start_matches('-');
        let error = if ending.is_ok { "" } else { ",\"error\":\"failed\"" };
        let used = self.gas - ending.gas.left();
        writeln!(self.out, "{{\"output\":\"{output}\",\"gasUsed\":\"0x{used:x}\"{error}}}")
            .expect("the trace can't be written");
    }
}
