// The fields of the two primes, and their quadratic extensions.

use fp254::{Fp12 as Fp12_254, Fp2 as Fp2_254, Fp6 as Fp6_254};
use fp381::{Fp12, Fp2, Fp6};
use word::U256;

/// A number: six limbs, least significant first. Fields of 256 bits leave the
/// top two at zero.
pub type Fe = [u64; 6];

pub const FE_ZERO: Fe = [0; 6];
const FE_ONE: Fe = [1, 0, 0, 0, 0, 0];

/// What point arithmetic needs of a field.
pub trait Arithmetic {
    type Element: Copy + PartialEq;

    fn zero(&self) -> Self::Element;
    fn one(&self) -> Self::Element;
    fn add(&self, a: &Self::Element, b: &Self::Element) -> Self::Element;
    fn sub(&self, a: &Self::Element, b: &Self::Element) -> Self::Element;
    fn mul(&self, a: &Self::Element, b: &Self::Element) -> Self::Element;
    fn neg(&self, a: &Self::Element) -> Self::Element;
    fn square(&self, a: &Self::Element) -> Self::Element;
    /// The inverse, or zero for zero.
    fn invert(&self, a: &Self::Element) -> Self::Element;
    /// Either square root, if there is one. The modulus has to be 3 modulo 4.
    fn sqrt(&self, a: &Self::Element) -> Option<Self::Element>;
    /// The sign of RFC 9380: the parity of the first coordinate that isn't
    /// zero.
    fn is_odd(&self, a: &Self::Element) -> bool;
}

/// What the quadratic extension needs of the field of a prime below it, and how numbers get in and out. The modulus
/// has to be 3 modulo 4 for the extension.
pub trait Prime: Arithmetic {
    /// The modulus, as a number
    fn modulus(&self) -> Fe;
    /// The element that a number is modulo the modulus. For BN254 the number has four limbs.
    fn reduced(&self, value: &Fe) -> Self::Element;
    /// The number that an element stands for
    fn value(&self, a: &Self::Element) -> Fe;
    /// (a0 + a1 u) (b0 + b1 u), where u u is minus one
    fn mul2(&self, a: &[Self::Element; 2], b: &[Self::Element; 2]) -> [Self::Element; 2];
    fn square2(&self, a: &[Self::Element; 2]) -> [Self::Element; 2];
    /// The inverse of a0 + a1 u, or zero for zero
    fn invert2(&self, a: &[Self::Element; 2]) -> [Self::Element; 2];
    /// The product of degree 12, of polynomials in w of degree five over the quadratic extension, where w^6 is
    /// xi: 1 + u modulo the prime of BLS12-381, and 9 + u modulo that of BN254
    fn mul12(&self, a: &[[Self::Element; 2]; 6], b: &[[Self::Element; 2]; 6]) -> [[Self::Element; 2]; 6];
    fn square12(&self, a: &[[Self::Element; 2]; 6]) -> [[Self::Element; 2]; 6];
    /// The power p
    fn frobenius12(&self, a: &[[Self::Element; 2]; 6]) -> [[Self::Element; 2]; 6];
    /// xi^(k (p - 1) / 6) for k from 0 to 5: w^k to the power p is w^k times this
    fn gammas(&self) -> [[Self::Element; 2]; 6];
    /// The square, for elements of the cyclotomic subgroup only
    fn cyclotomic_square12(&self, a: &[[Self::Element; 2]; 6]) -> [[Self::Element; 2]; 6];
    /// The power (p^6 - 1) (p^2 + 1), which lands in the cyclotomic subgroup
    fn easy_power12(&self, a: &[[Self::Element; 2]; 6]) -> [[Self::Element; 2]; 6];
    /// Times a line of Miller's loop, which has three of the twelve coefficients. Their places depend on the twist.
    /// BLS12-381's maps (x, y) to (x / w^2, y / w^3), and the line is constant + linear w^2 + height w^3. BN254's maps
    /// it to (x w^2, y w^3), and the line is height + linear w + constant w^3.
    fn mul_line12(
        &self,
        f: &[[Self::Element; 2]; 6],
        constant: &[Self::Element; 2],
        linear: &[Self::Element; 2],
        height: &[Self::Element; 2],
    ) -> [[Self::Element; 2]; 6];

