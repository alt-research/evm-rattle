#!/usr/bin/env python3
"""Writes the products of the extensions of degree 6 and 12, and their proofs, in fp381 and fp254.

    python3 tools/tower.py        # from the repository's root

Each function is a list of steps. From one list, this writes the code in `src/tower.rt` and the proof in
`proofs/Tower.antt`. A proof writes each part of the result out in the numbers of the arguments, by the contracts of
the steps (`grind_qf`), and then compares the normal forms of that and of the specification (`ring`).

An inverse is proved otherwise: its product with the argument is one, by an identity of `field` and the clause of the
inverse below it. This also writes those identities, in `field/specs/Lemmas/Inverses.antt`, as `ring` reads them.
"""

import os

# ---- The specification, as field/specs/Lib.antt says it. Numbers are strings, and the result is a term of AnTT.


def plus(a, b):
    return f"(plus P {a} {b})"


def minus(a, b):
    return f"(minus P {a} {b})"


def times(a, b):
    return f"(times P {a} {b})"


def plus2(a, b):
    return (plus(a[0], b[0]), plus(a[1], b[1]))


def minus2(a, b):
    return (minus(a[0], b[0]), minus(a[1], b[1]))


def times2(a, b):
    return (minus(times(a[0], b[0]), times(a[1], b[1])), plus(times(a[0], b[1]), times(a[1], b[0])))


def plus6(a, b):
    return tuple(plus2(a[i], b[i]) for i in range(3))


def minus6(a, b):
    return tuple(minus2(a[i], b[i]) for i in range(3))


def times6(xi, a, b):
    return (
        plus2(times2(a[0], b[0]), times2(xi, plus2(times2(a[1], b[2]), times2(a[2], b[1])))),
        plus2(plus2(times2(a[0], b[1]), times2(a[1], b[0])), times2(xi, times2(a[2], b[2]))),
        plus2(plus2(times2(a[0], b[2]), times2(a[1], b[1])), times2(a[2], b[0])),
    )


def by_v(xi, c):
    return (times2(xi, c[2]), c[0], c[1])


def times12(xi, a, b):
    return (
        plus6(times6(xi, a[0], b[0]), by_v(xi, times6(xi, a[1], b[1]))),
        plus6(times6(xi, a[0], b[1]), times6(xi, a[1], b[0])),
    )


def adjugate6(xi, a):
    return (
        minus2(times2(a[0], a[0]), times2(xi, times2(a[1], a[2]))),
        minus2(times2(xi, times2(a[2], a[2])), times2(a[0], a[1])),
        minus2(times2(a[1], a[1]), times2(a[0], a[2])),
    )


def norm6(xi, a):
    t = adjugate6(xi, a)
    return plus2(times2(a[0], t[0]), times2(xi, plus2(times2(a[2], t[1]), times2(a[1], t[2]))))


def norm12(xi, a):
    return minus6(times6(xi, a[0], a[0]), by_v(xi, times6(xi, a[1], a[1])))


# ---- What each step does to the parts of its arguments, and the facts that it gives

Z = ("0", "0")

# kind: the type of the result. sem: what it does to its arguments' numbers. facts: its clauses, if it is of degree 2.
OPS = {
    "add": dict(kind="two", sem=lambda xi, x, y: plus2(x, y), facts=["value"]),
    "sub": dict(kind="two", sem=lambda xi, x, y: minus2(x, y), facts=["value"]),
    "mul": dict(kind="two", sem=lambda xi, x, y: times2(x, y), facts=["real", "imaginary"]),
    "square": dict(kind="two", sem=lambda xi, x: times2(x, x), facts=["real", "imaginary"]),
    # An inverse of degree 2, which stays a name in the proof: its clause says only that it inverts.
    "invert": dict(kind="two", opaque=True),
    "by_xi": dict(kind="two", sem=lambda xi, x: times2(xi, x), facts=["value"]),
    "add6": dict(kind="six", sem=lambda xi, x, y: plus6(x, y)),
    "sub6": dict(kind="six", sem=lambda xi, x, y: minus6(x, y)),
    "mul6": dict(kind="six", sem=lambda xi, x, y: times6(xi, x, y)),
    "by_v6": dict(kind="six", sem=lambda xi, x: by_v(xi, x)),
    "mul6_0": dict(kind="six", sem=lambda xi, x, b0: times6(xi, x, (b0, Z, Z))),
    "mul6_01": dict(kind="six", sem=lambda xi, x, b0, b1: times6(xi, x, (b0, b1, Z))),
    "mul6_1": dict(kind="six", sem=lambda xi, x, b1: times6(xi, x, (Z, b1, Z))),
}


def flat(value):
    """The numbers of a value, as (path, number)"""
    if isinstance(value, str):
        return [((), value)]
    return [((i,) + path, n) for i, part in enumerate(value) for path, n in flat(part)]


def fields(path):
    return "".join(f".c{i}" for i in path)


# ---- The two crates

