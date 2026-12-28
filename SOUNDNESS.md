# What the proofs show

This page says what is proved here, what that rests on, and what it leaves open.
Rattle's own
[threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md)
has the details of the tools.

## What is proved

**Two forks.** Everything below holds for Osaka and for Amsterdam. The numbers that differ are
in `evm/specs/Forks.antt` and `transactions/specs/Prices.antt`, and what else differs says so
where it happens.

**The opcodes.** `evm/specs` has a function for each of the 153 opcodes. It takes a frame
(code, input, stack, memory, gas, program counter) and a world (accounts, storage,
transient storage, warm accounts and slots, logs, refund). It gives the next ones, or
says that the frame stops with an error. For every frame, world and block, the code
gives the same. An opcode that stops with an error has left the world as it was just
before that opcode, except that the world remembers what the opcode looked at.

**The table.** Each byte runs the opcode that `evm/specs/Running.antt` lists for it. A
byte that is no opcode stops the frame.

**Calls and creations.** The six opcodes that call or create start a new frame, and the
one that called waits below it. The specification says which frame starts, with which
code, gas, ether and address, and what the caller gets back: the gas that is left, the
output, and whether it went well. Each frame takes a checkpoint when
it starts. One that fails goes back to the last checkpoint, and one that ends well drops
it. The rules for 1,024 frames, static calls, the code of new contracts and
accounts that delegate to others (EIP-7702) are part of this.

**The loop.** When `run` returns, the message has ended, or a frame on top belongs to a
precompiled contract. And there is a number of steps after which the specification has
come to the same outcome, with the same frames and the same world. `Machine::call` and
`Machine::create` start a message as the specification says.

**Blocks of opcodes.** A contract that runs for long is compiled to blocks of opcodes, and `run` goes
through these where it can. What `run` promises stays the same, so it is proved that this changes nothing
but the time: neither gas, stack, memory nor where a frame stops. `code/specs/Plans.antt` says what the
compiler promises of a block, and `evm/specs/Blocks.antt` what a block does. Both only stand between two
proofs, and no claim here rests on them. How much code is compiled, and when, is nobody's promise.

**Precompiled contracts.** `precompiles/specs` has the price of all 18, and the sizes of
input that they accept. For thirteen of them it also says what they answer, and the code gives
the same for every input and every amount of gas: `ECRECOVER` (SEC 1), SHA-256 (FIPS
180-4), RIPEMD-160, the identity, modular exponentiation (EIP-198, with the prices of
EIP-7883), addition and multiplication on BN254 (EIP-196), sums and sums of products in both
groups of BLS12-381 (EIP-2537), BLAKE2 (RFC 7693, EIP-152) and `P256VERIFY` (EIP-7951). For
the other five, which are pairings and maps to the curve BLS12-381, the proof says only this:
the contract fails, or it leaves the gas that is left after its price.

**Points of curves.** `weierstrass/specs` adds points by the rules of SEC 1. Its `Extension`
has the same rules for coordinates in an extension of degree 2, where a quotient is the
product with the conjugate over the norm. A multiple k P is defined by doubling and adding,
along the binary digits of k. The standard says P + .. + P. Both give the same because the
addition of points is associative. That is well known, and not proved here.
`secp256k1/specs` also leaves out a test of SEC 1 that always passes on this curve, since it
has exactly n points. That count isn't proved here either.

Nobody has compared our specifications of the hashes with the standards line by line yet.
They give the known digests and the same as execution-specs in thousands of cases, and
`proofs/Checks.antt` in both hash crates works out the tables of constants from the rules
behind them.

`keccak256_each` hashes many messages, four at a time in the four parts of a vector. Its
contract says that each digest is the one that `keccak256` in `keccak/specs` gives, so there is
no second specification to trust. `keccak/specs/Lanes.antt` only says how the code goes along.

**Whole messages.** When `precompiles::complete` returns, the specification can go from the
start of the message to the same ending and the same world, in turns of the machine and
answers of precompiled contracts. For the five without a proof, the answer is any that fits
the price.

**Whole transactions.** `transactions/specs` says which transactions are valid in a block,
what they cost before anything runs, what the sender pays at first, which accounts and slots
are warm, which accounts delegate, which message starts, and what happens to the gas that is
left, the refund, the tip and the accounts to delete. When `execute` returns, an invalid
transaction has changed nothing, and a valid one has come to the receipt and the world that the
specification gives. `execute` is told the sender and who signed each authorization, which is
what the next part finds out. `World::next_transaction` forgets what the specification says that
a new transaction forgets.

