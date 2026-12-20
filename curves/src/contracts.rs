// The precompiled contracts on elliptic curves, up to their price

use crate::bls12381::{Bls12381, verify_kzg_proof};
use crate::bn254::Bn254;
use crate::secp256k1::recover;
use crate::secp256r1;
use keccak::keccak256;

/// The first `size` bytes, with zeros for those past the end
fn padded(input: &[u8], size: usize) -> Vec<u8> {
    let mut out = vec![0u8; size];
    let count = input.len().min(size);
    out[..count].copy_from_slice(&input[..count]);
    out
}

fn word(input: &[u8], at: usize) -> [u8; 32] {
    let mut out = [0u8; 32];
    out.copy_from_slice(&input[at..at + 32]);
    out
}

/// A 32-byte word that is one or zero
fn boolean(value: bool) -> Vec<u8> {
    let mut out = vec![0u8; 32];
    out[31] = value as u8;
    out
}

/// The signer's address in a word, or nothing if there is none. EELS: ecrecover
fn recover_address(input: &[u8]) -> Vec<u8> {
    let input = padded(input, 128);
    let mut i = 32;
    while i < 63 {
        if input[i] != 0 {
            return Vec::new();
        }
        i += 1;
    }
    let v = input[63];
    if v != 27 && v != 28 {
        return Vec::new();
    }
    match recover(&word(&input, 0), &word(&input, 64), &word(&input, 96), v == 28) {
        Some(key) => {
            let mut out = keccak256(&key).to_vec();
            out[..12].fill(0);
            out
        }
        None => Vec::new(),
    }
}

/// EELS: p256verify
fn verify_signature(input: &[u8]) -> Vec<u8> {
    if input.len() == 160
        && secp256r1::verify(&input[..32], &input[32..64], &input[64..96], &input[96..128], &input[128..])
    {
        boolean(true)
    } else {
        Vec::new()
    }
}

/// 4096, the size of a blob's polynomial, and the order of BLS12-381's groups
const BLOB: [u8; 64] = [
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x10, 0x00, 0x73, 0xed,
    0xa7, 0x53, 0x29, 0x9d, 0x7d, 0x48, 0x33, 0x39, 0xd8, 0x08, 0x09, 0xa1, 0xd8, 0x05, 0x53, 0xbd, 0xa4, 0x02, 0xff,
    0xfe, 0x5b, 0xfe, 0xff, 0xff, 0xff, 0xff, 0x00, 0x00, 0x00, 0x01,
];

/// EELS: point_evaluation. `digest` is the SHA-256 hash of the commitment, bytes 96 to 143 of the 192 in the input.
pub fn evaluate_point(input: &[u8], digest: &[u8; 32]) -> Option<Vec<u8>> {
    let (z, y, commitment, proof) = (&input[32..64], &input[64..96], &input[96..144], &input[144..192]);
    if input[0] != 1 || input[1..32] != digest[1..] {
        return None;
    }
    if verify_kzg_proof(commitment, z, y, proof).ok()? { Some(BLOB.to_vec()) } else { None }
}

/// What a contract on a curve answers, or nothing if it refuses the input
pub fn output(address: u64, input: &[u8]) -> Option<Vec<u8>> {
    match address {
        0x01 => Some(recover_address(input)),
        0x06 => Some(Bn254::new().add(&padded(input, 128)).ok()?.to_vec()),
        0x07 => Some(Bn254::new().mul(&padded(input, 96)).ok()?.to_vec()),
        0x08 => Some(boolean(Bn254::new().pairing(input).ok()?)),
        0x0b => Bls12381::new().g1_add(input).ok(),
        0x0c => Bls12381::new().g1_msm(input).ok(),
        0x0d => Bls12381::new().g2_add(input).ok(),
        0x0e => Bls12381::new().g2_msm(input).ok(),
        0x0f => Some(boolean(Bls12381::new().pairing(input).ok()?)),
        0x10 => Bls12381::new().map_to_g1(input).ok(),
        0x11 => Bls12381::new().map_to_g2(input).ok(),
        0x100 => Some(verify_signature(input)),
        _ => None,
    }
}