CRATES = {
    "fp381": dict(
        xi=("1", "1"),
        xi_text="1 + u",
        by_xi="""pub tower-impl-Fp2-by_xi-returns {𝓁} : needs.tower-impl-Fp2-by_xi-returns-goal {𝓁}
tower-impl-Fp2-by_xi-returns known =
    let a0 = known.args.self.c0 in
    let a1 = known.args.self.c1 in
    let r0 : minus P a0 a1 ≡ minus P (times P 1 a0) (times P 1 a1) = ring large (reify var) refl in
    let r1 : plus P a0 a1 ≡ plus P (times P 1 a1) (times P 1 a0) = ring large (reify var) refl in
    (known.sub.ensures.value ∙ r0, known.add.ensures.value ∙ r1)""",
        # how code calls each step
        call={
            "add": "{0}.add({1})", "sub": "{0}.sub({1})", "mul": "{0}.mul({1})", "by_xi": "{0}.by_xi()",
            "square": "{0}.square()", "invert": "{0}.invert()",
            "add6": "{0}.add({1})", "sub6": "{0}.sub({1})", "mul6": "{0}.mul({1})", "by_v6": "{0}.by_v()",
            "mul6_01": "{0}.mul_by_01({1}, {2})", "mul6_1": "{0}.mul_by_1({1})",
        },
        # the name of the step whose result a `let` binds
        step={
            "add": "add", "sub": "sub", "mul": "mul", "by_xi": "by_xi", "square": "square", "invert": "invert",
            "add6": "add", "sub6": "sub", "mul6": "mul", "by_v6": "by_v",
            "mul6_01": "mul_by_01", "mul6_1": "mul_by_1",
        },
    ),
    "fp254": dict(
        xi=("9", "1"),
        xi_text="9 + u",
        by_xi="""pub tower-impl-Base-xi2-returns {𝓁} : needs.tower-impl-Base-xi2-returns-goal {𝓁}
tower-impl-Base-xi2-returns known =
    let a0 = known.args.a.c0 in
    let a1 = known.args.a.c1 in
    let k0 : known.sub.result
        ≡ minus P (plus P (plus P (plus P (plus P a0 a0) (plus P a0 a0)) (plus P (plus P a0 a0) (plus P a0 a0))) a0) a1 =
      grind_qf only (known.sub.ensures.value, known.add2-two.ensures.value, known.add2-four.ensures.value, known.add2-eight.ensures.value,
        known.add2-nine.ensures.value) in
    let r0 : minus P (plus P (plus P (plus P (plus P a0 a0) (plus P a0 a0)) (plus P (plus P a0 a0) (plus P a0 a0))) a0) a1
        ≡ minus P (times P 9 a0) (times P 1 a1) = ring large (reify var) refl in
    let k1 : known.add.result
        ≡ plus P a0 (plus P (plus P (plus P (plus P a1 a1) (plus P a1 a1)) (plus P (plus P a1 a1) (plus P a1 a1))) a1) =
      grind_qf only (known.add.ensures.value, known.add2-two.ensures.value, known.add2-four.ensures.value, known.add2-eight.ensures.value,
        known.add2-nine.ensures.value) in
    let r1 : plus P a0 (plus P (plus P (plus P (plus P a1 a1) (plus P a1 a1)) (plus P (plus P a1 a1) (plus P a1 a1))) a1)
        ≡ plus P (times P 9 a1) (times P 1 a0) = ring large (reify var) refl in
    (k0 ∙ r0, k1 ∙ r1)""",
        call={
            "add": "self.add2({0}, {1})", "sub": "self.sub2({0}, {1})", "mul": "self.mul2({0}, {1})",
            "square": "self.square2({0})", "invert": "self.invert2({0})",
            "by_xi": "self.xi2({0})", "add6": "self.add6({0}, {1})", "sub6": "self.sub6({0}, {1})",
            "mul6": "self.mul6({0}, {1})", "by_v6": "self.by_v6({0})",
            "mul6_0": "self.mul6_by_0({0}, {1})", "mul6_01": "self.mul6_by_01({0}, {1}, {2})",
        },
        step={
            "add": "add2", "sub": "sub2", "mul": "mul2", "by_xi": "xi2", "square": "square2", "invert": "invert2",
            "add6": "add6", "sub6": "sub6", "mul6": "mul6", "by_v6": "by_v6",
            "mul6_0": "mul6_by_0", "mul6_01": "mul6_by_01",
        },
    ),
}

# ---- The functions, as steps: (name, operation, arguments). An argument is an input of degree 2, a part of an input,
# or an earlier step, and a string is a comment in the code. An input is (letter, kind). `ensures` is the
# specification's side of the clause, where {letter} stands for the input.