**Signed transactions.** `rlp/specs` says how RLP writes a string, a number and a list, and
`signed/specs` which bytes a signed transaction of each of the five types has (EIPs 155, 1559,
2718, 2930, 4844 and 7702), what is hashed and signed, and which address that gives. If
`signed::transaction` gives a transaction, then some signed transaction has exactly these bytes,
and says this. And whatever signed transaction has these bytes, the answer is what that one says,
or nothing if its signature is wrong. So there are no two ways to read the same bytes, and
nothing is refused without a reason. `signer` follows `recover_sender` and `recover_authority`,
with the rule of EIP-2 that s is at most half of the curve's order. Nobody calls this for you:
`execute` and `execute_block` take a `Transaction`, wherever it comes from.

**Roots.** `trie/specs` says what the root of a Merkle Patricia trie is, from all of its keys
and values at once, as `patricialize` and `root` do in execution-specs: a leaf for one entry, an
extension where all keys go on alike, and else a branch, with every node of 32 bytes or more
replaced by its hash. `root` and `ordered_root` give exactly that. The second is for a block's
transactions, receipts and withdrawals, whose keys are the encodings of 0, 1, 2 and so on.

`Kept` is a trie that takes changes one at a time, for keys of 64 nibbles, which is what a hash
gives. It keeps how each part stands in the node above it until something in that part changes.
Proved: after `put` it has the entries that `with_entry` says, after `remove` those that `without`
says, each in some order, and `root` gives what the specification says for its entries.

`hashed` puts such a trie under the hashes of its keys, as the state and storage have it. No proof
can rule out that two keys have the same Keccak-256 hash. So `Hashed` remembers which key each hash
belongs to, and refuses a second one. `HasRoot` in `hashed/specs` says what its root is.

**Tries on a disk.** `disk` reads the value of a key from a trie whose nodes stand on a disk, here a
list of bytes. Proved: for all entries whose keys have 64 nibbles and differ, if the root is theirs, then
`find` gives what they have for the key, or it says that the disk is damaged. That holds for any disk,
under one condition, `Unforged` in `disk/specs`: where the disk holds a node with the same hash as one
on the key's way, it is the same node. Nobody knows how to make a second input with the hash of a given
one, but no proof can rule it out. `step` does this for one record at a time and reads nothing itself, so
that a caller can fetch many records at once. It is proved to accept the record of the right node. That
the places in a record lead to the right records is only tested: a wrong place ends in an error, not in a
wrong answer.

`Partial` is a trie of which only a part is loaded. What isn't loaded stands there as its hash and a place
on the disk. Its contracts speak of the entries that it stands for (`Stands`), which it may not have read.
Proved: `get` gives what these entries have for a key, `put` and `remove` change them as `with_entry` and
`without` say, and `root` gives their root. A call that needs a record which isn't loaded says which one
instead, and the trie still stands for the same entries. `fill` takes such a record in, under the same
condition as above. Only tested: that it takes the right record, that each round of records brings a
call further, and that `root` needs one round at most. Taking a key out can leave a branch with a single
child, whose node has to be known for the root. So `root` asks for it, and `remove` doesn't.

What a trie of the state holds for a key is the bytes of an account or of a slot. `read_account` and
`read_slot` in `state` read them back. Proved, as for a header: what they give has exactly these bytes,
whatever account or slot has these bytes is the one that they give, and so they give nothing only where
none has them. An account is read as its nonce, balance, storage root and the hash of its code. Its code
has to be found by that hash, and nothing reads code from a disk yet. `account_fields` in
`state/specs/Lemmas.antt` says that these are the bytes that `world` writes for an account.

Nothing here writes a changed trie or a file yet, and no other crate uses it.

**Receipts.** `receipts/specs` says what the bytes of a receipt are, as `make_receipt` does in
execution-specs: the type in front unless it is 0, then whether the transaction succeeded, the
gas that the block has used up to here, the filter of the logs, and the logs. It also says what
the filter of some logs is, as `logs_bloom` does: three bits of 2048 for each address and each
topic, taken from its Keccak-256 hash. `receipt` and `bloom` give exactly that. No proof joins
them to a block: `tests/official` builds the receipts of each block from what `execute_block`
returns, and compares their root and the filter of all logs with the block's header.

**Headers.** `headers/specs` says which bytes a header has, as `rlp.encode` gives them for a
`Header` of execution-specs, and that its hash is the Keccak-256 hash of these bytes. A header of
Amsterdam has two fields more than one of Osaka. `encode` and `hash` give exactly that. For
`decode`, the same three things are proved as for a signed transaction: what it gives is a header
with exactly these bytes, whatever header has these bytes is the one that it gives, and so it
gives nothing only where no header has these bytes.

