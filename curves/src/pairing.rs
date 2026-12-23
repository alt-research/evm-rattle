// The ate pairing on curves of embedding degree 12 whose twist has degree
// six, which covers BN254 and BLS12-381.
//
// An element of the top field is a polynomial in w of degree five over the
// quadratic extension, where w^6 is a fixed non-residue xi.

use crate::field::{Arithmetic, Extension, Prime};

/// `c0 + c1 * u`, where `u * u` is minus one.
pub type Two<F> = [<F as Arithmetic>::Element; 2];

pub type Twelve<F> = [Two<F>; 6];

/// Which power of w maps the twist to the curve.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Twist {
    /// x w^2 and y w^3, where the twist's b is b / xi.
    Divided,
    /// x / w^2 and y / w^3, where the twist's b is b xi.
    Multiplied,
}

pub struct Tower<F: Prime> {
    pub ext: Extension<F>,
    pub twist: Twist,
    xi: Two<F>,
    /// Three times the b of the twist
    three_b: Two<F>,
    /// Powers of xi^((p - 1) / 6), from the zeroth.
    pub gamma: [Two<F>; 6],
}

/// A point of the twist, not at infinity.
pub type TwistPoint<F> = (Two<F>, Two<F>);

/// A point of the twist as (X, Y, Z), which stands for (X / Z, Y / Z). Z isn't 0.
pub type Projective<F> = (Two<F>, Two<F>, Two<F>);

/// Three coefficients of w and their places.
struct Line<F: Prime> {
    places: [usize; 3],
    values: [Two<F>; 3],
}

impl<F: Prime> Tower<F> {
    /// The tower over `ext`, where w^6 is `xi`, for a twist y^2 = x^3 + b
    pub fn new(ext: Extension<F>, twist: Twist, xi: Two<F>, b: Two<F>) -> Tower<F> {
        // (p - 1) / 6, by dividing (p - 1) / 2 by three from the top.
        let mut exponent = ext.base.exponent(-1, 1);
        let mut rest = 0u128;
        let mut i = 6;
        while i > 0 {
            i -= 1;
            let current = rest << 64 | exponent[i] as u128;
            exponent[i] = (current / 3) as u64;
            rest = current % 3;
        }
        let step = ext.pow(&xi, &exponent);
        let mut gamma = [ext.one(); 6];
        i = 1;
        while i < 6 {
            gamma[i] = ext.mul(&gamma[i - 1], &step);
            i += 1;
        }
        let three_b = ext.add(&ext.add(&b, &b), &b);
        Tower {
            ext,
            twist,
            xi,
            three_b,
            gamma,
        }
    }

    pub fn one(&self) -> Twelve<F> {
        let mut out = [self.ext.zero(); 6];
        out[0] = self.ext.one();
        out
    }

    /// Replaces w^6 and the powers above it.
    fn fold(&self, wide: &[Two<F>; 11]) -> Twelve<F> {
        let e = &self.ext;
        let mut out = [e.zero(); 6];
        let mut i = 0;
        while i < 6 {
            out[i] = wide[i];
            if i < 5 {
                out[i] = e.add(&out[i], &e.mul(&wide[i + 6], &self.xi));
            }
            i += 1;
        }
        out
    }

    pub fn mul(&self, a: &Twelve<F>, b: &Twelve<F>) -> Twelve<F> {
        let e = &self.ext;
        let mut wide = [e.zero(); 11];
        let mut i = 0;
        while i < 6 {
            let mut j = 0;
            while j < 6 {
                wide[i + j] = e.add(&wide[i + j], &e.mul(&a[i], &b[j]));
                j += 1;
            }
            i += 1;
        }
        self.fold(&wide)
    }

