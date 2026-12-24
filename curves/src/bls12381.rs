// BLS12-381, in the encoding of EIP-2537, and the check of a KZG proof for
// EIP-4844.

use crate::InvalidInput;
use crate::constants::{G2_H_EFF, KZG_S_G2};
use crate::field::{Arithmetic, Extension, Fe, Large, Prime, from_be_bytes, is_at_least, raw_sub};
use crate::mapping;
use crate::pairing::{Tower, Twelve};
use crate::point::{Affine, Curve, Group, LargeG1, LargeG2};
use fp381::{Fp, G1, G2};

const ORDER: Fe = [
    0xffffffff00000001,
    0x53bda402fffe5bfe,
    0x3339d80809a1d805,
    0x73eda753299d7d48,
    0,
    0,
];
/// Minus the curve's parameter x.
const X: u64 = 0xd201000000010000;

const G1_X: Fe = [
    0xfb3af00adb22c6bb,
    0x6c55e83ff97a1aef,
    0xa14e3a3f171bac58,
    0xc3688c4f9774b905,
    0x2695638c4fa9ac0f,
    0x17f1d3a73197d794,
];
const G1_Y: Fe = [
    0x0caa232946c5e7e1,
    0xd03cc744a2888ae4,
    0x00db18cb2c04b3ed,
    0xfcf5e095d5d00af6,
    0xa09e30ed741d8ae4,
    0x08b3f481e3aaa0f1,
];
const G2_X: [Fe; 2] = [
    [
        0xd48056c8c121bdb8,
        0x0bac0326a805bbef,
        0xb4510b647ae3d177,
        0xc6e47ad4fa403b02,
        0x260805272dc51051,
        0x024aa2b2f08f0a91,
    ],
    [
        0xe5ac7d055d042b7e,
        0x334cf11213945d57,
        0xb5da61bbdc7f5049,
        0x596bd0d09920b61a,
        0x7dacd3a088274f65,
        0x13e02b6052719f60,
    ],
];
const G2_Y: [Fe; 2] = [
    [
        0xe193548608b82801,
        0x923ac9cc3baca289,
        0x6d429a695160d12c,
        0xadfd9baa8cbdd3a7,
        0x8cc9cdc6da2e351a,
        0x0ce5d527727d6e11,
    ],
    [
        0xaaa9075ff05f79be,
        0x3f370d275cec1da1,
        0x267492ab572e99ab,
        0xcb3e287e85a763af,
        0x32acd2b02bc28b99,
        0x0606c4a02ea734cc,
    ],
];

pub struct Bls12381 {
    field: Large,
    ext: Extension<Large>,
}

impl Default for Bls12381 {
    fn default() -> Bls12381 {
        Bls12381::new()
    }
}

impl Bls12381 {
    pub fn new() -> Bls12381 {
        let field = Large;
        Bls12381 {
            field,
            ext: Extension { base: field },
        }
    }

    fn g1(&self) -> Curve<'_, Large> {
        Curve {
            field: &self.field,
            a: self.field.zero(),
            b: self.field.small(4),
        }
    }

    fn g2(&self) -> Curve<'_, Extension<Large>> {
        Curve {
            field: &self.ext,
            a: self.ext.zero(),
            b: self.ext.small(4, 4),
        }
    }

    // The precompiled contracts. Each takes input of a length that its caller
    // has checked.

    /// Whether the product of the pairings of all pairs is one. Each pair has
    /// 384 bytes.
    pub fn pairing(&self, input: &[u8]) -> Result<bool, InvalidInput> {
        if input.len() % 384 != 0 {
            return Err(InvalidInput);
        }
        let mut pairs = Vec::new();
        let mut rest = input;
        while rest.len() >= 384 {
            let p = bls12381::point1(rest, 0).ok_or(InvalidInput)?;
            let q = bls12381::point2(rest, 128).ok_or(InvalidInput)?;
            let q = match q {
                Some((x, y)) => Some(([x.c0, x.c1], [y.c0, y.c1])),
                None => None,
            };
            pairs.push((p, q));
            rest = &rest[384..];
        }
        Ok(self.product_is_one(&pairs))
    }

    pub fn map_to_g1(&self, input: &[u8]) -> Result<Vec<u8>, InvalidInput> {
        if input.len() != 64 {
            return Err(InvalidInput);
        }
        let u = bls12381::read(input, 0).ok_or(InvalidInput)?;
        let point = LargeG1.jacobian(&mapping::map_to_g1(&self.field, &u));
        // 1 - x clears the cofactor.
        Ok(bls12381::encode1(LargeG1.mul(&point, &[X + 1])).to_vec())
    }

    pub fn map_to_g2(&self, input: &[u8]) -> Result<Vec<u8>, InvalidInput> {
        if input.len() != 128 {
            return Err(InvalidInput);
        }
        let u = [bls12381::read(input, 0).ok_or(InvalidInput)?, bls12381::read(input, 64).ok_or(InvalidInput)?];
        let point = LargeG2.jacobian(&mapping::map_to_g2(&self.ext, &u));
        Ok(bls12381::encode2(LargeG2.mul(&point, &G2_H_EFF)).to_vec())
    }

    /// Whether the product of the pairings is one, for points of the right
    /// order.
    fn product_is_one(&self, pairs: &[(Affine<Fp>, Affine<[Fp; 2]>)]) -> bool {
        let tower = Tower::new(self.ext, self.g2().b);
        let mut product = tower.one();
        for (p, q) in pairs {
            if let (Some(p), Some(q)) = (p, q) {
                let (f, _) = tower.miller_loop(X as u128, q, p);
                product = tower.mul(&product, &f);
            }
        }
        // The loop's count is minus x. That inverts each factor, which
        // doesn't matter for a comparison with one.
        hard_power(&tower, &tower.easy_power(&product)) == tower.one()
    }
}