FUNCTIONS = [
    dict(
        kind="six",
        name={"fp381": "mul", "fp254": "mul6"},
        doc="By six products, as Karatsuba does",
        inputs=[("a", "six"), ("b", "six")],
        ensures="specs.times6 specs.P specs.XI {a} {b}",
        spec=lambda xi, v: times6(xi, v["a"], v["b"]),
        steps=[
            "v0, v1 and v2 are the products of the parts of the same power",
            ("v0", "mul", "a0", "b0"), ("v1", "mul", "a1", "b1"), ("v2", "mul", "a2", "b2"),
            "c0 = v0 + xi ((a1 + a2) (b1 + b2) - v1 - v2)",
            ("s12", "add", "a1", "a2"), ("t12", "add", "b1", "b2"), ("m12", "mul", "s12", "t12"),
            ("d12", "sub", "m12", "v1"), ("e12", "sub", "d12", "v2"), ("x12", "by_xi", "e12"),
            ("c0", "add", "v0", "x12"),
            "c1 = (a0 + a1) (b0 + b1) - v0 - v1 + xi v2",
            ("s01", "add", "a0", "a1"), ("t01", "add", "b0", "b1"), ("m01", "mul", "s01", "t01"),
            ("d01", "sub", "m01", "v0"), ("e01", "sub", "d01", "v1"), ("x2", "by_xi", "v2"),
            ("c1", "add", "e01", "x2"),
            "c2 = (a0 + a2) (b0 + b2) - v0 - v2 + v1",
            ("s02", "add", "a0", "a2"), ("t02", "add", "b0", "b2"), ("m02", "mul", "s02", "t02"),
            ("d02", "sub", "m02", "v0"), ("e02", "sub", "d02", "v2"), ("c2", "add", "e02", "v1"),
        ],
        out=["c0", "c1", "c2"],
    ),
    dict(
        kind="six",
        crates={"fp254"},
        name={"fp254": "mul6_by_0"},
        doc="Times b0, of degree 2, by three products",
        inputs=[("a", "six"), ("b0", "two")],
        ensures="specs.times6 specs.P specs.XI {a} ({b0}, (0, 0), (0, 0))",
        spec=lambda xi, v: times6(xi, v["a"], (v["b0"], Z, Z)),
        steps=[("c0", "mul", "a0", "b0"), ("c1", "mul", "a1", "b0"), ("c2", "mul", "a2", "b0")],
        out=["c0", "c1", "c2"],
    ),
    dict(
        kind="six",
        name={"fp381": "mul_by_01", "fp254": "mul6_by_01"},
        doc="Times b0 + b1 v, by five products",
        inputs=[("a", "six"), ("b0", "two"), ("b1", "two")],
        ensures="specs.times6 specs.P specs.XI {a} ({b0}, {b1}, (0, 0))",
        spec=lambda xi, v: times6(xi, v["a"], (v["b0"], v["b1"], Z)),
        steps=[
            ("v0", "mul", "a0", "b0"), ("v1", "mul", "a1", "b1"),
            "c0 = v0 + xi ((a1 + a2) b1 - v1)",
            ("s12", "add", "a1", "a2"), ("m12", "mul", "s12", "b1"), ("d12", "sub", "m12", "v1"),
            ("x12", "by_xi", "d12"), ("c0", "add", "v0", "x12"),
            "c1 = (a0 + a1) (b0 + b1) - v0 - v1",
            ("s01", "add", "a0", "a1"), ("t01", "add", "b0", "b1"), ("m01", "mul", "s01", "t01"),
            ("d01", "sub", "m01", "v0"), ("c1", "sub", "d01", "v1"),
            "c2 = (a0 + a2) b0 - v0 + v1",
            ("s02", "add", "a0", "a2"), ("m02", "mul", "s02", "b0"), ("d02", "sub", "m02", "v0"),
            ("c2", "add", "d02", "v1"),
        ],
        out=["c0", "c1", "c2"],
    ),
    dict(
        kind="six",
        crates={"fp381"},
        name={"fp381": "mul_by_1"},
        doc="Times b1 v, by three products",
        inputs=[("a", "six"), ("b1", "two")],
        ensures="specs.times6 specs.P specs.XI {a} ((0, 0), {b1}, (0, 0))",
        spec=lambda xi, v: times6(xi, v["a"], (Z, v["b1"], Z)),
        steps=[
            ("m", "mul", "a2", "b1"), ("c0", "by_xi", "m"), ("c1", "mul", "a0", "b1"), ("c2", "mul", "a1", "b1"),
        ],
        out=["c0", "c1", "c2"],
    ),
    dict(
        kind="twelve",
        name={"fp381": "mul", "fp254": "mul12"},
        doc="By three products of degree 6, as Karatsuba does",
        inputs=[("a", "twelve"), ("b", "twelve")],
        ensures="specs.times12 specs.P specs.XI {a} {b}",
        spec=lambda xi, v: times12(xi, v["a"], v["b"]),
        steps=[
            ("low", "mul6", "a0", "b0"), ("high", "mul6", "a1", "b1"),
            "c0 = low + v high",
            ("shifted", "by_v6", "high"), ("c0", "add6", "low", "shifted"),
            "c1 = (a0 + a1) (b0 + b1) - low - high",
            ("sa", "add6", "a0", "a1"), ("sb", "add6", "b0", "b1"), ("cross", "mul6", "sa", "sb"),
            ("less", "sub6", "cross", "low"), ("c1", "sub6", "less", "high"),
        ],
        out=["c0", "c1"],
    ),
    dict(
        kind="twelve",
        name={"fp381": "square", "fp254": "square12"},
        doc="By two products of degree 6: c0 + c1 w squared is (c0 + c1) (c0 + v c1) - c0 c1 - v c0 c1 + 2 c0 c1 w",
        inputs=[("a", "twelve")],
        ensures="specs.times12 specs.P specs.XI {a} {a}",
        spec=lambda xi, v: times12(xi, v["a"], v["a"]),
        steps=[
            ("both", "mul6", "a0", "a1"), ("shifted", "by_v6", "a1"),
            ("sa", "add6", "a0", "a1"), ("sb", "add6", "a0", "shifted"), ("cross", "mul6", "sa", "sb"),
            ("vboth", "by_v6", "both"), ("less", "sub6", "cross", "both"), ("c0", "sub6", "less", "vboth"),
            ("c1", "add6", "both", "both"),
        ],
        out=["c0", "c1"],
    ),
    dict(
        kind="twelve",
        crates={"fp381"},
        name={"fp381": "mul_by_line"},
        doc="Times the line constant + linear w^2 + height w^3, which is (constant + linear v) + height v w, by\n"
        "    /// thirteen products of degree 2",
        inputs=[("a", "twelve"), ("constant", "two"), ("linear", "two"), ("height", "two")],
        ensures="specs.times12 specs.P specs.XI {a} (({constant}, {linear}, (0, 0)), ((0, 0), {height}, (0, 0)))",
        spec=lambda xi, v: times12(xi, v["a"], ((v["constant"], v["linear"], Z), (Z, v["height"], Z))),
        steps=[
            ("low", "mul6_01", "a0", "constant", "linear"), ("high", "mul6_1", "a1", "height"),
            "c0 = low + v high",
            ("shifted", "by_v6", "high"), ("c0", "add6", "low", "shifted"),
            "c1 = (a0 + a1) (constant + (linear + height) v) - low - high",
            ("sa", "add6", "a0", "a1"), ("sum", "add", "linear", "height"),
            ("cross", "mul6_01", "sa", "constant", "sum"), ("less", "sub6", "cross", "low"),
            ("c1", "sub6", "less", "high"),
        ],
        out=["c0", "c1"],
    ),
    dict(
        kind="twelve",
        crates={"fp254"},
        name={"fp254": "mul12_by_line"},
        doc="Times the line height + linear w + constant w^3, which is height + (linear + constant v) w, by thirteen\n"
        "    /// products of degree 2",
        inputs=[("a", "twelve"), ("constant", "two"), ("linear", "two"), ("height", "two")],
        ensures="specs.times12 specs.P specs.XI {a} (({height}, (0, 0), (0, 0)), ({linear}, {constant}, (0, 0)))",
        spec=lambda xi, v: times12(xi, v["a"], ((v["height"], Z, Z), (v["linear"], v["constant"], Z))),
        steps=[
            ("low", "mul6_0", "a0", "height"), ("high", "mul6_01", "a1", "linear", "constant"),
            "c0 = low + v high",
            ("shifted", "by_v6", "high"), ("c0", "add6", "low", "shifted"),
            "c1 = (a0 + a1) (height + linear + constant v) - low - high",
            ("sa", "add6", "a0", "a1"), ("sum", "add", "height", "linear"),
            ("cross", "mul6_01", "sa", "sum", "constant"), ("less", "sub6", "cross", "low"),
            ("c1", "sub6", "less", "high"),
        ],
        out=["c0", "c1"],
    ),
]

