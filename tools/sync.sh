#!/bin/sh
# Copy this checkout to a Linux machine that has Rattle beside it: tools/sync.sh HOST
#
# The folder evm-rattle in your home folder there becomes the same as this one, so this deletes what is only there.
set -eu
cd "$(dirname "$0")/.."
exec rsync -az --delete --exclude .git --exclude '/bazel-*' --exclude user.bazelrc --exclude /vectors --exclude target \
    -- ./ "${1:?usage: tools/sync.sh HOST}":evm-rattle/
