#!/usr/bin/env python3
"""Writes the products of the extensions of degree 6 and 12, and their proofs, in fp381 and fp254.

    python3 tools/tower.py        # from the repository's root

Each function is a list of steps. From one list, this writes the code in `src/tower.rt` and the proof in
`proofs/Tower.antt`. A proof writes each part of the result out in the numbers of the arguments, by the contracts of
the steps (`grind_qf`), and then compares the normal forms of that and of the specification (`ring`).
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


# ---- What each step does to the parts of its arguments, and the facts that it gives

Z = ("0", "0")

# kind: the type of the result. sem: what it does to its arguments' numbers. facts: its clauses, if it is of degree 2.
OPS = {
    "add": dict(kind="two", sem=lambda xi, x, y: plus2(x, y), facts=["value"]),
    "sub": dict(kind="two", sem=lambda xi, x, y: minus2(x, y), facts=["value"]),
    "mul": dict(kind="two", sem=lambda xi, x, y: times2(x, y), facts=["real", "imaginary"]),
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
            "add6": "{0}.add({1})", "sub6": "{0}.sub({1})", "mul6": "{0}.mul({1})", "by_v6": "{0}.by_v()",
            "mul6_01": "{0}.mul_by_01({1}, {2})", "mul6_1": "{0}.mul_by_1({1})",
        },
        # the name of the step whose result a `let` binds
        step={
            "add": "add", "sub": "sub", "mul": "mul", "by_xi": "by_xi",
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
            "by_xi": "self.xi2({0})", "add6": "self.add6({0}, {1})", "sub6": "self.sub6({0}, {1})",
            "mul6": "self.mul6({0}, {1})", "by_v6": "self.by_v6({0})",
            "mul6_0": "self.mul6_by_0({0}, {1})", "mul6_01": "self.mul6_by_01({0}, {1}, {2})",
        },
        step={
            "add": "add2", "sub": "sub2", "mul": "mul2", "by_xi": "xi2",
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
    goal = f"tower-impl-{owner}-{name}-returns"
    proof = [f"pub {goal} {{𝓁}} : needs.{goal}-goal {{𝓁}}", f"{goal} known ="]
    proof += shorts + lets + steps
    proof.append(f"    λ i. {tree(blank(kind), iter(paths))}")
    return code, "\n".join(proof)


def main():
    for crate in CRATES:
        codes = {}
        proofs = [CRATES[crate]["by_xi"]]
        for f in [f for f in FUNCTIONS if crate in f.get("crates", CRATES)]:
            code, proof = write_function(crate, f)
            codes[(f["kind"], f["name"][crate])] = code
            proofs.append(proof)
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


PROOF_HEAD = """-- Products in the extensions of degree 6 and 12. tools/tower.py writes this file, and the bodies in src/tower.rt.
--
-- Each number of a result is written out in the numbers of the arguments, by the contracts of the steps, and `ring`
-- then compares the normal forms of that and of the specification.
from RattleGenerated.Prelude use ThisTarget
mod Tower ⦃this_target : ThisTarget⦄ where

from Prim.Native.Nat use ℕ, ◌<◌
use Rattle.{crate}.crate.needs as needs
from Rattle.field.specs use minus, plus, times
from Rattle.field.specs.Lemmas.Ring use ring, var
from Rattle.{crate}.specs use P
from std.Path use ap, refl, ◌∙◌, ◌≡◌

large : 1 < P
large = omega

"""

if __name__ == "__main__":
    main()