**The parts of a block.** `bodies/specs` says which bytes a block has, as `rlp.encode` gives them
for a `Block` of execution-specs: a list of the header, the transactions, the ommers, of which
there are none since the Merge, and the withdrawals. For `decode`, the same three things are
proved as for a header: what it gives is a block with exactly these bytes, whatever block has
these bytes is the one that it gives, and so it gives nothing only where no block has them. It
doesn't look into the header or into a legacy transaction, whose bytes it hands on: `headers`
and `signed` read those. `sent` and `withdrawal_bytes` give the bytes of a transaction and of a
withdrawal as the tries of a block hold them.

**What a block asks of the beacon chain.** `requests/specs` says which logs are deposits, as
`parse_deposit_requests` and `extract_deposit_data` of execution-specs do: a log of the deposit
contract whose first topic is the deposit's event, with 576 bytes that name five fields where
they must be and as long as they must be. `deposits` gives the deposits of a block's logs, and
nothing where such a log has another shape, which makes the block invalid. `requests_hash` gives
the hash that a header names, as `compute_requests_hash` does for the requests that
`process_general_purpose_requests` puts together: the deposits are kind 0, what the protocol's
contracts answer are the kinds from 1 on, and a kind without requests isn't hashed. That
`sha256` is SHA-256 is proved in its own crate.

**A whole block.** `whole::apply` takes a block's bytes and does what `state_transition` of
execution-specs does: it refuses more than 8,388,608 bytes, reads the block with `bodies` and
`headers`, checks the header against the one before with `chain`, reads each transaction with
`signed`, runs the block with `execute_block`, and compares the gas used, the blob gas used, the
roots of the transactions, the receipts, the withdrawals and the state, the filter of the logs,
the hash of the requests and, in Amsterdam, the hash of the access list with the header. Each
of these parts has its own proof, as said above, and `whole/specs` puts them together:
`Accepted rules parent hashes bytes before header after` says that these bytes are a valid
block with this header after the block with the header `parent`, and that it takes the world
`before` to the world `after`. It is proved that whenever `apply` gives a header, `Accepted`
holds of it and of the worlds before and after. The bytes of the access list are proved to be
what `whole/specs` says, too.

`apply` finds on up to 16 threads who signed the transactions, where each transaction is on its own.
`state_root_by` makes the entries of the state's trie in the same way, where each account's storage
has a root of its own, but `apply` needs that only if two keys have the same hash. What is proved
doesn't change. Each list is halved and the halves are worked on apart, and it is proved that what they
give, put together in order, is what one thread gives of the whole list. Rattle's own contract
for running two closures at once is what that rests on. The block itself runs on one thread, and
so does the trie over all accounts.

Once the block has run, one thread finds the root of the state while another compares everything
else with the header. `RestMatches` in `whole/specs` says what everything else is, and it is
proved that the two together are what `Matches` asks. A block with fewer than 8 transactions
stays on one thread.

`apply_ahead` has the same contract as `apply`, and gets the help of a `Crew`: threads that stay
alive from block to block and sleep in between. First they find who signed the transactions. What
one of them leaves (`Opened` in `whole`) is a transaction's bytes and what those open to, with the
proof that this is right. The block's own thread takes it only if the bytes are those that it has
itself, and otherwise opens them again. Nothing is proved of who does what in which order, and nothing
rests on it.

They also run the block's transactions ahead of it. Each one runs as soon as its signer is known, while
others are still being opened. When all are known, those of a sender with several run once more, in
order. All of them start from the state before the block, so what they find out about the world may well
be wrong. They leave two things.

One is how each transaction went (`Ran` in `transactions`): what it looked at, what it changed and how
it ended, with the proof that it went like this in some world. The block's own thread takes it only if
the transaction and the block's surroundings are the very ones that it has itself. Then it compares all
that the transaction looked at with its own world: each account, each slot, and for an account that the
transaction created, that it has no storage. Only if all of that is the same does it take over the
changes. Otherwise it runs the transaction itself. `takes-over` in
`transactions/specs/Lemmas/Traces.antt` proves that this comes to what `Executes` says, and `Applies`
is proved of the whole block as before. The block's author is paid by every transaction, so that account
is compared only if the transaction itself looked at it.