    fn small(&self, value: u64) -> Self::Element {
        self.reduced(&[value, 0, 0, 0, 0, 0])
    }

    /// Reads a big-endian number, if it is below the modulus.
    fn read(&self, bytes: &[u8]) -> Option<Self::Element> {
        let value = from_be_bytes(bytes);
        if is_at_least(&value, &self.modulus()) {
            None
        } else {
            Some(self.reduced(&value))
        }
    }

    /// Writes an element as a big-endian number that fills `out`.
    fn write(&self, a: &Self::Element, out: &mut [u8]) {
        let value = self.value(a);
        let count = out.len();
        let mut i = 0;
        while i < count {
            out[count - 1 - i] = if i < 48 {
                (value[i / 8] >> (8 * (i % 8))) as u8
            } else {
                0
            };
            i += 1;
        }
    }

    /// `(modulus + add) / 2^shift`, for exponents.
    fn exponent(&self, add: i64, shift: u32) -> Fe {
        let mut small = FE_ZERO;
        small[0] = add.unsigned_abs();
        // No modulus here is within four of 2^384.
        let mut value = if add < 0 {
            raw_sub(&self.modulus(), &small).0
        } else {
            raw_add(&self.modulus(), &small).0
        };
        let mut step = 0;
        while step < shift {
            value = half(&value, false);
            step += 1;
        }
        value
    }

    /// Whether the number is more than half of the modulus.
    fn is_large(&self, a: &Self::Element) -> bool {
        is_at_least(&self.value(a), &self.exponent(1, 1))
    }

}

pub fn is_at_least(a: &Fe, b: &Fe) -> bool {
    let mut i = 6;
    while i > 0 {
        i -= 1;
        if a[i] != b[i] {
            return a[i] > b[i];
        }
    }
    true
}

fn raw_add(a: &Fe, b: &Fe) -> (Fe, bool) {
    let mut out = FE_ZERO;
    let mut carry = 0u128;
    let mut i = 0;
    while i < 6 {
        let sum = a[i] as u128 + b[i] as u128 + carry;
        out[i] = sum as u64;
        carry = sum >> 64;
        i += 1;
    }
    (out, carry != 0)
}

pub fn raw_sub(a: &Fe, b: &Fe) -> (Fe, bool) {
    let mut out = FE_ZERO;
    let mut borrow = false;
    let mut i = 0;
    while i < 6 {
        let (first, under) = a[i].overflowing_sub(b[i]);
        let (second, under_again) = first.overflowing_sub(borrow as u64);
        out[i] = second;
        borrow = under || under_again;
        i += 1;
    }
    (out, borrow)
}

/// Half of a number that has one more bit, `carry`, above its limbs.
fn half(a: &Fe, carry: bool) -> Fe {
    let mut out = FE_ZERO;
    let mut i = 0;
    while i < 6 {
        let above = if i < 5 { a[i + 1] << 63 } else { (carry as u64) << 63 };
        out[i] = a[i] >> 1 | above;
        i += 1;
    }
    out
}

/// `a - b` modulo the modulus, of two numbers below it
fn apart(a: &Fe, b: &Fe, modulus: &Fe) -> Fe {
    let (difference, borrow) = raw_sub(a, b);
    if borrow {
        raw_add(&difference, modulus).0
    } else {
        difference
    }
}

/// Half of a number below the modulus, modulo the modulus, which is odd.
fn halved(a: &Fe, modulus: &Fe) -> Fe {
    if a[0] & 1 == 0 {
        half(a, false)
    } else {
        let (sum, carry) = raw_add(a, modulus);
        half(&sum, carry)
    }
}

/// The inverse modulo the modulus of a number below it, as plain numbers, or zero for zero: Euclid's algorithm
/// with halving for dividing. It keeps `u` as `x a` and `v` as `y a` modulo the modulus, until one of them
/// is 1.
fn plain_inverse(a: &Fe, modulus: &Fe) -> Fe {
    let mut u = *a;
    let mut v = *modulus;
    let mut x = FE_ONE;
    let mut y = FE_ZERO;
    loop {
        // Only zero, or a number that shares a factor with the modulus, comes here: a prime has no such
        // number below it.
        if u == FE_ZERO {
            return FE_ZERO;
        }
        while u[0] & 1 == 0 {
            u = half(&u, false);
            x = halved(&x, modulus);
        }
        while v[0] & 1 == 0 {
            v = half(&v, false);
            y = halved(&y, modulus);
        }
        if u == FE_ONE {
            return x;
        }
        if v == FE_ONE {
            return y;
        }
        if is_at_least(&u, &v) {
            u = raw_sub(&u, &v).0;
            x = apart(&x, &y, modulus);
        } else {
            v = raw_sub(&v, &u).0;
            y = apart(&y, &x, modulus);
        }
    }
}

