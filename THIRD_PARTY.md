# Third-party sources

The code and documents here are under the GNU General Public License, version 3 (see
[LICENSE](LICENSE)). No file is a copy of someone else's. This is what they follow:

| Files | Follow | Licence |
|---|---|---|
| `*/specs`, and the rules in `world` and `evm` | [ethereum/execution-specs](https://github.com/ethereum/execution-specs), fork `osaka` | CC0 1.0 |
| The same | [Ethereum Improvement Proposals](https://github.com/ethereum/EIPs) | CC0 1.0 |
| `keccak` | NIST, [FIPS 202](https://csrc.nist.gov/pubs/fips/202/final), with Keccak's own padding | public domain |
| `word/src/division.rt` | Niels Möller and Torbjörn Granlund, *Improved division by invariant integers* | a published algorithm |

`tests/frames/make.py` runs execution-specs, which you fetch yourself. Building needs
[Rattle](https://github.com/anthropics/rattle), which is not part of this repository and has
its own licence.

Logos and names in the badges belong to their owners.