    fn square(&self, a: &Twelve<F>) -> Twelve<F> {
        let e = &self.ext;
        let mut wide = [e.zero(); 11];
        let mut i = 0;
        while i < 6 {
            wide[2 * i] = e.add(&wide[2 * i], &e.mul(&a[i], &a[i]));
            let twice = e.add(&a[i], &a[i]);
            let mut j = i + 1;
            while j < 6 {
                wide[i + j] = e.add(&wide[i + j], &e.mul(&twice, &a[j]));
                j += 1;
            }
            i += 1;
        }
        self.fold(&wide)
    }

    fn mul_line(&self, a: &Twelve<F>, line: &Line<F>) -> Twelve<F> {
        let e = &self.ext;
        let mut wide = [e.zero(); 11];
        let mut i = 0;
        while i < 6 {
            let mut j = 0;
            while j < 3 {
                let place = i + line.places[j];
                wide[place] = e.add(&wide[place], &e.mul(&a[i], &line.values[j]));
                j += 1;
            }
            i += 1;
        }
        self.fold(&wide)
    }

    /// The power p^6, which negates w.
    pub fn conjugate(&self, a: &Twelve<F>) -> Twelve<F> {
        let mut out = *a;
        let mut i = 1;
        while i < 6 {
            out[i] = self.ext.neg(&a[i]);
            i += 2;
        }
        out
    }

    /// The power p.
    pub fn frobenius(&self, a: &Twelve<F>) -> Twelve<F> {
        let e = &self.ext;
        let mut out = *a;
        let mut i = 0;
        while i < 6 {
            out[i] = e.mul(&e.conjugate(&a[i]), &self.gamma[i]);
            i += 1;
        }
        out
    }

    fn invert(&self, a: &Twelve<F>) -> Twelve<F> {
        let e = &self.ext;
        // The product has only even powers of w, so it is x + y v + z v^2
        // where v is w^2.
        let conjugate = self.conjugate(a);
        let norm = self.mul(a, &conjugate);
        let (x, y, z) = (&norm[0], &norm[2], &norm[4]);
        let t0 = e.sub(&e.mul(x, x), &e.mul(&self.xi, &e.mul(y, z)));
        let t1 = e.sub(&e.mul(&self.xi, &e.mul(z, z)), &e.mul(x, y));
        let t2 = e.sub(&e.mul(y, y), &e.mul(x, z));
        let cross = e.add(&e.mul(z, &t1), &e.mul(y, &t2));
        let scale = e.invert(&e.add(&e.mul(x, &t0), &e.mul(&self.xi, &cross)));
        let zero = e.zero();
        let inverse = [
            e.mul(&t0, &scale),
            zero,
            e.mul(&t1, &scale),
            zero,
            e.mul(&t2, &scale),
            zero,
        ];
        self.mul(&conjugate, &inverse)
    }

    /// `a` to the power of a little-endian number.
    pub fn pow(&self, a: &Twelve<F>, exponent: &[u64]) -> Twelve<F> {
        let mut result = self.one();
        let mut i = 64 * exponent.len();
        while i > 0 {
            i -= 1;
            result = self.square(&result);
            if (exponent[i / 64] >> (i % 64)) & 1 == 1 {
                result = self.mul(&result, a);
            }
        }
        result
    }

    /// The power (p^6 - 1) (p^2 + 1). After it, conjugation inverts.
    pub fn easy_power(&self, a: &Twelve<F>) -> Twelve<F> {
        let first = self.mul(&self.conjugate(a), &self.invert(a));
        self.mul(&self.frobenius(&self.frobenius(&first)), &first)
    }

    /// The line of three coefficients at their places, which depend on the twist
    fn placed(&self, constant: Two<F>, linear: Two<F>, height: Two<F>) -> Line<F> {
        match self.twist {
            Twist::Divided => Line {
                places: [0, 1, 3],
                values: [height, linear, constant],
            },
            Twist::Multiplied => Line {
                places: [0, 2, 3],
                values: [constant, linear, height],
            },
        }
    }

