#!/bin/sh
# Says whether the Rattle beside this checkout is the one that the proofs were made with: tools/check_rattle.sh
#
# Bazel finds Rattle by its path and doesn't look at its commit. This compares the commit with the one that SOUNDNESS.md
# names, and looks for changed files. It can't say what `rattle/build/rattle` was made from, which is an executable that
# you have made yourself. So it only shows its hash, to compare with that of another machine.
set -eu
cd "$(dirname "$0")/.."
rattle=${1:-../rattle}
wanted=$(sed -n "s/^We prove with Rattle's commit \`\([0-9a-f]*\)\` only\.$/\1/p" SOUNDNESS.md)
[ -n "$wanted" ] || { echo "SOUNDNESS.md names no commit of Rattle" >&2; exit 1; }
found=$(git -C "$rattle" rev-parse HEAD)
case $found in
    "$wanted"*) ;;
    *) echo "$rattle is at $found, and the proofs were made with $wanted" >&2; exit 1 ;;
esac
# New files count too, since Bazel would take them.
changed=$(git -C "$rattle" status --porcelain)
[ -z "$changed" ] || { printf '%s\n' "$rattle has changes:" "$changed" >&2; exit 1; }
wanted=$(cat .bazelversion)
found=$(bazel --version | sed 's/^bazel //')
[ "$found" = "$wanted" ] || { echo "this is Bazel $found, and not $wanted" >&2; exit 1; }
echo "Rattle and Bazel are the right ones. The compiler's SHA-256 is"
sha256sum "$rattle/rattle/build/rattle"
