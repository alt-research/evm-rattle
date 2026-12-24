// The curve of the precompiled contracts at 6, 7 and 8, which EIP-196 and
// EIP-197 call alt_bn128.

use crate::InvalidInput;
use crate::field::{Arithmetic, Extension, Prime, Small};
use crate::pairing::{Tower, Twelve};
use crate::point::Curve;
use fp254::Fp;

/// The curve's parameter u: the prime and the order are polynomials in it.
const U: u64 = 4965661367192848881;

/// 6 u + 2
const LOOP_COUNT: u128 = 29793968203157093288;

pub struct Bn254 {
    field: Small,
    ext: Extension<Small>,
}

impl Default for Bn254 {
    fn default() -> Bn254 {
        Bn254::new()
    }
}

impl Bn254 {
    pub fn new() -> Bn254 {
        let field = Small::new();
        Bn254 {
            field,
            ext: Extension { base: field },
        }
    }

    /// The twist, with b = 3 / (9 + u).
    fn g2(&self) -> Curve<'_, Extension<Small>> {
        let e = &self.ext;
        Curve {
            field: e,
            a: e.zero(),
            b: e.mul(&e.small(3, 0), &e.invert(&e.small(9, 1))),
        }
    }

    /// Whether the product of the pairings of all pairs is one. Each pair has
    /// 192 bytes.
    pub fn pairing(&self, input: &[u8]) -> Result<bool, InvalidInput> {
        if input.len() % 192 != 0 {
            return Err(InvalidInput);
        }
        let e = &self.ext;
        let tower = Tower::new(self.ext, self.g2().b);
        let mut product = tower.one();
        let mut rest = input;
        while rest.len() >= 192 {
            let p = bn254::point1(&self.field.base, rest, 0).ok_or(InvalidInput)?;
            let q = bn254::point2(&self.field.base, rest, 64).ok_or(InvalidInput)?;
            rest = &rest[192..];
            let (Some(p), Some((x, y))) = (p, q) else {
                continue;
            };
            let q = ([x.c0, x.c1], [y.c0, y.c1]);
            let (mut f, mut t) = tower.miller_loop(LOOP_COUNT, &q, &p);
            // Two more steps, with q to the powers p and -p^2.
            let frobenius = |point: &([Fp; 2], [Fp; 2])| {
                (
                    e.mul(&e.conjugate(&point.0), &tower.gamma[2]),
                    e.mul(&e.conjugate(&point.1), &tower.gamma[3]),
                )
            };
            let q1 = frobenius(&q);
            let q2 = frobenius(&q1);
            let minus_q2 = (q2.0, e.neg(&q2.1));
            f = tower.add_step(&f, &mut t, &q1, &p);
            f = tower.add_step(&f, &mut t, &minus_q2, &p);
            product = tower.mul(&product, &f);
        }
        let easy = tower.easy_power(&product);
        let result = hard_power(&tower, &easy);
        Ok(result == tower.one())
    }
}

/// The power (p^4 - p^2 + 1) / r of what the easy power gave, on which conjugation inverts. The exponent is
/// p^3 + (6 u^2 + 1) p^2 - (36 u^3 + 18 u^2 + 12 u - 1) p - (36 u^3 + 30 u^2 + 18 u + 2), so the powers u, u^2 and
/// u^3 make it up, with powers of p and conjugates, which are cheap.
fn hard_power(tower: &Tower<Small>, f: &Twelve<Small>) -> Twelve<Small> {
    let to_p = |a: &Twelve<Small>| tower.frobenius(a);
    let fu = tower.cyclotomic_pow(f, &[U]);
    let fu2 = tower.cyclotomic_pow(&fu, &[U]);
    let fu3 = tower.cyclotomic_pow(&fu2, &[U]);
    let fp = to_p(f);
    let fp2 = to_p(&fp);
    let y0 = tower.mul(&tower.mul(&fp, &fp2), &to_p(&fp2));
    let y1 = tower.conjugate(f);
    let y2 = to_p(&to_p(&fu2));
    let y3 = tower.conjugate(&to_p(&fu));
    let y4 = tower.conjugate(&tower.mul(&fu, &to_p(&fu2)));
    let y5 = tower.conjugate(&fu2);
    let y6 = tower.conjugate(&tower.mul(&fu3, &to_p(&fu3)));
    // y0 y1^2 y2^6 y3^12 y4^18 y5^30 y6^36
    let mut t0 = tower.mul(&tower.mul(&tower.mul(&y6, &y6), &y4), &y5);
    let mut t1 = tower.mul(&tower.mul(&y3, &y5), &t0);
    t0 = tower.mul(&t0, &y2);
    t1 = tower.mul(&tower.mul(&t1, &t1), &t0);
    t1 = tower.mul(&t1, &t1);
    t0 = tower.mul(&t1, &y1);
    t1 = tower.mul(&t1, &y0);
    t0 = tower.mul(&t0, &t0);
    tower.mul(&t0, &t1)
}
