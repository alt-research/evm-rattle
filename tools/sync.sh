#!/bin/sh
# Copy this checkout to a Linux machine that has Rattle beside it: tools/sync.sh HOST
set -eu
cd "$(dirname "$0")/.."
exec rsync -az --delete --exclude .git --exclude '/bazel-*' --exclude MODULE.bazel.lock --exclude user.bazelrc \
    --exclude /vectors --exclude target ./ "${1:?usage: tools/sync.sh HOST}":evm-rattle/