    /// Multiplies `f` by the tangent at `t`, at the curve's point `p`, and doubles `t`.
    ///
    /// The line is that of slope 3 x^2 / 2 y, times 2 Y Z. A factor of the quadratic extension is lost in the final
    /// exponentiation. The point's coordinates are four times those of the usual formulas, to save the halves.
    pub fn double_step(&self, f: &Twelve<F>, t: &mut Projective<F>, p: &(F::Element, F::Element)) -> Twelve<F> {
        let e = &self.ext;
        let (x, y, z) = (&t.0, &t.1, &t.2);
        let yy = e.mul(y, y);
        let zz = e.mul(z, z);
        let xx = e.mul(x, x);
        let yz = e.mul(y, z);
        let ez = e.mul(&self.three_b, &zz);
        let fz = e.add(&e.add(&ez, &ez), &ez);
        let triple = e.add(&e.add(&xx, &xx), &xx);
        let line = self.placed(
            e.sub(&yy, &ez),
            e.neg(&e.scale(&triple, &p.0)),
            e.scale(&e.add(&yz, &yz), &p.1),
        );
        let xy = e.mul(x, y);
        let sum = e.add(&yy, &fz);
        let ee = e.mul(&ez, &ez);
        let four = e.add(&e.add(&ee, &ee), &e.add(&ee, &ee));
        let twelve = e.add(&e.add(&four, &four), &four);
        let cube = e.mul(&yy, &yz);
        let two_cubes = e.add(&cube, &cube);
        let four_cubes = e.add(&two_cubes, &two_cubes);
        *t = (
            e.mul(&e.add(&xy, &xy), &e.sub(&yy, &fz)),
            e.sub(&e.mul(&sum, &sum), &twelve),
            e.add(&four_cubes, &four_cubes),
        );
        self.mul_line(f, &line)
    }

    /// Multiplies `f` by the line through `t` and `q`, and adds `q` to `t`.
    ///
    /// The line is that of slope (Y - y Z) / (X - x Z), times X - x Z.
    pub fn add_step(&self, f: &Twelve<F>, t: &mut Projective<F>, q: &TwistPoint<F>, p: &(F::Element, F::Element)) -> Twelve<F> {
        let e = &self.ext;
        let (x, y, z) = (&t.0, &t.1, &t.2);
        let theta = e.sub(y, &e.mul(&q.1, z));
        let lambda = e.sub(x, &e.mul(&q.0, z));
        let line = self.placed(
            e.sub(&e.mul(&theta, &q.0), &e.mul(&lambda, &q.1)),
            e.neg(&e.scale(&theta, &p.0)),
            e.scale(&lambda, &p.1),
        );
        let c = e.mul(&theta, &theta);
        let d = e.mul(&lambda, &lambda);
        let cube = e.mul(&lambda, &d);
        let g = e.mul(x, &d);
        let h = e.sub(&e.add(&cube, &e.mul(z, &c)), &e.add(&g, &g));
        *t = (
            e.mul(&lambda, &h),
            e.sub(&e.mul(&theta, &e.sub(&g, &h)), &e.mul(&cube, y)),
            e.mul(z, &cube),
        );
        self.mul_line(f, &line)
    }

    /// Miller's loop for a positive count, and the point that it ends at.
    ///
    /// Both points must be of the pairing's order, so that no step meets
    /// infinity.
    pub fn miller_loop(&self, count: u128, q: &TwistPoint<F>, p: &(F::Element, F::Element)) -> (Twelve<F>, Projective<F>) {
        let mut f = self.one();
        let mut t = (q.0, q.1, self.ext.one());
        let mut i = 127 - count.leading_zeros();
        while i > 0 {
            i -= 1;
            f = self.square(&f);
            f = self.double_step(&f, &mut t, p);
            if (count >> i) & 1 == 1 {
                f = self.add_step(&f, &mut t, q, p);
            }
        }
        (f, t)
    }
}
