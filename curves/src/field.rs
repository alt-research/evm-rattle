// Prime fields of up to 384 bits, in Montgomery form, and their quadratic
// extensions.

/// An element: six limbs, least significant first, below the modulus. Fields
/// of 256 bits leave the top two at zero.
pub type Fe = [u64; 6];

/// `c0 + c1 * u`, where `u * u` is minus one.
pub type Fe2 = [Fe; 2];

pub const FE_ZERO: Fe = [0; 6];

/// What point arithmetic needs of a field.
pub trait Arithmetic {
    type Element: Copy + PartialEq;

    fn zero(&self) -> Self::Element;
    fn one(&self) -> Self::Element;
    fn add(&self, a: &Self::Element, b: &Self::Element) -> Self::Element;
    fn sub(&self, a: &Self::Element, b: &Self::Element) -> Self::Element;
    fn mul(&self, a: &Self::Element, b: &Self::Element) -> Self::Element;
    fn neg(&self, a: &Self::Element) -> Self::Element;
    /// The inverse, or zero for zero.
    fn invert(&self, a: &Self::Element) -> Self::Element;
    /// Either square root, if there is one. The modulus has to be 3 modulo 4.
    fn sqrt(&self, a: &Self::Element) -> Option<Self::Element>;
    /// The sign of RFC 9380: the parity of the first coordinate that isn't
    /// zero.
    fn is_odd(&self, a: &Self::Element) -> bool;
}

#[derive(Clone, Copy)]
pub struct Field {
    /// How many limbs are in use.
    size: usize,
    modulus: Fe,
    /// Minus the inverse of the modulus, modulo 2^64.
    factor: u64,
    /// One, in Montgomery form.
    one: Fe,
    /// The square of the Montgomery radix, which converts into that form.
    radix_squared: Fe,
}