INVERSES = [
    dict(
        kind="six",
        name={"fp381": "invert", "fp254": "invert6"},
        doc="The inverse, by one of degree 2: the adjugate t over the norm a0 t0 + xi (a2 t1 + a1 t2)",
        inputs=[("a", "six")],
        steps=[
            "t0 = a0 a0 - xi a1 a2",
            ("q0", "square", "a0"), ("m12", "mul", "a1", "a2"), ("x12", "by_xi", "m12"), ("t0", "sub", "q0", "x12"),
            "t1 = xi a2 a2 - a0 a1",
            ("q2", "square", "a2"), ("x22", "by_xi", "q2"), ("m01", "mul", "a0", "a1"), ("t1", "sub", "x22", "m01"),
            "t2 = a1 a1 - a0 a2",
            ("q1", "square", "a1"), ("m02", "mul", "a0", "a2"), ("t2", "sub", "q1", "m02"),
            "the norm, a0 t0 + xi (a2 t1 + a1 t2), and its inverse",
            ("n0", "mul", "a0", "t0"), ("n2", "mul", "a2", "t1"), ("n1", "mul", "a1", "t2"),
            ("n21", "add", "n2", "n1"), ("xn", "by_xi", "n21"), ("norm", "add", "n0", "xn"),
            ("scale", "invert", "norm"),
            ("c0", "mul", "t0", "scale"), ("c1", "mul", "t1", "scale"), ("c2", "mul", "t2", "scale"),
        ],
        out=["c0", "c1", "c2"],
    ),
]
for f in INVERSES:
    f["form"] = "inverse"
    f["ensures"] = ("specs.nonzero2 (specs.norm6 specs.P specs.XI {a}) → specs.times6 specs.P specs.XI {a} (specs.six result)"
                    " ≡ ((1, 0), (0, 0), (0, 0))")
    f["spec"] = lambda xi, v: tuple(times2(adjugate6(xi, v["a"])[i], v["scale"]) for i in range(3))
FUNCTIONS += INVERSES


# The inverse of degree 12 goes by whole elements of degree 6, so its proof is the same in both crates but for names.
INVERSE12 = dict(
    fp381=dict(name="invert", owner="Fp12", params="self", args="self", self_call="", mul="mul", by_v="by_v",
               sub="sub", invert="invert", neg="neg"),
    fp254=dict(name="invert12", owner="Base", params="&self, a: Fp12", args="a", self_call="self.", mul="mul6",
               by_v="by_v6", sub="sub6", invert="invert6", neg="neg6"),
)


def inverse12(crate):
    n = INVERSE12[crate]
    if crate == "fp381":
        call = {op: (lambda op: lambda *x: f"{x[0]}.{n[op]}({', '.join(x[1:])})")(op) for op in n}
    else:
        call = {op: (lambda op: lambda *x: f"self.{n[op]}({', '.join(x)})")(op) for op in n}
    code = f"""    /// The inverse, by one of degree 6: (a0 - a1 w) / (a0 a0 - v a1 a1)
    pub fn {n['name']}({n['params']}) -> Fp12
        ensures inverse {{
            specs.nonzero2 (specs.norm6 specs.P specs.XI (specs.norm12 specs.P specs.XI (specs.twelve {n['args']})))
            → specs.times12 specs.P specs.XI (specs.twelve {n['args']}) (specs.twelve result)
              ≡ (((1, 0), (0, 0), (0, 0)), ((0, 0), (0, 0), (0, 0)))
        }}
    {{
        let (a0, a1) = ({n['args']}.c0, {n['args']}.c1);
        // the norm, a0 a0 - v a1 a1, of degree 6, and its inverse
        let q0 = {call['mul']('a0', 'a0')};
        let q1 = {call['mul']('a1', 'a1')};
        let shifted = {call['by_v']('q1')};
        let norm = {call['sub']('q0', 'shifted')};
        let scale = {call['invert']('norm')};
        // (a0 - a1 w) / norm
        let c0 = {call['mul']('a0', 'scale')};
        let m1 = {call['mul']('a1', 'scale')};
        let c1 = {call['neg']('m1')};
        Fp12 {{ c0, c1 }}
    }}"""
    goal = f"tower-impl-{n['owner']}-{n['name']}-returns-clause-inverse"
    proof = f"""pub {goal} {{𝓁}} : needs.{goal}-goal {{𝓁}}
{goal} known nonzero =
    let a = twelve known.args.{n['args']} in
    let norm-is : six known.{n['sub']}-norm.result ≡ norm12 P XI a =
      known.{n['sub']}-norm.ensures.value
      ∙ ap₂ (minus6 P) known.{n['mul']}-q0.ensures.value
          (known.{n['by_v']}-shifted.ensures.value ∙ ap (by-v P XI) known.{n['mul']}-q1.ensures.value) in
    let have : nonzero2 (norm6 P XI (six known.{n['sub']}-norm.result)) =
      subst (λ x. nonzero2 (norm6 P XI x)) (sym norm-is) nonzero in
    let t = six known.{n['invert']}-scale.result in
    let one : times6 P XI (six known.{n['sub']}-norm.result) t ≡ ((1, 0), (0, 0), (0, 0)) =
      known.{n['invert']}-scale.ensures.inverse have in
    let parts : (six known.{n['mul']}-c0.result, six known.{n['neg']}-c1.result)
        ≡ (times6 P XI a.0 t, minus6 P ((0, 0), (0, 0), (0, 0)) (times6 P XI a.1 t)) =
      λ i. (known.{n['mul']}-c0.ensures.value i,
            (known.{n['neg']}-c1.ensures.value ∙ ap (minus6 P ((0, 0), (0, 0), (0, 0))) known.{n['mul']}-m1.ensures.value) i) in
    ap (times12 P XI a) parts ∙ inverse12 P XI a t large
      ∙ ap (λ x. (x, ((0, 0), (0, 0), (0, 0)))) (ap (λ n. times6 P XI n t) (sym norm-is) ∙ one)"""
    return ("twelve", n["name"]), code, proof