/// The field of BLS12-381. Its sums, differences and products are proved, in `fp381`.
#[derive(Clone, Copy)]
pub struct Large;

/// The prime of BLS12-381
const LARGE: Fe = [
    0xb9feffffffffaaab,
    0x1eabfffeb153ffff,
    0x6730d2a0f6b0f624,
    0x64774b84f38512bf,
    0x4b1ba7b6434bacd7,
    0x1a0111ea397fe69a,
];

/// The field of BN254. Its sums, differences and products are proved, in `fp254` and `field`.
#[derive(Clone, Copy)]
pub struct Small {
    pub base: fp254::Base,
}

/// The prime of BN254
const SMALL: Fe = [
    0x3c208c16d87cfd47,
    0x97816a916871ca8d,
    0xb85045b68181585d,
    0x30644e72e131a029,
    0,
    0,
];

impl Small {
    pub fn new() -> Small {
        Small { base: fp254::Base::new() }
    }
}

impl Arithmetic for Large {
    type Element = fp381::Fp;

    #[inline]
    fn zero(&self) -> fp381::Fp {
        fp381::Fp::zero()
    }

    #[inline]
    fn one(&self) -> fp381::Fp {
        fp381::Fp::one()
    }

    #[inline]
    fn add(&self, a: &fp381::Fp, b: &fp381::Fp) -> fp381::Fp {
        a.add(*b)
    }

    #[inline]
    fn sub(&self, a: &fp381::Fp, b: &fp381::Fp) -> fp381::Fp {
        a.sub(*b)
    }

    #[inline]
    fn mul(&self, a: &fp381::Fp, b: &fp381::Fp) -> fp381::Fp {
        a.mul(*b)
    }

    #[inline]
    fn square(&self, a: &fp381::Fp) -> fp381::Fp {
        a.square()
    }

    fn neg(&self, a: &fp381::Fp) -> fp381::Fp {
        a.neg()
    }

    fn invert(&self, a: &fp381::Fp) -> fp381::Fp {
        // The binary method is fast, and `invert_from` checks it.
        a.invert_from(self.reduced(&plain_inverse(&self.value(a), &LARGE)))
    }

    fn sqrt(&self, a: &fp381::Fp) -> Option<fp381::Fp> {
        a.sqrt()
    }

    fn is_odd(&self, a: &fp381::Fp) -> bool {
        self.value(a)[0] & 1 == 1
    }
}

impl Prime for Large {
    fn modulus(&self) -> Fe {
        LARGE
    }

    fn reduced(&self, value: &Fe) -> fp381::Fp {
        fp381::Fp::of(fp381::Limbs::of(value))
    }

    fn mul2(&self, a: &[fp381::Fp; 2], b: &[fp381::Fp; 2]) -> [fp381::Fp; 2] {
        let product = Fp2::new(a[0], a[1]).mul(Fp2::new(b[0], b[1]));
        [product.c0, product.c1]
    }

    fn square2(&self, a: &[fp381::Fp; 2]) -> [fp381::Fp; 2] {
        let square = Fp2::new(a[0], a[1]).square();
        [square.c0, square.c1]
    }

    fn invert2(&self, a: &[fp381::Fp; 2]) -> [fp381::Fp; 2] {
        let inverse = self.invert(&a[0].square().add(a[1].square()));
        let guess = Fp2::new(a[0].mul(inverse), a[1].mul(inverse).neg());
        let result = Fp2::new(a[0], a[1]).invert_from(guess);
        [result.c0, result.c1]
    }

    fn mul12(&self, a: &[[fp381::Fp; 2]; 6], b: &[[fp381::Fp; 2]; 6]) -> [[fp381::Fp; 2]; 6] {
        out_of_tower(&into_tower(a).mul(into_tower(b)))
    }

    fn square12(&self, a: &[[fp381::Fp; 2]; 6]) -> [[fp381::Fp; 2]; 6] {
        out_of_tower(&into_tower(a).square())
    }