The other is answers of precompiled contracts (`Known` in `precompiles`). An answer gets in only with
the proof that it is what the specification gives for that input, so it doesn't matter which thread
left it, or when. Of the five contracts whose answers are left open, that proof says nothing. For
those, only tests show that an answer is given for the same input that it was worked out for. If a
call costs at least 1,000 gas and another thread is already working out its answer, the block's own
thread waits for that one. It also waits for a thread that is running the transaction whose turn it
is. Before that, it brings the tries under the state's root up to date, which is proved to leave the
world as it is.

Both have a limit. The threads that help with a block begin with no more transactions once they have
used three times the gas that its header names, and `Known` keeps at most 64 times 256 answers. A block
comes to the same with any limit, which is proved. That the limits hold is tested.

The threads share all this under locks, whose contracts are Rattle's own. They don't promise that a
thread gets its turn, and `apply` isn't proved to end either. While a thread runs a transaction ahead or
works out an answer it can only wait for an answer that another one is working out, and whoever does that
waits for nobody. So threads can't wait for each other in a circle. But that is an argument, not a proof.

The other direction is proved too. Where `Accepted` holds of a header and a world after, and
`apply` returns, it gives that header and leaves that world, but for two exceptions, which
`Is_left_out` in `whole/specs` names:

- Running the block asks one of the five contracts whose answers are left open. `Accepted` then
  holds if any answers that fit the price lead to what the header says, so it can hold of a block
  that Ethereum refuses. What `apply` does then rests on `curves`, which is tested.
- A unit of blob gas costs 2^192 wei or more, in this block or by the header before. The code
  computes that price in 256 bits. No amount of ether comes near it.

It also asks that the header before fits its bytes, as every header does that `headers::decode`
gives, and that the schedule of blobs has no zeros, as none of the three here has.

What isn't proved is that `Accepted` says what `state_transition` of execution-specs does. That
is tested as all of our specification is: with every block of the official tests from its bytes,
valid or not, and with one bit changed.

The root of the state in `Accepted` is the root over a list that has every account and key of
which the world after holds anything, and no other, in rising order. There is only one such
list.

**A header after its parent.** `chain/specs` says whether a header may follow another one, as
`validate_header` of execution-specs does: the number and the time go on, the gas limit moves by
less than a 1024th, the base fee and the excess blob gas are the ones that the parent leads to,
the extra data has at most 32 bytes, and the parent's hash is the hash of the parent. `valid`
gives an answer or none. What is proved: an answer is the one of the specification. So is what
`base_fee`, `excess` and `blob_price` give. And `valid` gives none for a header that may follow
only if the price of blob gas is 2^192 or more.

**The root of the state.** `state/specs` says what the root of a world is for a list of accounts,
each with a list of its storage keys. An account that isn't empty is in the trie under the hash of
its address, with its nonce, its balance, the root of its storage and the hash of its code, and a
slot that doesn't hold 0 is in its account's trie under the hash of its key. That follows
`state_root` and `encode_account` of execution-specs. `state_root` and `storage_root` give exactly
that. The specification is only the root of the state if the list has every account that isn't
empty, each once, and with each all of its keys that hold something, each once. `places` makes
such a list from a world, and that is proved: its list has every account of which the world holds
anything and no other, in the rising order of their addresses, each with every key of which the
world holds anything and no other, in rising order. `Covers` in `state/specs` says so, and
`only_one` in `state/specs/Lemmas.antt` proves that only one list is like that. So a block's state root is
compared with the root over a list that the world alone fixes.

`next_root` gives the same root, and that is proved, but without hashing all of the state. The
world keeps the tries of the last root, for the accounts and for each account's storage. It also
keeps what the last block set in them, and the places that may have changed since. So the next root
only sets what is different now. That the tries hold these newer values, and what the tables hold
everywhere else, is an invariant of `World`, so every one of its methods is proved to keep it. The
specification of the world doesn't mention the tries, since no contract and no block can see them.
If two keys have the same hash, the tries aren't used, and the root is made from all accounts, as
before.

It doesn't make that list of all accounts either, unless it goes the long way. Its contract,
`RootIs`, says that there is such a list, and that the result is the root over it. That there is
one is proved: `Finite`, an invariant of the tables, says that they hold something in finitely many
places only, and `covering` in `state/proofs` makes the list from that. No code runs for it.

**Whole blocks.** `blocks/specs` says what a block does to the world. First the protocol calls
two contracts, for the beacon chain's root (EIP-4788) and for the hash of the block before
(EIP-2935). Then the transactions run in order, each in what the ones before have left of the
block's gas and blobs. Then come the withdrawals (EIP-4895), and the calls of two contracts
that ask something of the beacon chain (EIP-7002, EIP-7251), and in Amsterdam of two more
(EIP-8282). When `execute_block` returns, it has refused the block or come to the outcome and
the world that the specification gives. A single invalid transaction makes the block invalid.

