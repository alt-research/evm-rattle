// Points of short Weierstrass curves, y^2 = x^3 + a x + b, over any field.

use crate::field::Arithmetic;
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
    /// `x^3 + a x + b`.
    pub fn right_side(&self, x: &F::Element) -> F::Element {
        let f = self.field;
        let square_plus_a = f.add(&f.square(x), &self.a);
        f.add(&f.mul(&square_plus_a, x), &self.b)
    }
}

/// A group of points. `fp381` has the sums and the proofs, for curves where a is 0.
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
        p.to_affine()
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
        let (x, y) = p.to_affine()?;
        Some(([x.c0, x.c1], [y.c0, y.c1]))
    }

    fn double(&self, p: &G2) -> G2 {
        p.double()
    }

    fn add(&self, p: &G2, q: &G2) -> G2 {
        p.add(*q)
    }
}