fn is_at_least(a: &Fe, b: &Fe) -> bool {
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

fn raw_sub(a: &Fe, b: &Fe) -> (Fe, bool) {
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

const FE_ONE: Fe = [1, 0, 0, 0, 0, 0];

impl Field {
    /// The field of an odd prime that leaves the top bit of its last limb
    /// clear, or has at most 256 bits.
    pub fn new(size: usize, modulus: Fe) -> Field {
        // Newton's iteration doubles the number of correct bits each time.
        let mut inverse = 1u64;
        let mut i = 0;
        while i < 6 {
            let error = modulus[0].wrapping_mul(inverse);
            inverse = inverse.wrapping_mul(2u64.wrapping_sub(error));
            i += 1;
        }
        let mut field = Field {
            size,
            modulus,
            factor: inverse.wrapping_neg(),
            one: FE_ZERO,
            radix_squared: FE_ZERO,
        };
        // Double one until it is the radix, and then its square.
        let mut power = FE_ZERO;
        power[0] = 1;
        i = 0;
        while i < 128 * size {
            if i == 64 * size {
                field.one = power;
            }
            power = field.add(&power, &power);
            i += 1;
        }
        field.radix_squared = power;
        field
    }

    /// Converts a number into Montgomery form, if it is below the modulus.
    pub fn element(&self, value: &Fe) -> Option<Fe> {
        if is_at_least(value, &self.modulus) {
            None
        } else {
            Some(self.mul(value, &self.radix_squared))
        }
    }

    /// Converts any number of `size` limbs into Montgomery form.
    pub fn reduced(&self, value: &Fe) -> Fe {
        self.mul(value, &self.radix_squared)
    }

    pub fn small(&self, value: u64) -> Fe {
        self.reduced(&[value, 0, 0, 0, 0, 0])
    }

    /// The number that an element stands for.
    pub fn value(&self, a: &Fe) -> Fe {
        self.mul(a, &[1, 0, 0, 0, 0, 0])
    }

    /// Reads a big-endian number, if it is below the modulus.
    pub fn read(&self, bytes: &[u8]) -> Option<Fe> {
        self.element(&from_be_bytes(bytes))
    }

    /// Writes an element as a big-endian number that fills `out`.
    pub fn write(&self, a: &Fe, out: &mut [u8]) {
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

    /// Montgomery multiplication of `n` limbs, one limb of `b` at a time.
    #[inline(always)]
    fn mul_sized(&self, a: &Fe, b: &Fe, n: usize) -> Fe {
        let mut t = [0u64; 8];
        let mut i = 0;
        while i < n {
            let mut carry = 0u64;
            let mut j = 0;
            while j < n {
                let term = a[j] as u128 * b[i] as u128 + t[j] as u128 + carry as u128;
                t[j] = term as u64;
                carry = (term >> 64) as u64;
                j += 1;
            }
            let sum = t[n] as u128 + carry as u128;
            t[n] = sum as u64;
            t[n + 1] = (sum >> 64) as u64;

            let scale = t[0].wrapping_mul(self.factor);
            let first = scale as u128 * self.modulus[0] as u128 + t[0] as u128;
            carry = (first >> 64) as u64;
            j = 1;
            while j < n {
                let term = scale as u128 * self.modulus[j] as u128 + t[j] as u128 + carry as u128;
                t[j - 1] = term as u64;
                carry = (term >> 64) as u64;
                j += 1;
            }
            let last = t[n] as u128 + carry as u128;
            t[n - 1] = last as u64;
            t[n] = t[n + 1] + (last >> 64) as u64;
            i += 1;
        }
        // With four limbs the fifth may hold a carry, which is still below
        // the six of an element. With six there is none.
        let mut out = FE_ZERO;
        i = 0;
        while i < 6 && i <= n {
            out[i] = t[i];
            i += 1;
        }
        if is_at_least(&out, &self.modulus) {
            raw_sub(&out, &self.modulus).0
        } else {
            out
        }
    }

    /// Half of a number below the modulus, modulo the modulus, which is odd.
    fn halved(&self, a: &Fe) -> Fe {
        if a[0] & 1 == 0 {
            half(a, false)
        } else {
            let (sum, carry) = raw_add(a, &self.modulus);
            half(&sum, carry)
        }
    }

    /// The inverse modulo the modulus of a number below it, as plain numbers, or zero for zero: Euclid's algorithm
    /// with halving for dividing. It keeps `u` as `x a` and `v` as `y a` modulo the modulus, until one of them
    /// is 1.
    fn plain_inverse(&self, a: &Fe) -> Fe {
        let mut u = *a;
        let mut v = self.modulus;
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
                x = self.halved(&x);
            }
            while v[0] & 1 == 0 {
                v = half(&v, false);
                y = self.halved(&y);
            }
            if u == FE_ONE {
                return x;
            }
            if v == FE_ONE {
                return y;
            }
            if is_at_least(&u, &v) {
                u = raw_sub(&u, &v).0;
                x = self.sub(&x, &y);
            } else {
                v = raw_sub(&v, &u).0;
                y = self.sub(&y, &x);
            }
        }
    }

    pub fn square(&self, a: &Fe) -> Fe {
        self.mul(a, a)
    }

    /// `a` to the power of a little-endian number.
    pub fn pow(&self, a: &Fe, exponent: &[u64]) -> Fe {
        let mut result = self.one;
        let mut i = 64 * exponent.len();
        while i > 0 {
            i -= 1;
            result = self.mul(&result, &result);
            if (exponent[i / 64] >> (i % 64)) & 1 == 1 {
                result = self.mul(&result, a);
            }
        }
        result
    }

    /// `(modulus + add) / 2^shift`, for exponents.
    pub fn exponent(&self, add: i64, shift: u32) -> Fe {
        let mut small = FE_ZERO;
        small[0] = add.unsigned_abs();
        // No modulus here is within four of 2^384.
        let mut value = if add < 0 {
            raw_sub(&self.modulus, &small).0
        } else {
            raw_add(&self.modulus, &small).0
        };
        let mut step = 0;
        while step < shift {
            let mut i = 0;
            while i < 6 {
                let above = if i < 5 { value[i + 1] << 63 } else { 0 };
                value[i] = value[i] >> 1 | above;
                i += 1;
            }
            step += 1;
        }
        value
    }

    /// Whether the number is more than half of the modulus.
    pub fn is_large(&self, a: &Fe) -> bool {
        let half = self.exponent(1, 1);
        is_at_least(&self.value(a), &half)
    }
}

impl Arithmetic for Field {
    type Element = Fe;

    fn zero(&self) -> Fe {
        FE_ZERO
    }

    fn one(&self) -> Fe {
        self.one
    }

    fn add(&self, a: &Fe, b: &Fe) -> Fe {
        // Six limbs hold the sum of any two elements.
        let sum = raw_add(a, b).0;
        if is_at_least(&sum, &self.modulus) {
            raw_sub(&sum, &self.modulus).0
        } else {
            sum
        }
    }

    fn sub(&self, a: &Fe, b: &Fe) -> Fe {
        let (difference, borrow) = raw_sub(a, b);
        if borrow {
            raw_add(&difference, &self.modulus).0
        } else {
            difference
        }
    }

    /// Montgomery multiplication. The two sizes that the curves use have a copy each, in which the compiler knows how
    /// often each loop runs.
    fn mul(&self, a: &Fe, b: &Fe) -> Fe {
        if self.size == 4 {
            self.mul_sized(a, b, 4)
        } else if self.size == 6 {
            self.mul_sized(a, b, 6)
        } else {
            self.mul_sized(a, b, self.size)
        }
    }

    fn neg(&self, a: &Fe) -> Fe {
        self.sub(&FE_ZERO, a)
    }

    fn invert(&self, a: &Fe) -> Fe {
        // The inverse of a R is 1 / (a R), and an element is that times R^2: twice a product with R^2, which each
        // time takes one R away.
        let plain = self.plain_inverse(a);
        self.mul(&self.mul(&plain, &self.radix_squared), &self.radix_squared)
    }

    fn sqrt(&self, a: &Fe) -> Option<Fe> {
        let root = self.pow(a, &self.exponent(1, 2));
        if self.square(&root) == *a {
            Some(root)
        } else {
            None
        }
    }

    fn is_odd(&self, a: &Fe) -> bool {
        self.value(a)[0] & 1 == 1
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
pub struct Extension {
    pub base: Field,
}

impl Extension {
    pub fn conjugate(&self, a: &Fe2) -> Fe2 {
        [a[0], self.base.neg(&a[1])]
    }

    pub fn scale(&self, a: &Fe2, by: &Fe) -> Fe2 {
        [self.base.mul(&a[0], by), self.base.mul(&a[1], by)]
    }

    pub fn small(&self, c0: u64, c1: u64) -> Fe2 {
        [self.base.small(c0), self.base.small(c1)]
    }

    pub fn pow(&self, a: &Fe2, exponent: &[u64]) -> Fe2 {
        let mut result = self.one();
        let mut i = 64 * exponent.len();
        while i > 0 {
            i -= 1;
            result = self.mul(&result, &result);
            if (exponent[i / 64] >> (i % 64)) & 1 == 1 {
                result = self.mul(&result, a);
            }
        }
        result
    }
}

impl Arithmetic for Extension {
    type Element = Fe2;

    fn zero(&self) -> Fe2 {
        [FE_ZERO, FE_ZERO]
    }

    fn one(&self) -> Fe2 {
        [self.base.one(), FE_ZERO]
    }

    fn add(&self, a: &Fe2, b: &Fe2) -> Fe2 {
        [self.base.add(&a[0], &b[0]), self.base.add(&a[1], &b[1])]
    }

    fn sub(&self, a: &Fe2, b: &Fe2) -> Fe2 {
        [self.base.sub(&a[0], &b[0]), self.base.sub(&a[1], &b[1])]
    }

    fn mul(&self, a: &Fe2, b: &Fe2) -> Fe2 {
        let f = &self.base;
        let low = f.mul(&a[0], &b[0]);
        let high = f.mul(&a[1], &b[1]);
        let cross = f.mul(&f.add(&a[0], &a[1]), &f.add(&b[0], &b[1]));
        [f.sub(&low, &high), f.sub(&f.sub(&cross, &low), &high)]
    }

    fn invert(&self, a: &Fe2) -> Fe2 {
        let f = &self.base;
        let norm = f.add(&f.square(&a[0]), &f.square(&a[1]));
        let inverse = f.invert(&norm);
        [f.mul(&a[0], &inverse), f.neg(&f.mul(&a[1], &inverse))]
    }

    fn neg(&self, a: &Fe2) -> Fe2 {
        [self.base.neg(&a[0]), self.base.neg(&a[1])]
    }

    // A square root, by algorithm 9 of Adj and Rodriguez-Henriquez, "Square
    // root computation over even extension fields".
    fn sqrt(&self, a: &Fe2) -> Option<Fe2> {
        let base = &self.base;
        let power = self.pow(a, &base.exponent(-3, 2));
        let start = self.mul(&power, a);
        let alpha = self.mul(&power, &start);
        let minus_one = [base.neg(&base.one()), FE_ZERO];
        let root = if alpha == minus_one {
            [base.neg(&start[1]), start[0]]
        } else {
            let shifted = self.add(&self.one(), &alpha);
            self.mul(&self.pow(&shifted, &base.exponent(-1, 1)), &start)
        };
        if self.mul(&root, &root) == *a {
            Some(root)
        } else {
            None
        }
    }

    fn is_odd(&self, a: &Fe2) -> bool {
        if a[0] == FE_ZERO {
            self.base.is_odd(&a[1])
        } else {
            self.base.is_odd(&a[0])
        }
    }
}