    fn frobenius12(&self, a: &[[fp381::Fp; 2]; 6]) -> [[fp381::Fp; 2]; 6] {
        out_of_tower(&into_tower(a).frobenius())
    }

    fn cyclotomic_square12(&self, a: &[[fp381::Fp; 2]; 6]) -> [[fp381::Fp; 2]; 6] {
        out_of_tower(&into_tower(a).cyclotomic_square())
    }

    fn easy_power12(&self, a: &[[fp381::Fp; 2]; 6]) -> [[fp381::Fp; 2]; 6] {
        out_of_tower(&into_tower(a).easy_power())
    }

    fn gammas(&self) -> [[fp381::Fp; 2]; 6] {
        let g = Fp12::gammas();
        [
            [fp381::Fp::one(), fp381::Fp::zero()],
            [g.g1.c0, g.g1.c1],
            [g.g2.c0, g.g2.c1],
            [g.g3.c0, g.g3.c1],
            [g.g4.c0, g.g4.c1],
            [g.g5.c0, g.g5.c1],
        ]
    }

    fn mul_line12(
        &self,
        f: &[[fp381::Fp; 2]; 6],
        constant: &[fp381::Fp; 2],
        linear: &[fp381::Fp; 2],
        height: &[fp381::Fp; 2],
    ) -> [[fp381::Fp; 2]; 6] {
        let line = into_tower(f).mul_by_line(
            Fp2::new(constant[0], constant[1]),
            Fp2::new(linear[0], linear[1]),
            Fp2::new(height[0], height[1]),
        );
        out_of_tower(&line)
    }

    fn value(&self, a: &fp381::Fp) -> Fe {
        a.number().digits()
    }
}

// The tower has c0 + c1 w, where c0 and c1 are polynomials in v = w w. So w^i is v^(i / 2) w^(i % 2).
fn into_tower(a: &[[fp381::Fp; 2]; 6]) -> Fp12 {
    Fp12 {
        c0: Fp6 { c0: Fp2::new(a[0][0], a[0][1]), c1: Fp2::new(a[2][0], a[2][1]), c2: Fp2::new(a[4][0], a[4][1]) },
        c1: Fp6 { c0: Fp2::new(a[1][0], a[1][1]), c1: Fp2::new(a[3][0], a[3][1]), c2: Fp2::new(a[5][0], a[5][1]) },
    }
}

fn out_of_tower(a: &Fp12) -> [[fp381::Fp; 2]; 6] {
    [
        [a.c0.c0.c0, a.c0.c0.c1],
        [a.c1.c0.c0, a.c1.c0.c1],
        [a.c0.c1.c0, a.c0.c1.c1],
        [a.c1.c1.c0, a.c1.c1.c1],
        [a.c0.c2.c0, a.c0.c2.c1],
        [a.c1.c2.c0, a.c1.c2.c1],
    ]
}

fn into_tower_254(a: &[[fp254::Fp; 2]; 6]) -> Fp12_254 {
    Fp12_254 {
        c0: Fp6_254 {
            c0: Fp2_254 { c0: a[0][0], c1: a[0][1] },
            c1: Fp2_254 { c0: a[2][0], c1: a[2][1] },
            c2: Fp2_254 { c0: a[4][0], c1: a[4][1] },
        },
        c1: Fp6_254 {
            c0: Fp2_254 { c0: a[1][0], c1: a[1][1] },
            c1: Fp2_254 { c0: a[3][0], c1: a[3][1] },
            c2: Fp2_254 { c0: a[5][0], c1: a[5][1] },
        },
    }
}

fn out_of_tower_254(a: &Fp12_254) -> [[fp254::Fp; 2]; 6] {
    [
        [a.c0.c0.c0, a.c0.c0.c1],
        [a.c1.c0.c0, a.c1.c0.c1],
        [a.c0.c1.c0, a.c0.c1.c1],
        [a.c1.c1.c0, a.c1.c1.c1],
        [a.c0.c2.c0, a.c0.c2.c1],
        [a.c1.c2.c0, a.c1.c2.c1],
    ]
}

impl Arithmetic for Small {
    type Element = fp254::Fp;

    #[inline]
    fn zero(&self) -> fp254::Fp {
        self.base.zero()
    }

