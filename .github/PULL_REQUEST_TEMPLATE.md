## What and why



## What was run

There is no CI, so please say what you ran and what it printed.

- [ ] `bazel build //...` (x86-64 Linux), exit status 0, or: not run
- [ ] `tests/frames` with a new seed: `... 0 of them differ from the specification`
- [ ] `tests/official`, and its random blocks with a new seed: `0 failed`
- [ ] A test covers the change, and fails without it

## If it changes a specification

- [ ] A comment names the function in execution-specs, and the EIP
- [ ] The random contracts reach the changed part

## If it changes a proof

- [ ] No contract became weaker, and there is no new `proved = False`, `unproved` or axiom
- [ ] Breaking the code on purpose makes the proof fail

## If it follows code from elsewhere

- [ ] `THIRD_PARTY.md` names the source and its licence
