// The precompiled contracts on elliptic curves, up to their price

use crate::bls12381::{Bls12381, verify_kzg_proof};
use crate::bn254::Bn254;

/// A 32-byte word that is one or zero
fn boolean(value: bool) -> Vec<u8> {
    let mut out = vec![0u8; 32];
    out[31] = value as u8;
    out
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
        0x08 => Some(boolean(Bn254::new().pairing(input).ok()?)),
        0x0b => Bls12381::new().g1_add(input).ok(),
        0x0c => Bls12381::new().g1_msm(input).ok(),
        0x0d => Bls12381::new().g2_add(input).ok(),
        0x0e => Bls12381::new().g2_msm(input).ok(),
        0x0f => Some(boolean(Bls12381::new().pairing(input).ok()?)),
        0x10 => Bls12381::new().map_to_g1(input).ok(),
        0x11 => Bls12381::new().map_to_g2(input).ok(),
        _ => None,
    }
}