    #[inline]
    fn one(&self) -> fp254::Fp {
        self.base.one()
    }

    #[inline]
    fn add(&self, a: &fp254::Fp, b: &fp254::Fp) -> fp254::Fp {
        self.base.add(*a, *b)
    }

    #[inline]
    fn sub(&self, a: &fp254::Fp, b: &fp254::Fp) -> fp254::Fp {
        self.base.sub(*a, *b)
    }

    #[inline]
    fn mul(&self, a: &fp254::Fp, b: &fp254::Fp) -> fp254::Fp {
        self.base.mul(*a, *b)
    }

    #[inline]
    fn square(&self, a: &fp254::Fp) -> fp254::Fp {
        self.base.mul(*a, *a)
    }

    fn neg(&self, a: &fp254::Fp) -> fp254::Fp {
        self.base.neg(*a)
    }

    fn invert(&self, a: &fp254::Fp) -> fp254::Fp {
        // The binary method is fast, and `invert_from` checks it.
        self.base.invert_from(*a, self.reduced(&plain_inverse(&self.value(a), &SMALL)))
    }

    fn sqrt(&self, a: &fp254::Fp) -> Option<fp254::Fp> {
        self.base.sqrt(*a)
    }

    fn is_odd(&self, a: &fp254::Fp) -> bool {
        self.value(a)[0] & 1 == 1
    }
}

impl Prime for Small {
    fn modulus(&self) -> Fe {
        SMALL
    }

    fn reduced(&self, value: &Fe) -> fp254::Fp {
        self.base.of(U256::new(value[0], value[1], value[2], value[3]))
    }

    fn mul2(&self, a: &[fp254::Fp; 2], b: &[fp254::Fp; 2]) -> [fp254::Fp; 2] {
        let product = self.base.mul2(Fp2_254 { c0: a[0], c1: a[1] }, Fp2_254 { c0: b[0], c1: b[1] });
        [product.c0, product.c1]
    }

    fn square2(&self, a: &[fp254::Fp; 2]) -> [fp254::Fp; 2] {
        let square = self.base.square2(Fp2_254 { c0: a[0], c1: a[1] });
        [square.c0, square.c1]
    }

    fn invert2(&self, a: &[fp254::Fp; 2]) -> [fp254::Fp; 2] {
        let f = &self.base;
        let inverse = self.invert(&f.add(f.mul(a[0], a[0]), f.mul(a[1], a[1])));
        let guess = Fp2_254 { c0: f.mul(a[0], inverse), c1: f.neg(f.mul(a[1], inverse)) };
        let result = f.invert2_from(Fp2_254 { c0: a[0], c1: a[1] }, guess);
        [result.c0, result.c1]
    }

    fn mul12(&self, a: &[[fp254::Fp; 2]; 6], b: &[[fp254::Fp; 2]; 6]) -> [[fp254::Fp; 2]; 6] {
        out_of_tower_254(&self.base.mul12(into_tower_254(a), into_tower_254(b)))
    }

    fn square12(&self, a: &[[fp254::Fp; 2]; 6]) -> [[fp254::Fp; 2]; 6] {
        out_of_tower_254(&self.base.square12(into_tower_254(a)))
    }

    fn frobenius12(&self, a: &[[fp254::Fp; 2]; 6]) -> [[fp254::Fp; 2]; 6] {
        out_of_tower_254(&self.base.frobenius12(into_tower_254(a)))
    }

    fn cyclotomic_square12(&self, a: &[[fp254::Fp; 2]; 6]) -> [[fp254::Fp; 2]; 6] {
        out_of_tower_254(&self.base.cyclotomic_square12(into_tower_254(a)))
    }

    fn easy_power12(&self, a: &[[fp254::Fp; 2]; 6]) -> [[fp254::Fp; 2]; 6] {
        out_of_tower_254(&self.base.easy_power12(into_tower_254(a)))
    }

    fn gammas(&self) -> [[fp254::Fp; 2]; 6] {
        let g = self.base.gammas();
        [
            [self.base.one(), self.base.zero()],
            [g.g1.c0, g.g1.c1],
            [g.g2.c0, g.g2.c1],
            [g.g3.c0, g.g3.c1],
            [g.g4.c0, g.g4.c1],
            [g.g5.c0, g.g5.c1],
        ]
    }