# ---- The maps of Frobenius. gamma k is xi^(k (p - 1) / 6), and the code makes it from its numbers. A proof checks
# each by computing it, square by square, as `power2-by` of field does.

PRIMES = dict(
    fp381=0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFAAAB,
    fp254=21888242871839275222246405745257275088696311157297823662689037894645226208583,
)
DIGITS = dict(fp381=6, fp254=4)
WORDS = ["one", "two", "three", "four", "five"]


def power_of(p, a, e):
    result = (1, 0)
    while e:
        if e & 1:
            result = ((result[0] * a[0] - result[1] * a[1]) % p, (result[0] * a[1] + result[1] * a[0]) % p)
        a = ((a[0] * a[0] - a[1] * a[1]) % p, 2 * a[0] * a[1] % p)
        e >>= 1
    return result


def frobenius(crate):
    c = CRATES[crate]
    p = PRIMES[crate]
    xi = tuple(int(x) for x in c["xi"])
    fuel = 64 * DIGITS[crate]
    gammas = {k: power_of(p, xi, k * ((p - 1) // 6)) for k in range(1, 6)}
    digits = lambda n: ", ".join(f"0x{(n >> (64 * i)) & (2**64 - 1):016x}" for i in range(DIGITS[crate]))
    if crate == "fp381":
        head, number, of, owner, step = "pub fn gammas() -> Gammas", "Limbs::new", "Fp::of({})", "Fp12", "of"
    else:
        head, number, of, owner, step = "pub fn gammas(&self) -> Gammas", "U256::new", "self.of({})", "Base", "of"
    lines = ["    /// gamma k for k from 1 to 5, from its numbers", f"    {head}"]
    lines += [f"        ensures {WORDS[k - 1]} {{ specs.two result.g{k} ≡ specs.gamma specs.P specs.XI {k} }}" for k in gammas]
    lines.append("    {")
    for k, g in gammas.items():
        for j in range(2):
            lines.append(f"        let n{k}{j} = {number}({digits(g[j])});")
            lines.append(f"        let e{k}{j} = {of.format(f'n{k}{j}')};")
    lines.append("        Gammas {")
    lines += [f"            g{k}: Fp2 {{ c0: e{k}0, c1: e{k}1 }}," for k in gammas]
    lines += ["        }", "    }"]
    code = "\n".join(lines)
    proofs = []
    for k, g in gammas.items():
        word = WORDS[k - 1]
        proofs.append(f"""computed-{k} : power2-by {fuel} P XI ({k} * ((P - 1) / 6)) (1, 0) ≡ ({g[0]}, {g[1]})
unfolding power2-by minus plus times
computed-{k} = refl

gamma-{k} : gamma P XI {k} ≡ ({g[0]}, {g[1]})
gamma-{k} = power2-fast {fuel} P XI ({k} * ((P - 1) / 6)) large (omega only) ∙ computed-{k}""")
        goal = f"tower-impl-{owner}-gammas-returns-clause-{word}"
        numbers = [f"    let c{j} : known.{step}-e{k}{j}.result ≡ {g[j]} =\n"
                   f"      known.{step}-e{k}{j}.ensures.value ∙ ap (λ n. n % P) known.new-n{k}{j}.ensures.value in"
                   for j in range(2)]
        proofs.append("\n".join([f"pub {goal} {{𝓁}} : needs.{goal}-goal {{𝓁}}", f"{goal} known ="] + numbers
                                + [f"    (λ i. (c0 i, c1 i)) ∙ sym gamma-{k}"]))

    # the map: the coefficient of w^k, which is part i and place j for k = 2 j + i, conjugated and times gamma k
    if crate == "fp381":
        name, params, arg, conj, mul = "frobenius", "self", "self", "{}.conjugate()", "{}.mul({})"
        gam, steps = "Fp12::gammas()", dict(conj="conjugate", mul="mul")
    else:
        name, params, arg, conj, mul = "frobenius12", "&self, a: Fp12", "a", "self.conjugate2({})", "self.mul2({}, {})"
        gam, steps = "self.gammas()", dict(conj="conjugate2", mul="mul2")
    lines = ["    /// The power p: the coefficient of w^k conjugated, times gamma k", f"    pub fn {name}({params}) -> Fp12",
             f"        ensures {{ specs.twelve result ≡ specs.frobenius12 specs.P specs.XI (specs.twelve {arg}) }}", "    {",
             f"        let g = {gam};", f"        let (a0, a1) = ({arg}.c0, {arg}.c1);"]
    paths = {}
    proof = []
    for i in range(2):
        for j in range(3):
            k = 2 * j + i
            part = f"known.args.{arg}.c{i}.c{j}"
            if k == 0:
                lines.append(f"        let c00 = {conj.format('a0.c0')};")
                proof.append(f"    let p00 : two known.{steps['conj']}-c00.result ≡ conj2 P (two {part}) =\n"
                             f"      λ i. (known.{steps['conj']}-c00.ensures.value.0 i, known.{steps['conj']}-c00.ensures.value.1 i) in")
                continue
            lines.append(f"        let x{i}{j} = {conj.format(f'a{i}.c{j}')};")
            lines.append(f"        let c{i}{j} = {mul.format(f'x{i}{j}', f'g.g{k}')};")
            x, m = f"known.{steps['conj']}-x{i}{j}", f"known.{steps['mul']}-c{i}{j}"
            proof.append(f"    let x{i}{j} : two {x}.result ≡ conj2 P (two {part}) =\n"
                         f"      λ i. ({x}.ensures.value.0 i, {x}.ensures.value.1 i) in")
            proof.append(f"    let m{i}{j} : two {m}.result ≡ times2 P (two {x}.result) (two known.gammas-g.result.g{k}) =\n"
                         f"      λ i. ({m}.ensures.real i, {m}.ensures.imaginary i) in")
            proof.append(f"    let p{i}{j} = m{i}{j} ∙ ap₂ (times2 P) x{i}{j} known.gammas-g.ensures.{WORDS[k - 1]} in")
    lines.append("        Fp12 { c0: Fp6 { c0: c00, c1: c01, c2: c02 }, c1: Fp6 { c0: c10, c1: c11, c2: c12 } }")
    lines.append("    }")
    goal = f"tower-impl-{owner}-{name}-returns"
    proofs.append("\n".join([f"pub {goal} {{𝓁}} : needs.{goal}-goal {{𝓁}}", f"{goal} known ="] + proof
                            + ["    λ i. ((p00 i, p01 i, p02 i), (p10 i, p11 i, p12 i))"]))
    return [(("twelve", "gammas"), code), (("twelve", name), "\n".join(lines))], proofs


# ---- The identities that the inverses use, for any p and xi, written out for `ring`


def generic(text):
    for op in ("plus", "minus", "times"):
        text = text.replace(f"({op} P ", f"({op} p ")
    return text


def identity(name, statement, inputs, lhs, rhs):
    """A lemma whose parts are proved by `ring`. inputs: (name in the statement, its kind, a letter for its numbers)"""
    lines = [statement, f"{name} p {' '.join(i[0] for i in inputs)} large ="]
    for variable, kind, letter in inputs:
        for path, _ in flat(blank(kind)):
            lines.append(f"    let {letter}{''.join(map(str, path))} = {variable}{''.join(f'.{i}' for i in path)} in")
    paths = []
    for (path, left), (_, right) in zip(flat(lhs), flat(rhs)):
        label = "".join(map(str, path))
        if right == "0":
            lines.append(f"    let r{label} : {generic(left)} ≡ times p 0 0 = ring large (reify var) refl in")
            paths.append(f"(r{label} ∙ nought p)")
        else:
            lines.append(f"    let r{label} : {generic(left)} ≡ {generic(right)} = ring large (reify var) refl in")
            paths.append(f"r{label}")
    it = iter(paths)

    def tree(shape):
        return f"{next(it)} i" if isinstance(shape, str) else "(" + ", ".join(tree(part) for part in shape) + ")"

    lines.append(f"    λ i. {tree(lhs)}")
    return "\n".join(lines)


def write_identities():
    xi = ("x0", "x1")
    names = lambda letter, kind: fill(kind, [f"{letter}{''.join(map(str, path))}" for path, _ in flat(blank(kind))])
    zero6 = (Z, Z, Z)
    a, s = names("a", "six"), names("s", "two")
    adjugate = adjugate6(xi, a)
    six = identity(
        "inverse6",
        "pub inverse6 : (p : ℕ) (xi : Two) (a : Six) (s : Two) → 1 < p\n"
        "    → times6 p xi a (times2 p (adjugate6 p xi a).0 s, times2 p (adjugate6 p xi a).1 s, times2 p (adjugate6 p xi a).2 s)\n"
        "      ≡ (times2 p (norm6 p xi a) s, (0, 0), (0, 0))",
        [("xi", "two", "x"), ("a", "six", "a"), ("s", "two", "s")],
        times6(xi, a, tuple(times2(adjugate[i], s) for i in range(3))),
        (times2(norm6(xi, a), s), Z, Z))
    b, t = names("a", "twelve"), names("t", "six")
    twelve = identity(
        "inverse12",
        "pub inverse12 : (p : ℕ) (xi : Two) (a : Twelve) (t : Six) → 1 < p\n"
        "    → times12 p xi a (times6 p xi a.0 t, minus6 p ((0, 0), (0, 0), (0, 0)) (times6 p xi a.1 t))\n"
        "      ≡ (times6 p xi (norm12 p xi a) t, ((0, 0), (0, 0), (0, 0)))",
        [("xi", "two", "x"), ("a", "twelve", "a"), ("t", "six", "t")],
        times12(xi, b, (times6(xi, b[0], t), minus6(zero6, times6(xi, b[1], t)))),
        (times6(xi, norm12(xi, b), t), zero6))
    with open(os.path.join("field", "specs", "Lemmas", "Inverses.antt"), "w") as out:
        out.write(IDENTITIES_HEAD + six + "\n\n" + twelve + "\n")


IDENTITIES_HEAD = """-- What the inverses of degree 6 and 12 need: an element times its adjugate, or its conjugate, is its norm. For any p
-- and xi, and so for both pairing primes. tools/tower.py writes this file, with each number written out for `ring`.

from Prim.Native.Nat use ℕ, ◌<◌
from Rattle.field.specs use adjugate6, minus, minus6, norm6, norm12, plus, times, times2, times6, times12, Six, Twelve, Two
from Rattle.field.specs.Lemmas.Ring use ring, var
from native.Nat use zero-mod
from std.Path use refl, ◌∙◌, ◌≡◌

nought : (p : ℕ) → times p 0 0 ≡ 0
unfolding times
nought p = zero-mod p

"""


def term(value):
    """A value as a term of AnTT"""
    return value if isinstance(value, str) else "(" + ", ".join(term(part) for part in value) + ")"


def blank(kind):
    """A value of a kind, with x for each number"""
    if kind == "two":
        return ("x", "x")
    if kind == "six":
        return tuple(blank("two") for _ in range(3))
    return tuple(blank("six") for _ in range(2))


def fill(kind, numbers):
    it = iter(numbers)

    def go(shape):
        return next(it) if isinstance(shape, str) else tuple(go(part) for part in shape)

    return go(blank(kind))


def write_function(crate, f):
    c = CRATES[crate]
    xi = c["xi"]
    kind = f["kind"]
    inner = "two" if kind == "six" else "six"
    own = "Fp6" if kind == "six" else "Fp12"
    arity = 3 if kind == "six" else 2
    name = f["name"][crate]
    # The name of each input in code
    args = {}
    for i, (letter, k) in enumerate(f["inputs"]):
        if k == "two":
            args[letter] = letter
        elif crate == "fp381":
            args[letter] = "self" if i == 0 else "other"
        else:
            args[letter] = letter

    # ---- code
    if crate == "fp381":
        params = "self" + "".join(
            f", {args[letter]}: {'Fp2' if k == 'two' else own}" for letter, k in f["inputs"][1:])
    else:
        params = "&self" + "".join(f", {args[letter]}: {'Fp2' if k == 'two' else own}" for letter, k in f["inputs"])
    ensures = f["ensures"].format(**{letter: f"(specs.{k} {args[letter]})" for letter, k in f["inputs"]})
    lines = [f"    /// {f['doc']}", f"    pub fn {name}({params}) -> {own}"]
    if f.get("form") == "inverse":
        given, then = ensures.split(" → ")
        lines += ["        ensures inverse {", f"            {given}", f"            → {then}", "        }"]
    else:
        lines.append(f"        ensures {{ specs.{kind} result ≡ {ensures} }}")
    lines.append("    {")
    for letter, k in f["inputs"]:
        if k == kind:
            names = ", ".join(f"{letter}{i}" for i in range(arity))
            parts = ", ".join(f"{args[letter]}.c{i}" for i in range(arity))
            lines.append(f"        let ({names}) = ({parts});")
    for step in f["steps"]:
        if isinstance(step, str):
            lines.append(f"        // {step}")
            continue
        target, op, *operands = step
        lines.append(f"        let {target} = {c['call'][op].format(*operands)};")
    lines.append(f"        {own} {{ {', '.join(f['out'])} }}")
    lines.append("    }")
    code = "\n".join(lines)

    # ---- proof
    # Each value: kind, its numbers as atoms (what code holds), as short names or expansions, and the facts it needs.
    values = {}
    shorts = []
    whole = {}

    def enter(label, kind_of, atoms, short):
        for atom, name_of in zip(atoms, short):
            shorts.append(f"    let {name_of} = {atom} in")
        values[label] = dict(kind=kind_of, atoms=fill(kind_of, atoms), expansion=fill(kind_of, short), facts=[])

    for letter, k in f["inputs"]:
        if k == "two":
            enter(letter, "two", [f"known.args.{letter}.c{j}" for j in range(2)], [f"{letter}{j}" for j in range(2)])
            whole[letter] = values[letter]["expansion"]
        else:
            for i in range(arity):
                paths = [path for path, _ in flat(blank(inner))]
                enter(f"{letter}{i}", inner, [f"known.args.{args[letter]}.c{i}{fields(path)}" for path in paths],
                      [f"{letter}{i}{''.join(map(str, path))}" for path in paths])
            whole[letter] = tuple(values[f"{letter}{i}"]["expansion"] for i in range(arity))
    names_of = [line.split()[1] for line in shorts]
    assert len(names_of) == len(set(names_of)), names_of
    lets = []
    for step in [x for x in f["steps"] if not isinstance(x, str)]:
        target, op, *operands = step
        o = OPS[op]
        ident = f"{c['step'][op]}-{target}"
        if o.get("opaque"):
            enter(target, "two", [f"known.{ident}.result.c{j}" for j in range(2)], [f"{target}{j}" for j in range(2)])
            whole[target] = values[target]["expansion"]
            continue
        ins = [values[x] for x in operands]
        atoms = fill(o["kind"], [f"known.{ident}.result{fields(path)}" for path, _ in flat(blank(o["kind"]))])
        expansion = o["sem"](xi, *[v["expansion"] for v in ins])
        facts = []
        if o["kind"] == "two":
            facts = [f"known.{ident}.ensures.{fact}" for fact in o["facts"]]
        else:
            # A clause on tuples gives each of its numbers by a projection.
            one_level = o["sem"](xi, *[v["atoms"] for v in ins])
            for (path, atom), (_, rhs) in zip(flat(atoms), flat(one_level)):
                label = f"f-{target}-{''.join(map(str, path))}"
                projection = "λ t. t" + "".join(f".{i}" for i in path)
                lets.append(f"    let {label} : {atom} ≡ {rhs} = ap ({projection}) known.{ident}.ensures.value in")
                facts.append(label)
        needed = [x for v in ins for x in v["facts"]]
        values[target] = dict(kind=o["kind"], atoms=atoms, expansion=expansion, facts=list(dict.fromkeys(needed + facts)))

    spec = f["spec"](xi, whole)
    result = tuple(values[x]["atoms"] for x in f["out"])
    expansions = tuple(values[x]["expansion"] for x in f["out"])
    steps = []
    paths = []
    for (path, atom), (_, expanded), (_, wanted) in zip(flat(result), flat(expansions), flat(spec)):
        label = "".join(map(str, path))
        used = values[f["out"][path[0]]]["facts"]
        if atom.startswith("known.args"):
            steps.append(f"    let k{label} : {atom} ≡ {expanded} = refl in")
        else:
            steps.append(f"    let k{label} : {atom} ≡ {expanded} =\n      grind_qf only ({', '.join(used)}) in")
        if expanded == wanted:
            paths.append(f"k{label}")
        else:
            steps.append(f"    let r{label} : {expanded} ≡ {wanted} = ring large (reify var) refl in")
            paths.append(f"(k{label} ∙ r{label})")

    def tree(shape, it):
        if isinstance(shape, str):
            return f"{next(it)} i"
        return "(" + ", ".join(tree(part, it) for part in shape) + ")"

    owner = "Base" if crate == "fp254" else own
    if f.get("form") == "inverse":
        return code, inverse_proof(crate, f, owner, name, values, whole, shorts, lets, steps, paths)
    goal = f"tower-impl-{owner}-{name}-returns"
    proof = [f"pub {goal} {{𝓁}} : needs.{goal}-goal {{𝓁}}", f"{goal} known ="]
    proof += shorts + lets + steps
    proof.append(f"    λ i. {tree(blank(kind), iter(paths))}")
    return code, "\n".join(proof)


def inverse_proof(crate, f, owner, name, values, whole, shorts, lets, steps, paths):
    """The product of the argument and the result is one: the parts of the result are the adjugate times the inverse of
    the norm, and `inverse6` of field multiplies that out."""
    c = CRATES[crate]
    xi = c["xi"]
    a = term(whole["a"])
    scale = term(whole["scale"])
    norm = values["norm"]
    numbers = [atom for _, atom in flat(norm["atoms"])]
    for j, ((_, atom), (_, expanded), (_, wanted)) in enumerate(
            zip(flat(norm["atoms"]), flat(norm["expansion"]), flat(norm6(xi, whole["a"])))):
        steps.append(f"    let kn{j} : {atom} ≡ {expanded} =\n      grind_qf only ({', '.join(norm['facts'])}) in")
        if expanded == wanted:
            steps.append(f"    let pn{j} = kn{j} in")
        else:
            steps.append(f"    let rn{j} : {expanded} ≡ {wanted} = ring large (reify var) refl in")
            steps.append(f"    let pn{j} = kn{j} ∙ rn{j} in")
    inverse = f"known.{c['step']['invert']}-scale.ensures.inverse"
    result = term(tuple(values[x]["atoms"] for x in f["out"]))
    adjugate = ", ".join(f"times2 P (adjugate6 P XI {a}).{i} {scale}" for i in range(3))
    parts = iter(paths)
    tree = "(" + ", ".join(f"({next(parts)} i, {next(parts)} i)" for _ in range(3)) + ")"
    goal = f"tower-impl-{owner}-{name}-returns-clause-inverse"
    return "\n".join(
        [f"pub {goal} {{𝓁}} : needs.{goal}-goal {{𝓁}}", f"{goal} known nonzero ="] + shorts + lets + steps + [
            f"    let norm-is : ({numbers[0]}, {numbers[1]}) ≡ norm6 P XI {a} = λ i. (pn0 i, pn1 i) in",
            f"    let have : nonzero2 ({numbers[0]}, {numbers[1]}) = subst nonzero2 (sym norm-is) nonzero in",
            f"    let fact = {inverse} have in",
            f"    let units : times2 P ({numbers[0]}, {numbers[1]}) {scale} ≡ (1, 0) = λ i. (fact.0 i, fact.1 i) in",
            f"    let one : times2 P (norm6 P XI {a}) {scale} ≡ (1, 0) =",
            f"      ap (λ n. times2 P n {scale}) (sym norm-is) ∙ units in",
            f"    let parts : {result} ≡ ({adjugate}) = λ i. {tree} in",
            f"    ap (λ r. times6 P XI {a} r) parts ∙ inverse6 P XI {a} {scale} large ∙ ap (λ x. (x, (0, 0), (0, 0))) one",
        ])


def main():
    write_identities()
    for crate in CRATES:
        codes = {}
        proofs = [CRATES[crate]["by_xi"]]
        for f in [f for f in FUNCTIONS if crate in f.get("crates", CRATES)]:
            code, proof = write_function(crate, f)
            codes[(f["kind"], f["name"][crate])] = code
            proofs.append(proof)
        key, code, proof = inverse12(crate)
        codes[key] = code
        proofs.append(proof)
        made, more = frobenius(crate)
        codes.update(made)
        proofs += more
        head = PROOF_HEAD.format(crate=crate)
        with open(os.path.join(crate, "proofs", "Tower.antt"), "w") as out:
            out.write(head + "\n\n".join(proofs) + "\n")
        source = os.path.join(crate, "src", "tower.rt")
        text = open(source).read()
        for (kind, name), code in codes.items():
            begin = f"    // tools/tower.py writes {name} of {'Fp6' if kind == 'six' else 'Fp12'} from here\n"
            end = f"    // to here\n"
            start = text.index(begin) + len(begin)
            stop = text.index(end, start)
            text = text[:start] + code + "\n" + text[stop:]
        with open(source, "w") as out:
            out.write(text)


PROOF_HEAD = """-- Products, inverses and maps of Frobenius in the extensions of degree 6 and 12. tools/tower.py writes this file, and
-- the bodies in src/tower.rt.
--
-- Each number of a result is written out in the numbers of the arguments, by the contracts of the steps, and `ring`
-- then compares the normal forms of that and of the specification.
from RattleGenerated.Prelude use ThisTarget
mod Tower ⦃this_target : ThisTarget⦄ where

from Prim.Native.Nat use ℕ, ◌%◌, ◌*◌, ◌-◌, ◌/◌, ◌<◌
use Rattle.{crate}.crate.needs as needs
from Rattle.field.specs use
    adjugate6, by-v, conj2, gamma, minus, minus6, nonzero2, norm6, norm12, plus, times, times2, times6, times12
from Rattle.field.specs.Lemmas.Inverses use inverse6, inverse12
from Rattle.field.specs.Lemmas.Powers use power2-by, power2-fast
from Rattle.field.specs.Lemmas.Ring use ring, var
from Rattle.{crate}.specs use P, XI, six, twelve, two
from std.Path use ap, ap₂, refl, subst, sym, ◌∙◌, ◌≡◌

large : 1 < P
large = omega

"""

if __name__ == "__main__":
    main()