/// The power 3 (p^4 - p^2 + 1) / r, which is
/// (x - 1)^2 (x + p) (x^2 + p^2 - 1) + 3. The factor of three doesn't divide
/// r, so the result is one exactly if it is without the factor.
fn hard_power(tower: &Tower<Large>, f: &Twelve<Large>) -> Twelve<Large> {
    // On elements like these, conjugation inverts, and x is negative.
    let to_x = |a: &Twelve<Large>| tower.conjugate(&tower.cyclotomic_pow(a, &[X]));
    let to_x_minus_one = |a: &Twelve<Large>| tower.mul(&to_x(a), &tower.conjugate(a));
    let a = to_x_minus_one(&to_x_minus_one(f));
    let b = tower.mul(&to_x(&a), &tower.frobenius(&a));
    let squared = tower.frobenius(&tower.frobenius(&b));
    let c = tower.mul(&tower.mul(&to_x(&to_x(&b)), &squared), &tower.conjugate(&b));
    let cube = tower.mul(&tower.mul(f, f), f);
    tower.mul(&c, &cube)
}

/// Reads a compressed point of 48 bytes, and checks its order.
fn read_compressed(curves: &Bls12381, input: &[u8]) -> Result<Affine<Fp>, InvalidInput> {
    let flags = input[0] >> 5;
    let mut bytes = [0u8; 48];
    bytes.copy_from_slice(&input[..48]);
    bytes[0] &= 0x1f;
    if flags & 4 == 0 {
        return Err(InvalidInput);
    }
    let field = &curves.field;
    let x = field.read(&bytes).ok_or(InvalidInput)?;
    if flags & 2 != 0 {
        // Infinity has no sign and no other bits.
        return if flags & 1 == 0 && x == field.zero() {
            Ok(None)
        } else {
            Err(InvalidInput)
        };
    }
    let curve = curves.g1();
    let mut y = field.sqrt(&curve.right_side(&x)).ok_or(InvalidInput)?;
    if field.is_large(&y) != (flags & 1 == 1) {
        y = field.neg(&y);
    }
    let point = Some((x, y));
    if LargeG1.is_infinity(&LargeG1.mul(&LargeG1.jacobian(&point), &ORDER[..4])) { Ok(point) } else { Err(InvalidInput) }
}

/// Reads a number below the order of the groups, and gives the order minus that.
fn minus_scalar(bytes: &[u8]) -> Result<Fe, InvalidInput> {
    let value = from_be_bytes(bytes);
    if is_at_least(&value, &ORDER) {
        return Err(InvalidInput);
    }
    Ok(raw_sub(&ORDER, &value).0)
}

/// Whether the polynomial behind `commitment` takes the value `y` at `z`.
pub fn verify_kzg_proof(
    commitment: &[u8],
    z: &[u8],
    y: &[u8],
    proof: &[u8],
) -> Result<bool, InvalidInput> {
    let curves = Bls12381::new();
    let commitment = read_compressed(&curves, commitment)?;
    let proof = read_compressed(&curves, proof)?;
    let minus_z = minus_scalar(z)?;
    let minus_y = minus_scalar(y)?;

    let (f, e) = (&curves.field, &curves.ext);
    let (g1, g2) = (LargeG1, LargeG2);
    let convert = |point: &[Fe; 2]| [f.reduced(&point[0]), f.reduced(&point[1])];
    let generator1 = g1.jacobian(&Some((f.reduced(&G1_X), f.reduced(&G1_Y))));
    let generator2 = (convert(&G2_X), convert(&G2_Y));
    let s = g2.jacobian(&Some((convert(&KZG_S_G2[0]), convert(&KZG_S_G2[1]))));

    // e(C - y G1, -G2) e(proof, (s - z) G2) is one.
    let left = g1.add(
        &g1.jacobian(&commitment),
        &g1.mul(&generator1, &minus_y[..4]),
    );
    let z_g2 = g2.mul(&g2.jacobian(&Some(generator2)), &minus_z[..4]);
    let right = g2.add(&s, &z_g2);
    let minus_generator2 = (generator2.0, e.neg(&generator2.1));
    Ok(curves.product_is_one(&[
        (g1.affine(&left), Some(minus_generator2)),
        (proof, g2.affine(&right)),
    ]))
}