    fn mul_line12(
        &self,
        f: &[[fp254::Fp; 2]; 6],
        constant: &[fp254::Fp; 2],
        linear: &[fp254::Fp; 2],
        height: &[fp254::Fp; 2],
    ) -> [[fp254::Fp; 2]; 6] {
        let line = self.base.mul12_by_line(
            into_tower_254(f),
            Fp2_254 { c0: constant[0], c1: constant[1] },
            Fp2_254 { c0: linear[0], c1: linear[1] },
            Fp2_254 { c0: height[0], c1: height[1] },
        );
        out_of_tower_254(&line)
    }

    fn value(&self, a: &fp254::Fp) -> Fe {
        from_be_bytes(&self.base.number(*a).to_be_bytes())
    }
}

/// Reads a big-endian number of at most 48 bytes. Any before those are
/// ignored.
pub fn from_be_bytes(bytes: &[u8]) -> Fe {
    let mut out = FE_ZERO;
    let mut i = 0;
    while i < 48 && i < bytes.len() {
        out[i / 8] |= (bytes[bytes.len() - 1 - i] as u64) << (8 * (i % 8));
        i += 1;
    }
    out
}

/// The extension of a field whose modulus is 3 modulo 4 by a root of minus
/// one.
#[derive(Clone, Copy)]
pub struct Extension<F> {
    pub base: F,
}

impl<F: Prime> Extension<F> {
    pub fn conjugate(&self, a: &[F::Element; 2]) -> [F::Element; 2] {
        [a[0], self.base.neg(&a[1])]
    }

    pub fn scale(&self, a: &[F::Element; 2], by: &F::Element) -> [F::Element; 2] {
        [self.base.mul(&a[0], by), self.base.mul(&a[1], by)]
    }

    pub fn small(&self, c0: u64, c1: u64) -> [F::Element; 2] {
        [self.base.small(c0), self.base.small(c1)]
    }

    pub fn pow(&self, a: &[F::Element; 2], exponent: &[u64]) -> [F::Element; 2] {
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
}

impl<F: Prime> Arithmetic for Extension<F> {
    type Element = [F::Element; 2];

    fn zero(&self) -> [F::Element; 2] {
        [self.base.zero(), self.base.zero()]
    }

    fn one(&self) -> [F::Element; 2] {
        [self.base.one(), self.base.zero()]
    }

    fn add(&self, a: &[F::Element; 2], b: &[F::Element; 2]) -> [F::Element; 2] {
        [self.base.add(&a[0], &b[0]), self.base.add(&a[1], &b[1])]
    }

    fn sub(&self, a: &[F::Element; 2], b: &[F::Element; 2]) -> [F::Element; 2] {
        [self.base.sub(&a[0], &b[0]), self.base.sub(&a[1], &b[1])]
    }

    fn mul(&self, a: &[F::Element; 2], b: &[F::Element; 2]) -> [F::Element; 2] {
        self.base.mul2(a, b)
    }

    fn square(&self, a: &[F::Element; 2]) -> [F::Element; 2] {
        self.base.square2(a)
    }

    fn invert(&self, a: &[F::Element; 2]) -> [F::Element; 2] {
        self.base.invert2(a)
    }

    fn neg(&self, a: &[F::Element; 2]) -> [F::Element; 2] {
        [self.base.neg(&a[0]), self.base.neg(&a[1])]
    }

    // A square root, by algorithm 9 of Adj and Rodriguez-Henriquez, "Square
    // root computation over even extension fields".
    fn sqrt(&self, a: &[F::Element; 2]) -> Option<[F::Element; 2]> {
        let base = &self.base;
        let power = self.pow(a, &base.exponent(-3, 2));
        let start = self.mul(&power, a);
        let alpha = self.mul(&power, &start);
        let minus_one = [base.neg(&base.one()), base.zero()];
        let root = if alpha == minus_one {
            [base.neg(&start[1]), start[0]]
        } else {
            let shifted = self.add(&self.one(), &alpha);
            self.mul(&self.pow(&shifted, &base.exponent(-1, 1)), &start)
        };
        if self.square(&root) == *a {
            Some(root)
        } else {
            None
        }
    }

    fn is_odd(&self, a: &[F::Element; 2]) -> bool {
        if a[0] == self.base.zero() {
            self.base.is_odd(&a[1])
        } else {
            self.base.is_odd(&a[0])
        }
    }
}