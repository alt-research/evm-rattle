// Points of short Weierstrass curves, y^2 = x^3 + a x + b, over any field.

use crate::field::{Arithmetic, Large, Prime, Small};
use fp381::{Fp2, G1, G2};

/// A point in affine coordinates, or `None` at infinity.
pub type Affine<E> = Option<(E, E)>;

/// The equation of a curve
pub struct Curve<'a, F: Arithmetic> {
    pub field: &'a F,
    pub a: F::Element,
    pub b: F::Element,
}

impl<'a, F: Arithmetic> Curve<'a, F> {
    pub fn contains(&self, x: &F::Element, y: &F::Element) -> bool {
        let f = self.field;
        f.square(y) == self.right_side(x)
    }

    /// `x^3 + a x + b`.
    pub fn right_side(&self, x: &F::Element) -> F::Element {
        let f = self.field;
        let square_plus_a = f.add(&f.square(x), &self.a);
        f.add(&f.mul(&square_plus_a, x), &self.b)
    }
}

/// A group of points. `fp381` and `fp254` have the sums and the proofs, for curves where a is 0.
pub trait Group {
    type Element: Copy;
    type Point: Copy;

    fn infinity(&self) -> Self::Point;
    fn is_infinity(&self, p: &Self::Point) -> bool;
    fn jacobian(&self, p: &Affine<Self::Element>) -> Self::Point;
    fn affine(&self, p: &Self::Point) -> Affine<Self::Element>;
    fn double(&self, p: &Self::Point) -> Self::Point;
    fn add(&self, p: &Self::Point, q: &Self::Point) -> Self::Point;

    /// `p` times a little-endian number.
    fn mul(&self, p: &Self::Point, scalar: &[u64]) -> Self::Point {
        let mut result = self.infinity();
        let mut i = 64 * scalar.len();
        while i > 0 {
            i -= 1;
            result = self.double(&result);
            if (scalar[i / 64] >> (i % 64)) & 1 == 1 {
                result = self.add(&result, p);
            }
        }
        result
    }
}

/// G1 of BLS12-381
#[derive(Clone, Copy)]
pub struct LargeG1;

/// G2 of BLS12-381
#[derive(Clone, Copy)]
pub struct LargeG2;

/// G2 of BN254
#[derive(Clone, Copy)]
pub struct SmallG2(pub Small);

impl Group for LargeG1 {
    type Element = fp381::Fp;
    type Point = G1;

    fn infinity(&self) -> G1 {
        G1::infinity()
    }

    fn is_infinity(&self, p: &G1) -> bool {
        p.is_infinity()
    }

    fn jacobian(&self, p: &Affine<fp381::Fp>) -> G1 {
        G1::from_affine(*p)
    }

    fn affine(&self, p: &G1) -> Affine<fp381::Fp> {
        if self.is_infinity(p) {
            return None;
        }
        p.to_affine_from(Large.invert(&p.z))
    }

    fn double(&self, p: &G1) -> G1 {
        p.double()
    }

    fn add(&self, p: &G1, q: &G1) -> G1 {
        p.add(*q)
    }
}

impl Group for LargeG2 {
    type Element = [fp381::Fp; 2];
    type Point = G2;

    fn infinity(&self) -> G2 {
        G2::infinity()
    }

    fn is_infinity(&self, p: &G2) -> bool {
        p.is_infinity()
    }

    fn jacobian(&self, p: &Affine<[fp381::Fp; 2]>) -> G2 {
        G2::from_affine(p.map(|(x, y)| (Fp2::new(x[0], x[1]), Fp2::new(y[0], y[1]))))
    }

    fn affine(&self, p: &G2) -> Affine<[fp381::Fp; 2]> {
        if self.is_infinity(p) {
            return None;
        }
        let guess = Large.invert2(&[p.z.c0, p.z.c1]);
        let (x, y) = p.to_affine_from(Fp2::new(guess[0], guess[1]))?;
        Some(([x.c0, x.c1], [y.c0, y.c1]))
    }

    fn double(&self, p: &G2) -> G2 {
        p.double()
    }

    fn add(&self, p: &G2, q: &G2) -> G2 {
        p.add(*q)
    }
}

impl Group for SmallG2 {
    type Element = [fp254::Fp; 2];
    type Point = fp254::G2;

    fn infinity(&self) -> fp254::G2 {
        self.0.base.infinity_g2()
    }

    fn is_infinity(&self, p: &fp254::G2) -> bool {
        self.0.base.is_infinity_g2(*p)
    }

    fn jacobian(&self, p: &Affine<[fp254::Fp; 2]>) -> fp254::G2 {
        let part = |a: [fp254::Fp; 2]| fp254::Fp2 { c0: a[0], c1: a[1] };
        self.0.base.from_affine_g2(p.map(|(x, y)| (part(x), part(y))))
    }

    fn affine(&self, p: &fp254::G2) -> Affine<[fp254::Fp; 2]> {
        if self.is_infinity(p) {
            return None;
        }
        let guess = self.0.invert2(&[p.z.c0, p.z.c1]);
        let (x, y) = self.0.base.to_affine_from_g2(*p, fp254::Fp2 { c0: guess[0], c1: guess[1] })?;
        Some(([x.c0, x.c1], [y.c0, y.c1]))
    }

    fn double(&self, p: &fp254::G2) -> fp254::G2 {
        self.0.base.double_g2(*p)
    }

    fn add(&self, p: &fp254::G2, q: &fp254::G2) -> fp254::G2 {
        self.0.base.add_g2(*p, *q)
    }
}
