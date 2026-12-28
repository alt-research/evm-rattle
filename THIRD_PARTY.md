# Third-party sources

The code and documents here are under the GNU General Public License, version 3 (see
[LICENSE](LICENSE)). Apart from the constants below, no file is a copy of someone else's. This is
what they follow:

| Files | Follow | Licence |
|---|---|---|
| `*/specs`, and the rules in `world` and `evm` | [ethereum/execution-specs](https://github.com/ethereum/execution-specs), forks `osaka` and `amsterdam` | CC0 1.0 |
| The same | [Ethereum Improvement Proposals](https://github.com/ethereum/EIPs) | CC0 1.0 |
| `keccak` | NIST, [FIPS 202](https://csrc.nist.gov/pubs/fips/202/final), with Keccak's own padding | public domain |
| The ways to hash four messages at once in `keccak/src/each.rt`, and to hash the children of a trie's branch together in `trie/src/rows.rt`, as ideas | [ethrex](https://github.com/lambdaclass/ethrex), `crates/common/crypto/keccak/simd_batch.rs` and `crates/common/trie/node.rs` | MIT or Apache-2.0 |
| Compiling contracts to blocks that check gas and stack once, join constants with what takes them and know their jumps, as ideas, in `code/src/plan.rt` and `evm/src/fast.rt` | [ethrex](https://github.com/lambdaclass/ethrex), `crates/vm/levm/src/basic_block.rs` | MIT or Apache-2.0 |
| `sha256` | NIST, [FIPS 180-4](https://csrc.nist.gov/pubs/fips/180-4/upd1/final) | public domain |
| `ripemd160` | Hans Dobbertin, Antoon Bosselaers and Bart Preneel, *RIPEMD-160: A Strengthened Version of RIPEMD* | a published algorithm |
| `blake2` | [RFC 7693](https://www.rfc-editor.org/rfc/rfc7693) | a published algorithm |
| `weierstrass`, `secp256k1`, `fp256k1`, `p256` | Certicom, [SEC 1](https://www.secg.org/sec1-v2.pdf) and [SEC 2](https://www.secg.org/sec2-v2.pdf), version 2.0 | published standards |
| `field` | Peter L. Montgomery, *Modular Multiplication Without Trial Division* | a published algorithm |
| The order of squares and products in `fp256k1/src/powers.rt` | [libsecp256k1](https://github.com/bitcoin-core/secp256k1), `src/field_impl.h` | MIT |
| The steps of the guess in `field/src/guess.rt`, by the method of Bernstein and Yang | [libsecp256k1](https://github.com/bitcoin-core/secp256k1), `src/modinv64_impl.h`, and [ethrex](https://github.com/lambdaclass/ethrex), `crates/common/crypto/safegcd.rs` | MIT, and MIT or Apache-2.0 |
| `rlp` | [Yellow Paper](https://github.com/ethereum/yellowpaper), appendix B, and the package [ethereum-rlp](https://github.com/ethereum/ethereum-rlp) | CC BY-SA 4.0, and CC0 1.0 |
| `trie` | [Yellow Paper](https://github.com/ethereum/yellowpaper), appendix D, and `merkle_patricia_trie.py` of execution-specs. Building the root from all entries at once is as in [eth-rattle](https://github.com/alt-research/eth-rattle) | CC BY-SA 4.0, CC0 1.0, and GPL-3.0 |
| `receipts` | [Yellow Paper](https://github.com/ethereum/yellowpaper), section 4.4.1, and `make_receipt` and `bloom.py` of execution-specs | CC BY-SA 4.0, and CC0 1.0 |
| `headers` | [Yellow Paper](https://github.com/ethereum/yellowpaper), section 4.4.3, and `Header` in `blocks.py` of execution-specs. The fields and their order are also as in [eth-rattle](https://github.com/alt-research/eth-rattle) | CC BY-SA 4.0, CC0 1.0, and GPL-3.0 |
| `state` | [Yellow Paper](https://github.com/ethereum/yellowpaper), section 4.1, and `state_root` and `encode_account` of execution-specs | CC BY-SA 4.0 and CC0 1.0 |
| `whole` | `state_transition` and `execute_block` in `fork.py` of execution-specs, `hash_block_access_list` and the types in `block_access_lists.py`, [EIP-7928](https://eips.ethereum.org/EIPS/eip-7928) and [EIP-7934](https://eips.ethereum.org/EIPS/eip-7934) | CC0 1.0 |
| `requests` | `extract_deposit_data`, `parse_deposit_requests` and `compute_requests_hash` in `requests.py` of execution-specs, `process_general_purpose_requests` in `fork.py`, [EIP-6110](https://eips.ethereum.org/EIPS/eip-6110) and [EIP-7685](https://eips.ethereum.org/EIPS/eip-7685) | CC0 1.0 |
| `bodies` | `Block` and `Withdrawal` in `blocks.py` of execution-specs, the [Yellow Paper](https://github.com/ethereum/yellowpaper), section 4.4, [EIP-2718](https://eips.ethereum.org/EIPS/eip-2718) and [EIP-4895](https://eips.ethereum.org/EIPS/eip-4895). The readers follow the pattern of `signed`, and use its lemmas about lists of items | CC0 1.0 |
| `chain` | `validate_header`, `calculate_base_fee_per_gas`, `check_gas_limit`, `calculate_excess_blob_gas`, `calculate_blob_gas_price` and `taylor_exponential` of execution-specs, and [EIP-1559](https://eips.ethereum.org/EIPS/eip-1559), [EIP-4844](https://eips.ethereum.org/EIPS/eip-4844), [EIP-7918](https://eips.ethereum.org/EIPS/eip-7918) | CC0 1.0 |
| The way that `rlp` and `signed` go through the bytes | [eth-rattle](https://github.com/alt-research/eth-rattle), by the same author | GPL-3.0 |
| `curves`, but for its constants | [eth-rattle](https://github.com/alt-research/eth-rattle), by the same author | GPL-3.0 |
| The constants of hashing to curves, in `curves/src/constants.rs` | [RFC 9380](https://www.rfc-editor.org/rfc/rfc9380), sections 8.8 and E.2 to E.3, read by `tools/gen_curve_constants.py` | The [IETF Trust's terms](https://trustee.ietf.org/license-info/) |
| `[s]G2` in the same file | The [KZG ceremony](https://github.com/ethereum/kzg-ceremony), as in the [consensus specs](https://github.com/ethereum/consensus-specs) | CC0 1.0 |
| `word/src/division.rt` | Niels Möller and Torbjörn Granlund, *Improved division by invariant integers* | a published algorithm |

The `make.py` in `tests/frames`, `tests/asks`, `tests/contracts`, `tests/decoding`, `tests/follows`, `tests/heads`, `tests/parts`, `tests/roots` and `tests/official` run
execution-specs, and the last three read Ethereum's official tests. You fetch both yourself. `tests/clients` reads
tests from the repositories of 15 other projects, each with its own licence. `fetch.sh` there names them and gets
them for you, and none of their files is part of this repository. Building needs
[Rattle](https://github.com/anthropics/rattle), which is not part of this repository and has
its own licence.

Logos and names in the badges belong to their owners.