By this specification a block has one outcome and one world only, unless it asks one of the five
contracts whose answers are left open. `execute_block` promises that too: whatever else the
specification allows for the block is what it gave, or the block asks one of the five.
`Leaves_open_block` in `blocks/specs/Openings.antt` says what asking one means: in the protocol's
own calls, or in a transaction after others that ran as the specification says. So a block that
asks none of them and is valid by the specification is never refused by `execute_block`, when that
returns.

**The block's access list** (EIP-7928). The world remembers every account and slot that
something looked at, also in frames that failed. `evm/specs/Looks.antt` says what each opcode
looks at. After each transaction, `note_changes` compares each account and slot with what it
was before, and takes down what is new. `world/specs/Accesses.antt` says which list comes out
of that: each account once, in rising order, with its slots in rising order. A block whose
list is too long for its gas limit is refused. The list's encoding and its hash aren't here.

**The parts below.** 256-bit arithmetic equals arithmetic on whole numbers modulo
2^256. Keccak-256 equals the sponge of FIPS 202 with Keccak's own padding. Memory
costs what the formula says. Going back to a checkpoint gives back exactly the
tables of that moment.

**No crash and no endless work.** Functions are total: they neither panic nor run forever.
That includes `run`, the loop of the machine. Each turn leaves less gas than before in the
running frame and the waiting ones together (`evm/specs/Lemmas/Fuel.antt`). It includes the crate
`curves` too, of which nothing else is proved. The exception is what may wait for another thread,
whose contracts hold only if it returns: `answer`, `complete`, `execute`, `execute_block`,
`apply` and all their variants, whose code can take answers that other threads leave behind a lock,
a `Crew`, and `state_root_by` and `next_root` in `state`. No proof here says anything about
running out of memory or of stack, which ends the program.

**Watching changes nothing.** `complete_watched` and `execute_watched` tell a program of each
opcode before it runs, for a trace or a debugger. What they come to is proved for every such
program, and `complete` and `execute` are the same functions with one that does nothing. Only
with one that says that it needs no steps, as that one does, does `run` go through blocks of opcodes.
`complete_knowing`, `execute_knowing` and `execute_block_knowing` take answers of precompiled
contracts that are known already, and come to the same, too. So does `execute_block_knowing` with
transactions that ran ahead.

**Everything has an outcome.** From any start, the specification takes a message to an ending
(`message-ends` in `precompiles/specs/Lemmas/Ends.antt`), and a transaction to a refusal or a
receipt (`transaction-ends` in `transactions/specs/Lemmas/Ends.antt`).

**No undefined behaviour in the programs.** For `examples/run`, `tests/frames`,
`tests/asks`, `tests/contracts`, `tests/decoding`, `tests/follows`, `tests/heads`, `tests/official`, `tests/parts`, `tests/roots`, `tests/statetest` and `tests/words`, Rattle has
checked a proof
about the executable itself.

Nothing here sets `proved = False`, lists modules as `unproved`, adds an axiom, uses
`unsafe` or calls foreign code.

## What is not proved

