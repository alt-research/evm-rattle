#!/bin/bash
# Fetches the folders of other clients that hold inputs for their tests, some 250 MB, for `make.py`:
#
#     fetch.sh CLIENTS
#
# Each is at the commit named here. Nothing in them is run: no hooks, no links, no submodules.
set -euo pipefail
mkdir -p "$1"
cd "$1"

fetch() {
    local name=$1 repository=$2 commit=$3
    shift 3
    if [ ! -d "$name/.git" ]; then
        git init -q "$name"
        git -C "$name" remote add origin "https://github.com/$repository"
        git -C "$name" config core.hooksPath /dev/null
        git -C "$name" config core.symlinks false
        git -C "$name" config remote.origin.promisor true
        git -C "$name" config remote.origin.partialclonefilter blob:none
    fi
    git -C "$name" sparse-checkout set --no-cone "/LICENSE*" "/COPYING*" "$@"
    git -C "$name" fetch -q --depth 1 --filter=blob:none origin "$commit"
    GIT_LFS_SKIP_SMUDGE=1 git -C "$name" checkout -q --detach "$commit"
    echo "$name: $(git -C "$name" log -1 --format='%H %cs'), $(du -sh --exclude=.git "$name" | cut -f1)"
}

fetch geth ethereum/go-ethereum 3c308e7c515e72f6494fba4326a60fa1e440f7c5 \
    /core/vm/ /core/types/testdata /core/testdata /tests/testdata /cmd/evm/testdata/ /crypto/ /eth/tracers/
fetch erigon erigontech/erigon b728284171700e72378bcc7e70546f1e78052ceb \
    /execution/vm/ /execution/tests/testdata/ /execution/tracing/tracers/internal/tracetest/testdata/
fetch besu besu-eth/besu 7c0b30589ebefb88d68cac2e5cb55a3bb1d20ca4 \
    /evm/src/test/ /ethereum/evmtool/src/test/resources/ /ethereum/core/src/test/resources/org/ \
    /ethereum/referencetests/src/reference-test/resources/regressions/
fetch nethermind NethermindEth/nethermind 5c04054f1b0fe3afd9d3cad230dfcdd7b9527efe \
    /src/Nethermind/Nethermind.Evm.Test/ /src/Nethermind/Ethereum.Blockchain.Block.Test/StorageOnlyAccounts/ \
    "/src/Nethermind/Nethermind.Evm/*yteCode*" "/src/Nethermind/Nethermind.Evm/*ytecode*" \
    /src/Nethermind/Nethermind.Evm/Instruction.cs "/src/Nethermind/Nethermind.Evm/**/Prepare.cs" \
    "/src/Nethermind/Nethermind.Core.Test/Builders/TestItem*"
fetch evmone ipsilon/evmone be2bba83c76e1caabbdbfa239e2c5580e06be60a \
    /test/unittests/ /test/state/ /test/integration/ /test/utils/
fetch revm bluealloy/revm 61eb0f231227db0a89f9cd2cd976cc372b6e94d1 \
    /crates/ee-tests/ /crates/precompile/ /crates/interpreter/ /crates/revm/tests/ /crates/statetest-types/
fetch ethrex lambdaclass/ethrex bf2962772cfb218d11bd0379dc0b3415a99244d0 \
    /test/tests/levm/ /test/tests/blockchain/ /test/difffuzz/ /crates/guest-program-v2/ /crates/vm/levm/ \
    /tooling/ethrex-evm/ /tooling/ef_tests/ /fixtures/genesis/ /fixtures/contracts/
fetch nimbus status-im/nimbus-eth1 f9943b0cad125d7347d048e5d543c167a6fc99ad /tests/ /execution_chain/evm/
fetch ethereumjs ethereumjs/ethereumjs-monorepo 5312629d9ef8903f7d60d68aa62f84c2191156d1 \
    /packages/evm/test/ /packages/vm/test/
fetch pyevm ethereum/py-evm ffce74fa3c5d95682cdd5d84de82c80d60a56172 /tests/core/ /tests/conftest.py
fetch monad category-labs/monad fb6e8355ee1549e4c674af66494e0c45dff54eb9 /test/ /category/vm/
fetch goevmlab holiman/goevmlab 2a17055533214be24d820e069a0c3b1a1a6f146b /evms/testdata/ /testdata/ /examples/ /cmd/
fetch legacytests ethereum/legacytests 1f581b8ccdc4c63acf5f2c5c1b155c690c32a8eb /Constantinople/VMTests/
fetch wycheproof C2SP/wycheproof cb2308fa39a7451e03405ef4796d62dc9924d82d \
    "/testvectors_v1/ecdsa_secp256*" "/testvectors_v1/*bls*"
fetch ckzg ethereum/c-kzg-4844 a751e2d92abcd63b01d1400789789f5ea289a8b0 "/tests/verify_kzg_proof/**"