| Question | What we have instead |
|---|---|
| Does our specification say what Ethereum does? | It names the function of [execution-specs](https://github.com/ethereum/execution-specs) beside each part, and 360,000 random transactions, 120,000 random blocks and 100,000 random messages gave the same result in both. So did Ethereum's official tests for Osaka, BPO1, BPO2 and Amsterdam: 31,521 transactions, 49,206 blocks run from their parts, without [5,565](README.md#testing) that are wrong in something `execute_block` doesn't see, and all 54,705 blocks of these forks from their bytes |
| Is the last checkpoint always the failing frame's own? | Each frame takes one and drops one, so it should be. No theorem about a whole run says so |
| Do `complete`, `execute`, `execute_block` and `apply` always end? | The specification does for messages and transactions, and so does all code that doesn't wait for a lock or a thread. A thread that waits is woken in all tests, with 1 to 48 threads, but Rattle proves that only for locks of another kind than the ones used here |
| Do pairings and the contracts on BLS12-381 without a proof compute the right thing? | These five contracts gave the same as execution-specs in thousands of cases, with the official inputs among them. The sums, differences, products, inverses and square roots under them are proved, in `fp254` and `fp381`, and so is that both moduli are prime. So are the products, squares and inverses in the extensions by a root of minus one, and the products and squares of degree 12, which go by the extension of degree 6, also the products by the lines of Miller's loop. The inverses of degree 6 and 12 are proved to invert whenever the norm down to degree 2 isn't 0. That this holds for every element but 0, which needs xi to be no cube, isn't proved yet. The maps of Frobenius of degree 12 are proved to give the conjugate of each coefficient of w^k times xi^(k (p - 1) / 6), and each of those five constants is proved by computing it. That this is the power p isn't proved: it needs Fermat's little theorem in the extensions. The easy part of the final exponentiation is proved, for elements with such a norm, to land where the adjugate over the extension of degree 4 is the conjugate. That is how `field` defines the cyclotomic subgroup, and there the squares of Granger and Scott are proved to be the squares. Products and conjugates are proved to stay there, but no proof applies that to the powers in `curves` yet, which uses these squares on the strength of its tests. That the easy part is the power (p^6 - 1) (p^2 + 1) isn't proved either, for the same reason as for the power p. Sums and doubles of points are proved to follow the rules of SEC 1 for x and y, in both groups of BLS12-381 and in G2 of BN254, for any coordinates below the modulus, also at infinity and for a point and itself or its negative. In the same three groups multiples of a point are proved too, by doubling and adding along the binary digits, and so are the checks that a point is on its curve and in its subgroup. Both pairings read their points from the input with them, and so do the sums of products. For G1 of BN254 only the curve is checked. execution-specs also multiplies such a point by the order. That changes nothing if the curve has exactly that many points, which is well known, and not proved here. The rest of `curves` has no functional contracts: the compressed points of the point evaluation, the square roots in the extensions, its own loop for multiples, the maps to the curve and the pairings. All of it is proved to end and not to panic |
| Do several transactions in a row work? | `next_transaction` is proved. The official blocks and the random ones have several. Without the call of `next_transaction`, a fifth of the transactions in random blocks fail |
| Does the block fit its header, with its roots, hashes and limits? | `whole::apply` checks all of that, and it is proved that a block which it accepts fits its header as `whole/specs` says: `chain` checks a header against its parent, `trie`, `receipts` and `state` give the roots and the filter that a header names, and `requests` the hash of the requests. It is also proved that it refuses no valid block, but for the two exceptions named above. That `whole/specs` says what execution-specs does is tested: all 54,705 official blocks from their bytes, of which 7,672 are invalid, and 109,410 with one bit changed, are judged as execution-specs judges them. |
| Does whoever runs a block read its transactions with `signed`? | `whole::apply` does. For whoever calls `execute` or `execute_block` it is theirs to do, and [the next section](#what-the-caller-has-to-see-to) lists what else is |
| Do the test programs print the right thing? | Their own code has no contracts |
| Can it run out of memory or of stack? | Gas limits what a contract can use, but nothing proves that your machine has it. Calls and creations of contracts don't use the program's stack. The functions that call themselves go as deep as a key of a trie has nibbles, which is 64, or halve a list. A program that runs out of either dies |
| Is it fast? | That is measured, not proved. The 400 blocks of the private network in the [README's table](README.md#testing), with 72 transactions on average, take about 45 ms each on one thread and 10 ms with 15 threads more, on an Intel Xeon at 2.2 GHz. A full block of the test network Hoodi, with contracts that run for long, takes 80 ms on one thread. That says nothing about a block that somebody has made to be slow |

## What the caller has to see to

A contract says what comes out for what goes in. That what goes in is right is for the caller to
see to, and no proof and no check here notices if it isn't.

For `whole::apply` and `apply_ahead`:

- **The world is the one that the block before has left,** with every account, all storage and
  the protocol's contracts. `apply` doesn't compare the root of `world` with the state root in
  the header `parent`. With another world, a valid block is refused, since its state root doesn't
  come out. When you load a state, compare `state::state_root` with the header's root once.
- **The header `parent` is one that you trust.** `apply` checks that the block follows it, and not
  where it comes from. Its fields have to fit their bytes, as they do if `headers::decode` or
  `apply` gave it.
- **`hashes` has the hashes of the 256 blocks before,** by their numbers, or as many as there are.
  `BLOCKHASH` gives what is in there. A missing one counts as 0.
- **The rules fit the block's time:** the fork, how many blobs there may be, whether the parent is
  a header of Amsterdam, and the chain's id. Nothing here knows a chain's schedule.
- **After `None` the world is of no use.** Keep another one if you want to go on from the block
  before. A program that has to survive a bad block needs that, and a limit of its own on time.
  `apply` counts what a block's transactions cost at least before it looks for who signed them.
  If the first ones already need more gas than the block has, they run before it looks at the
  others. That the block comes to the same is proved. That such a block is refused early isn't,
  and only the time rests on it.
- **Which chain is the right one** is for consensus to say. A block that is valid here has only
  passed the rules of the execution layer. The blobs themselves and their proofs aren't looked at,
  only their hashes.

Tables hash their keys with a secret, so that nobody can choose many keys with one hash. The program
picks it when it starts, from where Linux has put its code, its stack and its heap. What a table holds
is proved to be the same with any secret, so only time is at stake. That nobody can guess the secret
isn't proved. If your system doesn't put programs in random places, call `tables::set_secret` with
random numbers before anything else.

`execute_block` and `execute` also take the transactions' senders, the authorities and the block's
surroundings as they are given. `whole/src/checking.rt` shows how to get them from the bytes.

Some functions have a `requires`, such as fewer than 255 answers for `requests_hash`, or sizes of
at most 32 bytes in `rlp`. A program that Rattle proves can't break one, because the build then
fails. A program that is built with `proved = False` can, and then no contract here holds.

## Where the specification differs from execution-specs

Each of these is meant to make no difference that anyone can see. That is an argument
on paper, and not a proof.

- **One kind of error.** execution-specs has an exception for each reason. They all take
  the gas and undo the changes, so here they are one. So the order in which an opcode
  checks its gas, its stack and the rest doesn't matter either.
- **Gas in parts.** execution-specs adds up what an opcode costs and charges it at once.
  Here memory and the rest are charged one after the other.
- **Warm accounts and slots** are part of the world here, and of the frame there. A list of
  changes undoes them, like the rest of the world, when a frame fails.
- **The answer of a call** is pushed as 0 when the call starts, and replaced if it goes well.
  execution-specs pushes it at the end. Nobody sees the stack in between.
- **Gas that comes back** is capped, so that a frame's gas and what it paid for memory stay
  below 2^64. The cap is never reached, since a frame gets back no more than it lent. That
  isn't proved.
- **An account that delegates, with nonce 0 and no ether,** can't come from a transaction,
  since each authorization raises the nonce. If a world has one anyway, taking its delegation
  back deletes its storage in execution-specs, and not here.
- **A message without enough ether**, or a creation at an address that is taken, fails at
  once. execution-specs refuses the first as a transaction, before it gets here.
- **An account that isn't there** is the same as an empty one. EIP-7523 says that no
  state has empty accounts, so whoever loads one must not either. In execution-specs, such an account loses its
  storage once a block touches it, and an authorization for it costs less than for one that isn't there. Tests of
  Nethermind and evmone start from such states, and 13 of them come to another result here.
- **One kind of transaction.** execution-specs has five types. Here there is one, whose parts may
  be missing. A legacy transaction has its gas price as highest fee and as highest tip.
- **Blobs or authorizations in a transaction that creates a contract** are refused as invalid by
  `execute`. In execution-specs, such a transaction can't even be decoded, and `signed` doesn't
  decode it either.
- **A block with ommers** isn't a block for `bodies`, which gives nothing for it. execution-specs
  reads such a block, and then refuses it as invalid.
- **The size of a block.** execution-specs encodes a block again and counts the bytes. `apply`
  counts the bytes that it is given, which `bodies` proves to be the only encoding of the block.
- **Fewer than 255 answers.** A kind of request is one byte, so `requests_hash` takes fewer than
  255 answers of the protocol's contracts. Osaka has two and Amsterdam four.
- **The price of blob gas** is a sum of terms that execution-specs adds up in a loop with no
  limit. Our specification has a limit of 4096 terms, and says nothing with more. Where it gives
  a price, the loop has ended, so the two agree there. `blob_price` gives nothing where the sum
  doesn't fit in 256 bits, which is from a price of about 2^230 on. `base_fee` gives nothing
  where a step doesn't fit in 256 bits, which needs a base fee of 2^192 or more. Then `valid`
  has no answer either, unless another check has already failed. `tests/follows` fails if there
  is no answer for a parent with a base fee below 2^192 and an excess blob gas of at most 150
  times the fork's fraction. At that excess a unit of blob gas costs e^150 wei, which is about
  10^65.
- **A header's numbers** have a size here: the difficulty and the base fee are below 2^256, and
  the block's number, its gas limit, the gas that it used and its time are below 2^64.
  execution-specs reads larger ones. It refuses such a block when it checks the header, except for
  a time of 2^64 or more, which no chain reaches, and for the gas used, which it never comes to.
  `decode` gives nothing for them.
- **A legacy transaction as a string.** In a block it is a list, and only one with a type is a
  string. A string that starts with 0x80 or more is no transaction here, as EIP-2718 says.
  execution-specs refuses it too for Osaka. For Amsterdam it reads one that starts with 0xc0 or
  more as a legacy transaction.
- **A trie's entries** are a list here and a dictionary in execution-specs, so the keys have to
  differ, and that is for the caller to see to. The specification also counts how many nodes may
  be inside each other, and `root` allows as many as the longest key has nibbles. With keys that
  differ, no trie is deeper. That bound is tested and not proved. That the order of the entries
  doesn't matter if their keys differ is proved, as `root_order` in `trie/specs/Lemmas/Order.antt`.
- **Numbers in signed transactions** have a limit here: 2^64 for the nonce and the gas, and 2^256
  for fees. execution-specs reads larger ones, and then refuses the transaction, since no account
  has such a nonce or so much ether, and no block so much gas.
- **What a transaction costs** is capped at 2^64 - 1, which is more than any may pay.
- **The refund** counts modulo 2^64, since a single step may make it smaller. Its final
  value is never below zero.
- **The base fee for blobs** is an input, and so is how many fit in a block. Whoever starts
  the EVM works them out. execution-specs has a fork for each change of that number.
- **Gas for new state** that comes back is capped at 2^64 - 1, like other gas. No transaction has
  more than 2^32.
- **A failed precompiled contract or opcode** takes all gas of its frame at once. execution-specs
  first gives back what the frame paid for new state from its other gas, and then takes that too.
- **A block with room for 2^64 gas** or more is refused. A block's limit differs from the one
  before by less than a 1024th, so no chain gets there.
- **A fresh world.** execution-specs makes a new state for each transaction and each call of the
  protocol, and adds its changes to the block's. Here there is one world, and
  `next_transaction` forgets between them what shouldn't last.
- **A block's access list** has the accounts and slots that something looked at.
  execution-specs also adds those that only changed. Here every change comes after a look.

One difference can be seen, in the first block of Amsterdam. execution-specs reads the parent's
blob gas only if the parent is a block of BPO5 or of Amsterdam, and takes it for 0 after a block of
BPO2 ([issue 3840](https://github.com/ethereum/execution-specs/issues/3840)). Here it is read from
any parent. Sepolia and Hoodi went from BPO2 to Amsterdam. With their real parents, execution-specs
refuses the first block of Amsterdam on both, and `valid` accepts it, as the networks did.

execution-specs is read at commit `10b6ce9c664e44099bca63387faf88504fa68e1f`, in its
forks `osaka` and `amsterdam`. On 27 December 2026 nothing in these two had changed since. Amsterdam
is live on the test networks Sepolia and Hoodi. It isn't on mainnet yet, and its rules may still
change.

## What the proofs rest on

- **AnTT**, the proof assistant that checks them. It is new, and no person has read its
  kernel line by line.
- **Rattle's front end**, which turns source code into the form that proofs are about. It
  isn't proved, and is known to compile some programs wrongly.
- **The definitions**: the meaning of that form, the logic, and the contracts of the
  standard library.
- **The machine model**: an x86-64-v3 processor and Linux, as Rattle models them. Nothing
  checks the processor when a program starts. An older one either stops at an instruction that it
  doesn't have, or goes on with wrong numbers, because it takes `lzcnt` and `tzcnt` for other
  instructions. `/lib64/ld-linux-x86-64.so.2 --help` says at its end whether a machine has
  x86-64-v3. No code here asks which processor it runs on, so there is no second path that
  only some machines take. Rattle's model covers Intel's processors from Haswell and AMD's from
  Zen, but none with a feature that is newer than the model.
- **The threads' waits**: a lock or a wait of Rattle's standard library always wakes up. That is
  assumed for the kind of locks that `whole`, `precompiles` and `transactions` use.
- **Constants**: the compiler works out those that call a function, such as a curve's prime or
  a contract's address. Proofs see only the value that comes out.
- **The build**: Rattle's own executable, which you make yourself, Bazel and its caches. We build
  in folders that keep caches from earlier builds. `MODULE.bazel.lock` has the hashes of what
  Bazel fetches. But Rattle is found by its path, and Bazel doesn't look at its commit. That is
  what `tools/check_rattle.sh` is for.
- **Files that stay as they are during a build**: a change in the middle of one can give a verdict
  about the text before it.

We prove with Rattle's commit `3237c1496` only.

## Check it yourself

`bazel build //...` ends with exit status 0 only if every proof was accepted. Beside each
program, `NAME.verdict` is the one that was verified, and `NAME` is a copy of it. If any
axioms were used, Rattle prints them and writes them to `NAME.verdict.axioms`. There
should be none.

Then change something small, such as a gas cost in `evm/src`, and build again. It should
fail.
