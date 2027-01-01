# Vasweft 🩸

<img src="assets/vasweft-icon.svg" alt="Vasweft blood-drop and weft mark" width="96" align="right">

> A native Blood experiment in distributed runtime composition and Erlang interoperability.

**Early pre-alpha.** Blood has no backward compatibility before 1.0, its
ownership checker has known gaps, and its crypto and TLS implementations are
unaudited. Vasweft is experimental and not for production. Use loopback by default; explicit private-interface addresses are for controlled development only. The native runtime protocol has no authentication or encryption.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Blood](https://img.shields.io/badge/written_in-Blood-ff1739?style=flat-square)](https://blood-lang.org)

Built with [Blood](https://blood-lang.org). An unofficial community experiment,
not affiliated with or endorsed by Anomaly. [Project artwork](assets/README.md).

Vasweft explores how reusable, protocol-independent building blocks can serve
both native Blood programs and existing Erlang/Elixir systems. Its first
experiment is a hidden Erlang distribution endpoint (Shunt) and a native Blood
peer, sharing bounded framing, byte cursors, a sequential request lifecycle,
and the Blood standard library's real and simulated networking. The reusable native runtime hosts application-defined services, resolves incarnation-fenced endpoints, and multiplexes concurrent requests across real TCP connections. The older bounded runtime demo remains a regression fixture.

The longer-term research direction is composable distributed runtimes, with
BEAM compatibility as one possible projection rather than the core architecture.
This is not a BEAM implementation, a complete Erlang node, or an actor framework.

## Architecture

![Vasweft architecture: native Blood peers and Erlang/Elixir distribution share the Vasweft core and Blood standard library](assets/vasweft-architecture.svg)

The native `peer` app uses the core directly. The `echo` and `probe` apps use
Shunt to interoperate with stock Erlang/Elixir nodes. Shunt owns EPMD discovery,
cookie authentication, ETF and distribution routing; Vasweft owns shared
bounded framing, byte cursors, a sequential request lifecycle, a bounded local
endpoint registry and the native wire protocol. The probe also uses the core
lifecycle directly; the echo listener uses the endpoint registry for peer-name
reservations. Shunt remains responsible for PID and ETF correlation. The `vasweft_runtime` package adds versioned native messaging, node identity, concurrent dispatch, connection ownership, and an optional task-backed mailbox above the core. `runtime-node` consumes it; `runtime-demo` retains the older local and remote experiments. Downward arrows show the main package dependencies; apps
also use Blood std directly. The top bidirectional arrows show wire
interoperability. The diagram depicts the core transport experiment; the
optional topology, shared projection and durable execution packages are
described below and in the code map. This is not a full actor runtime.

## Current status

The initial import was validated with Blood 0.0.29 and stock Erlang/OTP 29 on
Ubuntu 26.04 (WSL2): 12 Blood tests, 16 independent socket tests, zero lint
findings, and live ping/echo and node-down detection with two simultaneous OTP
peers. The native Blood protocol and deterministic network partition/heal and
replay tests also pass. The outbound-client experiment adds EPMD lookup and a
Blood-initiated hidden-node request; its suite includes 15 Blood tests, 28
independent socket tests, and a reverse-direction stock OTP acceptance test.
Turn 007 passed that reverse-direction live test on WSL2. Turn 009 recovered
Turn 008's application-supplied `RegisteredHandler` and second named endpoint,
and passed 17 Blood tests, 31 independent wire tests, zero lint findings and
stock OTP acceptance in both directions. The root `blood-resource.json`
describes the experimental package. Turn 010 extends the native probe to a
bounded sequence of correlated exchanges on one authenticated connection; it
passed 19 Blood tests, 39 independent wire tests (twice), zero lint findings
and stock OTP acceptance in both directions. Turn 011 bounds echo registration
startup and cancels its listener scope on EPMD connection loss; it passed 20
Blood tests, 48 independent wire tests twice, zero lint findings and live OTP
acceptance including actual EPMD loss. Turns 012–013 share the outbound registered
request envelope and correlated reply path across echo and description clients;
Turn 013 passed 23 Blood tests, 54 wire tests twice, zero lint findings and live
stock OTP and native acceptance. Turn 014 passed 23 Blood tests, both 60-case
wire runs, all three builds and live OTP/native acceptance including actual
EPMD loss on both roles (one unused-service lint advisory). Turn 015 passed
27 Blood tests, both 65-case wire runs, all three builds, zero lint and full
live acceptance including broad ETF terms. Turn 017 validated the independent
native peer's bounded batch and total session deadline (29 Blood tests, 76
wire tests twice, zero lint and full live acceptance). Turn 018 added exact-length
frame receives for native replies and fixed-size Shunt handshake messages; all
33 Blood tests and three builds passed, but one wire test assumed FIN rather
than RST on refusal. The repaired candidate retains early rejection and adds
coverage for an invalid status of the correct length. Turn 019 passed all 33
Blood tests, both 81-case wire suites, zero lint, all three native builds and
full stock OTP/native acceptance. The shared inclusive-length framing policy
now also rejects impossible variable-length handshake headers, without
restricting trailing extensions. Turn 020 passed 37 Blood tests, both 86-case
wire runs, zero lint, all three builds and full stock OTP/native acceptance.
Turn 021 passed the new 12-case Blood socket fixture twice and the 86-case
independent wire suite twice, with full live acceptance. Turn 022 passed the
20-case Blood native fixture and 88-case independent wire suite twice, 37 Blood
unit tests, zero lint findings, four builds, and live OTP/native acceptance.
Turn 023 passed both 21-case Blood Shunt fixture runs, both 20-case native
fixture runs, both 88-case independent wire runs, 37 unit tests, zero lint,
five builds and live OTP/native acceptance. Turn 024 passed the expanded
38-case Shunt fixture twice, both 20-case native fixture runs, both 88-case
independent wire runs, 37 unit tests, zero lint, five builds and live OTP/native
acceptance. Turn 025 passed 40 Blood tests, both 20-case native fixtures,
both 38-case Shunt fixtures, both 88-case independent wire runs, zero lint,
five builds and live OTP/native acceptance. Turn 026 passed 46 Blood tests,
both 20-case native and both 38-case Shunt fixtures, both 88-case independent
wire runs, six builds (including the local supervision demo), zero lint
and live OTP/native acceptance. Turn 027 moves the process orchestration
for both socket fixtures into Blood tests; the wire fixtures, independent
Python oracle and stock OTP tests remain unchanged. Turn 027 passed 46 Blood
tests, both 20-case native and both 38-case Shunt integration runs, both
88-case independent wire runs, six builds, zero lint and live OTP/native
acceptance. Turn 028 passed 53 root Blood tests, seven tagged local call tests
on the native engine, all repeated socket suites, six builds, zero lint and
live OTP/native acceptance. Turn 029 introduces the first two-process native
service experiment and a separate independent Blood runtime socket suite.
Run the expanded suites after changes.
See the limitations below before experimenting.

## Build and test

Requirements: Blood **0.0.29**, Clang 16+, Linux x86-64 (tested); Python 3 for external acceptance scripts. For the live OTP test also install `epmd` and `elixir` (OTP 29 target).

```sh
./scripts/build.sh
./scripts/test-fixture.sh native  # 20 real native socket tests
./scripts/test-fixture.sh shunt   # 38 real Shunt socket tests
./scripts/test-fixture.sh runtime # legacy runtime regressions
./scripts/test-fixture.sh cluster # real three-node distributed execution
python3 tests/wire.py
python3 tests/live.py             # opt-in, needs stock OTP and Elixir
```

If Blood is not in PATH:

```sh
BLOOD="$HOME/.blood/bin/blood" ./scripts/build.sh
```

The build script runs `blood check`, `blood test`, the tagged local call
tests on `--engine native`, `blood lint`, checks and
lints the standalone process-fixture package, and builds `build/echo`,
`build/peer`, `build/probe`, `build/runtime-demo`, `build/runtime-node` and the test-only
`build/native-fixture` and `build/shunt-fixture`. Neither fixture has a dependency
on Vasweft or Shunt. The native fixture sends literal native-wire transcripts and verifies every received byte,
including a maximum-length payload. It drives the real peer in both directions
and tests 32-exchange batches, representative no-pipelining boundaries, total
deadlines across completed exchanges, malformed headers, same-length incorrect
replies, and partial EOF. Both fixture directions use OS-assigned listener
ports to avoid a reserve-and-release race.
The Shunt fixture independently implements fixed EPMD ALIVE2 and PORT2
transcripts, both handshake roles, challenge digests, a tick barrier and a
correlated description exchange. It checks legacy and modern creation values,
registration loss, malformed lookup fields, premature lookup completion,
wrong node identities and invalid digests. Connected tests verify independent
registered-name routing, raw nested ETF echo, PID name/creation/ID/serial
correlation across three requests, ignored unrelated traffic, malformed matching
replies, exact and one-over ETF dispatch budgets across siblings/list tails/map
keys and values, opaque binary bytes, session isolation and registration loss
while a reply is withheld. It uses only disposable loopback
sockets and a fixture-specific cookie. The standalone `tests/process-fixture`
package contains native, Shunt, legacy runtime and multi-node integration tests using Blood's `std.sys.spawn_io`,
timed reads, exit-status waits and owned child cleanup. It imports neither
runtime package. The runtime lane checks actual two-process calls and both
roles against independently encoded fixed-width frames, including stale
generations, token mismatch, length/version rejection, limits and disconnects.
Host-mode cases also check cross-connection state, stateless replies,
partial frames, fail-stop fencing, and all eight connection slots.
The Bash entry point only selects the suite and supplies the
binary directory. The child environment contains the test-specific values and
an explicit `BLOOD_THREADS` override if set, not real Erlang cookies. The
separate wire suite uses independent Python sockets and hashlib; neither Blood
fixture is a substitute for the live OTP test. `tests/live.py` returns 77 if OTP
or Elixir is missing.

### Test parallelism

Blood 0.0.29's `blood test --help` and `blood build --help` expose
`BLOOD_JOBS=N`; the compiler's default uses RAM/cgroup memory limits. Leave
it unset for the native automatic policy, or set a positive worker count to
investigate resource pressure or reproduce a failure. `BLOOD_THREADS` is a
separate limit for the native runtime's `PoolTasks`, not a test-suite job count.
Do not set both to the number of cores blindly. For example:

```sh
BLOOD_JOBS=1 ./scripts/test-fixture.sh native   # diagnostic serial worker policy
BLOOD_TEST_PROFILE=1 ./scripts/test-fixture.sh native # native phase timings
```

The integration entry point selects `--engine native` for real child
processes and sockets, and always disables cached test verdicts because
external executables can change without test-source changes. Unit and
simulated tests keep their existing engine selection and replay behavior.
The standalone integration package is deliberately not a root workspace
member, so ordinary `blood test` from the root needs no built executables.
Run all four tagged integration suites after building. Repeat only to investigate a failure or when additional evidence is justified.
Independent Python wire and stock OTP acceptance remain separate and are not
parallelized by a custom scheduler. Blood's own job policy is authoritative;
its exact automatic worker count and resource limits can vary by environment.


## Native distributed runtime

`packages/vasweft-runtime` is a reusable package, not a framework-specific
counter protocol. It depends on the small Vasweft core and Blood's Net,
Random and Scheduler capabilities; Shunt does not depend on it. Its modules
are deliberately horizontal:

- `message`: versioned binary envelopes, names, node incarnations, endpoint
  references, correlation and response status.
- `host`: protocol-independent registration, owner-issued leases, exact-reference
  validation and shared bounded admission through `Handler`.
- `service`: typed confirmed, application-failure, pre-admission rejection and
  uncertain outcomes.
- Root runtime: native concurrent connection ownership and wire projection.
- `client`: a persistent connection with one reader, one writer, bounded
  pending operations and independently owned completion tickets.
- `discovery`: bounded explicit peer directories, concurrent catalog observations,
  exact routes and optional selection policies.
- `mailbox`: an optional task-backed policy with bounded admission and a
  distinct reply sink per admitted work item. Direct handlers need no mailbox.

An application creates a `Node`, owns its sealed linear registration leases, supplies a shareable
`Handler` implementation through a Blood layer, and owns the listener and
scope running `serve`. The handler receives the registered name, exact
local generation and opaque payload. A stateful consumer registers its mailbox with `Node.register_mailbox`; the
registry owns the admission binding for that exact generation. The worker owns
its lease and queue, consumes the lease with `EndpointLease.retire`, and closes
and drains the queue on exit. No separate application dispatch map is needed.
Clients `connect` to an explicit named peer, run `Session.run` once in their
owning scope, resolve a service and `submit` an operation for an exact
endpoint. Each ticket is consumed by `wait` or `abandon`. `batch` is only
an API convenience; there are no wave markers or synchronization barriers
on the wire. `invoke_named` is a convenience for a single resolve-and-call
conversation, not a transparent reconnection or retry policy.

Native protocol v1 uses the existing four-byte length frame. Each body starts
with `VW`, version 1 and a message kind. A hello carries a 128-bit random
process incarnation and a bounded name. Resolve/call requests carry a
strictly increasing nonzero u64 connection-local ID, target incarnation,
endpoint generation, length-prefixed name and opaque payload. Responses
carry the request ID, status, generation and payload. Names are 1–128 ASCII
letters, digits, slash, dot, underscore or hyphen; payloads are at most 64
KiB. There is no requirement for a particular application serialization.

A node may serve incoming connections while making outgoing requests.
Defaults are sixteen concurrent connection owners, eight execution workers
per connection, 32 global execution permits, 32 queued requests and 32
queued responses per connection, 30 s read-idle and 10 s work/write
budgets. The client has at most 32 pending operations by default. Full
admission can return `Busy`; an invalid or retired exact reference returns
`Stale`. A successful response is `Completed`; application-defined failure
is `ApplicationError`; a known refusal is `Rejected`. Loss after possible
submission, an interrupted handler, or a timed-out admitted mailbox call is
`Unknown`. The high-level `Session.invoke` and `invoke_named` APIs return typed `Outcome`
values; local pre-admission causes remain distinct from generic remote rejection. A caller abandoning a ticket does not cancel or undo remote work.
The owner must close a failed session and join its pump before releasing its
resources. A timed-out ticket can occupy a pending slot until a reply or
session closure. No automatic replay, global fencing, authentication,
exactly-once execution or durable state is provided. Optional topology management
is a separate package.

### Working composition

Run the following on separate terminals after building; use the actual
`ready:PORT` emitted by each host in subsequent commands. Fixed ports here
are only a readable example; the integration harness uses OS-assigned ports.

```sh
./build/runtime-node host alpha 127.0.0.1:19001
./build/runtime-node host beta 127.0.0.1:19002 alpha 127.0.0.1:19001
./build/runtime-node host gamma 127.0.0.1:19003 alpha 127.0.0.1:19001 beta 127.0.0.1:19002
./build/runtime-node call caller gamma 127.0.0.1:19003 job 'one abc' job 'two xyz'
./build/runtime-node call caller beta 127.0.0.1:19002 ledger 'get one' ledger 'get two'
```

Gamma sends analysis work to alpha and records its results in beta's
independently owned volatile ledger. All nodes host binary echo, analysis,
ledger, bounded wait, relay, job and route services; peer configuration belongs to
the example, not to the library. The native cluster acceptance drives the
same binary, observes an out-of-order response, kills an admitted node,
checks surviving nodes, rejects a stale reference and reconnects after restart.
`tests/wire.py` also checks the new wire independently, including maximum binary
payloads, duplicate IDs and stale incarnations. Both targets are intended to build
from the same source; successful cross-environment execution must be reported
from the actual workstation, not inferred from Linux results.

### Service discovery and routing

The `discovery` module takes a configured directory of at most 16 distinct
logical peers and observes them concurrently using native Blood tasks. A
catalog reports at most 256 registered services, exact endpoint generations
and a revision that changes on every successful claim or retirement. The
revision is meaningful only within the node incarnation reported by hello.
Catalog observations are not execution leases or proof of node membership.
The native v1 control request (kind 7) returns a kind-8 catalog in an ordinary
correlated response; the application payload format remains independent.

Applications may use `routes` to implement their own selection policies or
`unique` to require one service across the entire successfully observed
configured directory. The latter reports `Incomplete` if any peer cannot be
observed, even if one reachable peer offers the service. A `Route` invokes its
exact reference and never silently redirects to a restarted node. Catalog
snapshots are point-in-time, not globally atomic; admission rechecks the
actual registry. Discovery does not authenticate peers or prove partition-safe
uniqueness, and an unreachable peer is not necessarily dead. Each network
phase has a bounded budget; no background polling or retry is imposed by this one-shot API.

```sh
./build/runtime-node host-services alpha 127.0.0.1:19001 echo,analyze
./build/runtime-node host-services beta 127.0.0.1:19002 echo,ledger
./build/runtime-node host-services gamma 127.0.0.1:19003 route alpha 127.0.0.1:19001 beta 127.0.0.1:19002
./build/runtime-node discover caller alpha 127.0.0.1:19001 beta 127.0.0.1:19002
./build/runtime-node call caller gamma 127.0.0.1:19003 route 'ledger put job complete'
./build/runtime-node route caller ledger 'get job' alpha 127.0.0.1:19001 beta 127.0.0.1:19002
```

The same node executable hosts independently selected services. In this
composition `ledger` and `analyze` have one observed destination each,
`echo` is ambiguous, and a failed peer leaves the directory incomplete.
Applications can choose other explicit routing policies without changing
transport, endpoint admission or execution semantics.

### Continuous topology and service lifetimes

`packages/vasweft-topology` is optional and depends on the runtime, not the
other way around. Its pure `State` reducer accepts stamped observations;
`Topology` owns synchronization, a bounded lifecycle journal and membership
controls, while `Topology.run` owns the effectful per-peer observation loops
in a caller-owned Blood task scope. Configure, retarget or remove a peer by
logical name. Configuration epochs and probe ordinals reject obsolete results;
within one incarnation, older catalog revisions cannot overwrite newer ones.
No lock spans network operations or subscriber waits.

The native protocol now supports a kind-9 catalog watch (name `catalog`,
zero generation, u64 big-endian revision and u32 big-endian wait in ms).
A kind-8 catalog means changed, a kind-10 payload with a u64 revision means
unchanged, including for an empty catalog. Waits are capped at 10 seconds and
must be shorter than the server's read-idle budget. Each connection has a
separate watch worker and one-slot watch queue, with eight global watch permits
by default. Watchers still use connection and response capacity. Registering
or retiring a lease detaches and signals the local waiters without polling.

A topology's exact routes are candidates for application policy; `unique`
requires a complete observed directory. A loss of contact withdraws candidates
but does not retire endpoints. A different observed incarnation invalidates
old references without asserting the old process is dead. Same-incarnation
catalog removal is reported as retirement. Watches observe snapshots, not
an exhaustive remote event log. Retry backoff concerns observation only, never
replay of a potentially executed operation.

`Topology.subscribe()` returns a linear cursor and coherent initial snapshot.
`Subscription.next`/`poll` read the bounded shared journal; a lagging subscriber
receives `ObservationGap` with a fresh snapshot instead of a misleading event
suffix. The cursor is explicitly closed. A consumer need not allocate a queue
per event or block the producer. `Topology.close` follows termination of its
owning driver and subscriber tasks. Membership remains explicit, not gossip,
consensus, authenticated authority or a proof of failure.

A real application can observe service replacement without restarting the node:

```sh
./build/runtime-node host-managed alpha 127.0.0.1:19001 ledger,echo
./build/runtime-node watch watcher alpha 127.0.0.1:19001
./build/runtime-node call caller alpha 127.0.0.1:19001 ledger replace
./build/runtime-node call caller alpha 127.0.0.1:19001 ledger retire
```

The opt-in loopback-only `host-managed` mode implements application-owned
replacement/retirement policy; it is not a general remote management protocol.
`replacing`/`retiring` acknowledge the requested transition, not its completion.
The lifecycle stream exposes the observed transition; replacement creates a
fresh mailbox and volatile state. The ordinary hosted routing service now uses
continuous topology rather than performing a whole-directory scan per call.


## Shared native and Erlang execution

`packages/shunt-runtime` is an optional adapter over the same runtime host and
Shunt. The Shunt package remains usable independently. The native wire and
ETF projection share the `Node.invoke` admission boundary, exact endpoint
references, handler and optional mailbox state; neither transport implements
a second execution model. `Node.register` returns a sealed linear `EndpointLease`.
Its reference is transferable, but retirement consumes the lease issued by the
exact owner registry and removes its matching generation and mailbox binding. This is local ownership, not
partition-safe distributed authority or authentication.

The example node can expose its services to both transports at once:

```sh
SHUNT_COOKIE=development-cookie ./build/runtime-node federate alpha 127.0.0.1:19001 alpha 127.0.0.1
```

Use an existing local EPMD daemon (optionally set `ERL_EPMD_PORT`). The
registered Erlang ingress is `:vasweft`. Send `{vasweft,resolve,Pid,Tag,Name}`
with binary name and nonempty binary correlation tag of at most 64 bytes,
then `{vasweft,call,Pid,Tag,EndpointRef,Payload}` with the returned opaque
reference. Replies are `{vasweft,Tag,Status,PayloadOrRef}` with status
`resolved`, `ok`, `application_error`, `rejected`, `stale`, `busy`, or
`unknown`. The embedded PID must match the distribution control sender.
Native and Erlang clients can mutate and read the same task-owned ledger.
EPMD loss stops the Shunt projection without retiring the native host.
The projection is loopback-only and does not implement BEAM process monitors,
virtual PIDs, transparent retries, or production transport security. Application
failure may follow mutation; uncertainty does not authorize replay.

## Optional durable command execution

`packages/vasweft-durable` is independent of all transports and runtime
packages. Its sealed linear `Store` exclusively locks a local journal;
applications supply a pure `Transition` over opaque state and command bytes.
The store persists the resulting state, application status, reply and exact
command under a caller-supplied 128-bit key in an explicitly identified stream
and schema. Replaying that key with identical bytes returns the recorded
receipt, including application errors. Different bytes under a retained key
are refused. Creation is exclusive; recovery never silently creates a store.

Records have CRC32C checksums. A complete record is synced before an
alternating checksummed metadata seal is written and synced. Recovery validates
the selected committed prefix, discards unsealed suffix bytes and syncs before
serving receipts. A write or sync failure poisons the owner and leaves the
outcome uncertain until explicit recovery. Recovery assumes previously stable
writes survive; an unreadable newest seal can look like an interrupted seal
write. Arbitrary media corruption and physical power-loss survival are not
qualified. Windows directory metadata durability is not established.

The journal retains all accepted keys (no eviction or compaction): at most
4096 records after initial state, 64 MiB on disk and 64 KiB per state, command
or reply. Full stores refuse new commands but replay retained commands.
`packages/vasweft-durable-runtime` is an optional adapter to an ordinary
task-owned mailbox, using `VDC1` commands and `VDR1` receipts. Its payloads
reserve 44 command bytes and 14 response bytes for the protocol envelope.
Both native and Shunt projections can use that same owner without adding a
dependency on storage to either transport. The caller explicitly chooses
whether to resubmit the same stream, key and bytes; there is no automatic
retry or guarantee about external effects.

The durable jobs composition demonstrates application-owned claims and
recovery using a journal in a trusted local directory:

```sh
# Terminal 1; use an unused path for creation.
./build/runtime-node durable-host alpha 127.0.0.1:19001 /tmp/vasweft-jobs 1 1 create
# Terminal 2; stream 1:1, distinct command keys 1:1 and 1:2.
./build/runtime-node durable-call caller alpha 127.0.0.1:19001 1 1 1 1 'submit job input'
./build/runtime-node durable-call caller alpha 127.0.0.1:19001 1 1 1 2 'claim job worker'
# Restart terminal 1 with recover instead of create; repeat a command key
# to obtain its original result, or use a new key for a fresh get.
```

`release` and `finish` require the current worker name and claim generation;
reassignment increments that generation and rejects obsolete claims. Even
reads are recorded commands. An optional Shunt alive name and `127.0.0.1`
after `create`/`recover` expose the same journal to local Erlang clients.
This is local exclusive ownership and fenced application state, not
authenticated workers, remote placement authority, replication, consensus,
automatic failover or exactly-once external job execution.

## Shared request lifecycle

`vasweft.sequence.Batch` is a small, affine (intended to be move-only) state
machine used by the native `peer` client and the Shunt `probe` client. Its
owner supplies a positive count and a maximum, reserves exactly one token
with `begin`, and calls `complete(token)` only after the protocol-specific
reply validation succeeds. Overlapping, stale, duplicate and future local
completions are rejected without advancing the batch. The token sequence
starts at 1 for each owner; tokens are not global or transferable identities.

The native wire format is unchanged and contains no token: it relies on
ordered exchanges and exact payload validation, not wire-level replay
protection. Shunt maps the token to its synthetic PID ID and independently
validates the full PID and payload. Both clients retain their total deadline,
close their connection on exchange failure, and never retry automatically.
This component has no network capability, mailbox, task, or clock API. It is
a first reusable runtime contract, not an actor system or concurrent request
multiplexer.

## Shared endpoint ownership

`vasweft.endpoint.Registry` is an owner-local name-to-generation map with a
caller-supplied positive capacity. `claim(name)` reserves an unused name and
issues a monotonically increasing u64 generation. Duplicate names, full
registries, empty names and generation exhaustion are rejected without changing
existing entries. `resolve(name)` reports the live reservation, and
`release(name, generation)` removes it only if the generation still matches.
The generation is never recycled within that registry, including after all
names have been released. It is not a globally unique or authenticated identity.
Registry ownership, synchronization and name-size policy belong to the caller;
the bound is live entry count, not an arbitrary allocation or byte quota.

The echo listener shares one registry protected by the existing Blood mutex
and keeps its four worker slots. It reserves the full node name before the
cookie handshake and releases it on scope exit. No lock is held across I/O,
no wire identity changed, and a failed competitor cannot replace the existing
reservation. `runtime-demo` uses the same contract under a single supervisor.

## Local supervision experiment

```sh
./build/runtime-demo
# restarted counter: 5; sibling: 11
```

`apps/runtime-demo` uses Blood's scoped tasks and bounded `std.sync.Channel`
mailboxes directly. Its supervisor registers two named counters, owns their
mailboxes, and checks the live generation before each nonblocking enqueue.
The first counter processes `Add(2)`, exits on a deliberately injected `Crash`,
and leaves `Add(99)` queued. A fourth enqueue is rejected because the mailbox
is full. The supervisor joins the failed worker, closes/releases its mailbox,
removes its reservation and starts one fresh incarnation. Stale dispatch and
stale release are rejected; the replacement processes only `Add(5)` and `Stop`.
A sibling remains in the same task scope, receives `Add(7)` and `Add(4)` on
either side of the restart, and finishes with 11. Failure is an explicit exit
value, not an unhandled trap; the demo does not replay old queued work. A
five-second cooperative total timeout bounds the scripted run.

The same local workers now accept caller-driven requests:

```sh
./build/runtime-demo request counter 2 sibling 7 counter 3 sibling 4
# counter: 2
# sibling: 7
# counter: 5
# sibling: 11
```

The command accepts 1–32 `NAME AMOUNT` pairs, with names `counter` and
`sibling` and unsigned 64-bit amounts. It validates all input before starting
workers; each invocation starts fresh local state. A single supervisor owns
both names and channels. Each worker has a one-slot input queue and one-slot
reply queue in this mode. The caller uses the core sequence for exactly one
outstanding request per endpoint, including a final acknowledged stop. The
worker executes each dequeued command at most once, replies without
blocking, and includes the registry-local generation and request token. The
caller advances the sequence only for a matching reply. The CLI prints totals
only after both workers stop and join. The scripted restart demonstration
remains available with no arguments.

The call path uses a one-second reply budget and a five-second cooperative
outer deadline. Stale and already-closed endpoints are rejected before
reserving a token. Admission failure after reservation, an incorrect reply,
a timed-out or cancelled admitted call, or a worker exit without a reply
abandons the exchange and closes both channels. The supervisor joins before
retirement; old queued work is not replayed into a replacement. Cancellation
is not rollback: a worker may already have changed its local state before the
caller loses its reply. No automatic retry, durable completion record, or
exactly-once remote delivery is claimed. A full reply queue terminates that
worker rather than blocking it. Tests cover the failure paths, stale callers
across replacement, and both deterministic and native execution.

The mailbox/worker policy is application code, not a generalized actor API.
There is no durable state, crash recovery after process loss, dynamic restart
tree, or delivery guarantee. The build script checks both local modes and
invalid input.

## Native service experiment across processes

```sh
# Terminal 1 (0 requests an OS-assigned port; the actual port is printed)
./build/runtime-demo serve 9902
# Terminal 2
./build/runtime-demo call 9902 counter 2 sibling 7 counter 3 sibling 4
# counter: 2
# sibling: 7
# counter: 5
# sibling: 11
```

This is a separate, application-owned protocol, not a new native-ping opcode
or a Shunt extension. It reuses `vasweft.recv_frame_exact`, `send_frame`,
`Cursor`, `sequence.Batch` and the same local registry, mailboxes and worker
code. The server accepts one loopback connection, owns two fresh workers for
that session, and exits at the end. The caller discovers both registry-local
generations, issues up to 32 sequential additions, then explicitly finishes.
The finish acknowledgment follows closing, joining and retiring both workers.
Both sides enforce a single cooperative total deadline, including accept/dial
and every exchange (`VASWEFT_RUNTIME_MS`, 50–600000 ms; defaults 120000 for
serve and 5000 for call). Each admitted local call has the existing one-second
reply budget. The client validates all arguments before connecting and prints
totals only after a complete successful session.

### Experimental runtime wire envelope v1

Every frame uses a four-byte big-endian length of exactly 25, followed by:

| Bytes | Meaning |
|---|---|
| 0–2 | ASCII `VS`, version byte `1` |
| 3 | Operation |
| 4–7 | Connection-local sequential token (u32) |
| 8 | Name selector: `1` counter, `2` sibling, `0` finish only |
| 9–16 | Registry-local generation (u64) |
| 17–24 | Value (u64) |

All multibyte fields are big-endian. Discovery (`0x41`) uses zero generation
and value, first token 1/name 1, then token 2/name 2; reply `0x81` returns
the current nonzero generation and zero value. Add (`0x42`) carries the
discovered generation and amount; reply `0x82` echoes name, token and
generation and returns the total. `0x83` echoes a rejected stale/foreign
generation with zero value, without admission. Other protocol errors close
the connection. Finish (`0x43`) and acknowledgment (`0x84`) have zero name,
generation and value. Tokens advance across names. The last possible token
is 35 and must be finish; no more than 32 adds (including rejected adds).
The server may finish earlier.

Wrong lengths are rejected before reading a body. Duplicate/future tokens,
unknown names, invalid discovery, wrong version and unexpected opcodes abort
the connection. The client validates reply operation, token, name and
generation, uses discovered rather than hard-coded generations, and never
retries. A matching stale rejection has a distinct pre-admission error;
missing or malformed replies after a request was sent are not proof of
non-execution. An admitted mutation can precede loss of its reply. EOF,
error or timeout closes the owning session and joins/retires its workers;
state is volatile and no queued work is replayed.

The `serve` mode is **not** a persistent or multi-client server, cluster discovery,
remote supervision, authentication or exactly-once delivery. Numeric
generations restart with a fresh registry and are only valid within the
connection's owner. The client is trusted only for loopback experimentation;
no TLS, cross-host exposure, unsolicited messages or multiplexing. The
server processes requests serially; the official client never pipelines.
The new independent Blood tests exercise both socket roles and two compiled
processes. No Python code was added.

### Host-owned services: two execution policies

The separate `host PORT SESSIONS` / `invoke PORT NAME VALUE ...` modes
exercise a service lifetime independent of an individual connection:

```bash
./build/runtime-demo host 9902 2
# In other terminals, sequentially:
./build/runtime-demo invoke 9902 counter 2 stateless 7 counter 3 stateless 4
# counter: 2; stateless: 7; counter: 5; stateless: 4
./build/runtime-demo invoke 9902 counter 6 stateless 9
# counter: 11; stateless: 9
```

The host owns one registry and one bounded counter mailbox/worker across
1–8 accepted connections (one at a time, no multiplexing). The second
endpoint, `stateless`, has a name reservation but no worker, mailbox or
restart policy; each call returns its input. Both policies share the v1
framing, connection-local correlation and phase validation. In host mode
the second discovery uses selector `3` (instead of `2`), and `0x42` means
invoke: add for `counter`, identity for `stateless`. `0x43`/`0x84` finishes
only that connection. Each session has at most 32 calls, the counter's
local token stream spans the entire host (at most 256 calls), and the host
joins/retires its worker and releases its names before process exit.

The host-wide `VASWEFT_RUNTIME_MS` deadline includes every accept and
exchange (default 120000 ms, as for `serve`); `invoke` defaults to 5000 ms.
The one-second local reply budget remains. The host consumes a connection
slot even on malformed input or early EOF. Transport-only loss does not
roll back a locally completed mutation. If the reply is lost, its outcome
is uncertain to the caller: never retry or replay it automatically. A
failed local exchange fences the worker and stops the entire host rather
than silently restarting or admitting later calls. An incomplete frame
never reaches the mailbox. Generations are registry-local, stable across
this host's connections, and may repeat after process restart; they are
not global identities or credentials. Connection-local tokens do not
provide cross-session deduplication. No durability, cross-host networking,
TLS, general runtime interface or concurrent-client serving is claimed.

This is a concrete comparison of volatile stateful and stateless execution
using the same communication contracts, not a mandatory actor hierarchy.
The original `serve`/`call` mode keeps its original two connection-owned
counters and termination semantics. All three Blood integration lanes and
the independent Python and live OTP gates remain required.

## Four networking experiments

### A. Erlang distribution endpoint

The executable registers with a local EPMD as an unpublished node, accepts protocol-v6 TCP handshakes, checks the cookie challenge, receives `REG_SEND` to `echo`, and replies with `SEND`. It never interprets BEAM code.

Run the automated test first. It creates an isolated EPMD on an ephemeral port and kills only the child processes it starts. It tests two distinct stock OTP peers connected at once, hidden-node ping, nested ETF echo and node-down detection for both. After the interoperability tests, it also terminates its own private EPMD child while a native probe awaits a reply from an independent peer that stays connected. Both the native echo server and the probe must exit with failure.

Manual test in two terminals, using a disposable cookie and loopback only:

```sh
# Terminal 1 (in workspace root)
epmd -daemon
SHUNT_COOKIE=vasweft_local_dev ./build/echo shunt_echo 127.0.0.1
```

```sh
# Terminal 2
SHUNT_TARGET=shunt_echo@127.0.0.1 \
  elixir --name probe@127.0.0.1 --cookie vasweft_local_dev tests/live.exs
```

Or run `iex --name probe@127.0.0.1 --cookie vasweft_local_dev` and evaluate:

```elixir
node = :"shunt_echo@127.0.0.1"
:net_kernel.hidden_connect_node(node)
send({:echo, node}, {:shunt, :echo, self(), %{hello: [1, 2, 3]}})
receive do
  msg -> IO.inspect(msg)
after
  5000 -> IO.puts("timeout")
end
```

Expected: `{:shunt, :echo_reply, %{hello: [1, 2, 3]}}`. The live OTP harness confirms the equivalent nested-payload echo, hidden-node ping and node-down detection. The same connection also exposes a deliberately different application protocol:

```elixir
send({:vasweft_info, node}, :describe)
receive do
  {:vasweft, :native, 1} -> :ok
after
  5000 -> raise "description timeout"
end
```

The native handler receives the bare atom and uses the authenticated control
sender for its reply; it does not need an embedded PID. Both names are wired
by the application at compile time. No `rpc`, `GenServer.call`, remote spawn
or code loading is supported.

### B. Blood initiates a connection

`build/probe` defaults to one request: register its hidden identity, discover
an OTP peer through EPMD, authenticate both sides, send a registered-name echo
request and verify the reply addressed to its synthetic PID. Set
`SHUNT_PROBE_COUNT=2..32` for sequential requests with the same payload on the
same socket. Each request uses a new synthetic PID (id 1 through count, serial
0, same node/creation), so a duplicate or late reply to a previous PID cannot
complete the current exchange. Only one request is outstanding. The entire
registration/lookup/handshake/batch shares one deadline; it is not reset by
traffic or completed exchanges. Any exchange error closes the connection and
registration; there are no automatic retries. No BEAM is involved in the client.

```sh
# Terminal 1: use a disposable local cookie and register an OTP service.
epmd -daemon
elixir --name vasweft_service@127.0.0.1 --cookie vasweft_local_dev -e '
  Process.register(self(), :vasweft_probe)
  IO.puts("ready")
  receive do
    {:shunt, :echo, from, payload} when is_pid(from) ->
      send(from, {:shunt, :echo_reply, payload})
  after
    30000 -> raise "timeout"
  end
  Process.sleep(1000)
'
```

```sh
# Terminal 2: wait for ready before starting the native client.
SHUNT_COOKIE=vasweft_local_dev \
  ./build/probe native_probe vasweft_service vasweft_probe "hello Blood"
```

Expected: `echo: hello Blood`. The manual OTP service above handles only one
request. For repeated requests, use the native `build/echo` endpoint (with the
same local EPMD and disposable cookie):

```sh
SHUNT_COOKIE=vasweft_local_dev SHUNT_PROBE_COUNT=3 \
  ./build/probe native_probe shunt_echo echo "hello Blood"
```

Expected: one authentication line followed by three echo lines. The second
native application protocol can also be queried using the same probe:

```sh
SHUNT_COOKIE=vasweft_local_dev SHUNT_PROBE_MODE=describe SHUNT_PROBE_COUNT=3 \
  ./build/probe native_probe shunt_echo vasweft_info
```

Expected: three `describe: vasweft native 1` lines after authentication. In
this mode omit TEXT; the request is the bare atom `:describe` and the expected
reply is `{:vasweft, :native, 1}`. This is a native application convention;
ordinary OTP mailboxes cannot see the REG_SEND control sender. Default mode
is `echo`. Both modes use one fresh synthetic PID per request and the same
total deadline; neither supports concurrent requests on the socket. For unattended
validation use `tests/live.py`, which checks both one-shot and three-request
Blood-initiated sessions with stock OTP, distinct remote PIDs, duplicate stale
replies and node-down notification. The live suite also checks three description and three echo exchanges with a native acceptor through private EPMD. The client registers an ephemeral listener
with EPMD for creation/lifetime purposes but does not accept incoming connections.
The lookup socket closes after PORT2; the registered lifetime socket stays
open until the batch succeeds or fails. The registered work races the
registration watcher, so observed EOF, reset or unexpected registration data
cancels and joins the unfinished batch. Normal completion cancels and joins
the watcher, without waiting for the total deadline.

### C. Native Blood peer protocol

```sh
# Terminal 1
./build/peer listen 9901
# Terminal 2
./build/peer ping 9901 "hello Vasweft"
```

Expected: `pong: hello Vasweft`. To let the OS choose a free loopback port,
run `./build/peer listen 0` and use the actual port printed by the readiness
line (`ready on loopback:PORT`). `peer ping` still requires a nonzero port.
This path contains no Erlang wire semantics.
The native protocol is intentionally trivial: 4-byte BE length, one-byte
opcode (`1` request, `2` reply), then uninterpreted bytes. Both roles default
to one exchange on one connection. Set `VASWEFT_PEER_COUNT=2..32` on both
roles for an exact-size batch; the client prints one pong per verified reply.

```sh
# Terminal 1
VASWEFT_PEER_COUNT=3 ./build/peer listen 9901
# Terminal 2
VASWEFT_PEER_COUNT=3 ./build/peer ping 9901 "hello Vasweft"
```

`VASWEFT_PEER_MS` sets a single total deadline (50–600000 ms, default
120000 for listen, 5000 for ping), including accept or dial and all exchanges.
The listener exits after the configured count; EOF before that count, invalid
frames or mismatched replies fail rather than continuing. The client sends
only one request at a time. This ordered toy protocol has no request IDs,
unsolicited messages, retry, pipelining, or stale-reply protection. A matching
reply is byte equality, not identity or authentication. Both roles remain
IPv4 loopback-only.

### D. Same code, simulated transport

`blood test` executes Vasweft's actual framing and native responder through the standard library's `std.sim.SimHost`. Tests cover split/coalesced frames, a partition with no delivery followed by healing and a fresh connection, and strict replay of a nonempty jitter tape across two native exchanges. New native
simulator cases cover coalesced batches and full-reply validation. A further simulated TCP test exercises two Shunt requests on one socket and
rejects a stale creation identifier and a reply to the previous synthetic PID. No separate simulation networking stack is maintained.

## Code map

```text
apps/echo  -> packages/shunt -> packages/vasweft -> Blood std.sys.Net
apps/probe ---------^
apps/peer  -----------------> packages/vasweft -> Blood std.sys.Net
apps/runtime-demo ----------> packages/vasweft    | Live / SimHost
apps/runtime-demo ----------> Blood std.tasks / std.sync.Channel
apps/runtime-node ----------> packages/vasweft-runtime -> packages/vasweft
packages/vasweft-runtime/message.blood  versioned native envelope and identities
packages/vasweft-runtime/lib.blood      native connection projection
packages/vasweft-runtime/host.blood     common host, leases and admission
packages/vasweft-runtime/service.blood  protocol-independent typed outcomes
packages/shunt-runtime/lib.blood        optional ETF projection of shared host
packages/shunt/host.blood               reusable EPMD and peer lifetime owner
packages/vasweft-runtime/client.blood   persistent multiplexed client and tickets
packages/vasweft-runtime/mailbox.blood  optional task-backed request completion
packages/vasweft-topology/              optional observation and lifecycle journal
packages/vasweft-durable/               transport-independent local durable stream
packages/vasweft-durable-runtime/       optional durable mailbox and typed receipts
apps/runtime-node/services.blood       direct and stateful application policies
apps/runtime-node/durable_jobs.blood   application-owned durable work claims
apps/runtime-node/durable.blood        durable owner and native/Shunt composition
packages/vasweft/lib.blood    checked cursor, length framing, native protocol
packages/vasweft/sequence.blood  connection-local sequential request lifecycle
packages/vasweft/endpoint.blood  bounded name reservations and generations
packages/shunt/lib.blood   EPMD registration, identity, both handshake roles
packages/shunt/epmd.blood  EPMD lookup and registration watcher
packages/shunt/probe.blood echo and description application protocols
packages/shunt/etf.blood   bounded structural ETF scanner, reply encoders
packages/shunt/dist.blood  registered envelopes, correlated replies, handler service
apps/echo/handler.blood    demo echo/ping and info application layer
apps/echo/main.blood       application composition of reusable Shunt host
apps/peer/main.blood       bounded native TCP client and server batch
apps/probe/main.blood      bounded sequential Erlang-distribution client
apps/runtime-demo/main.blood  local workers and experimental native service adapter
```

The shared Vasweft package includes checked framing, byte access, sequential
request lifecycle and bounded local endpoint reservations; native
socket polymorphism comes from Blood itself. Shunt now has a shareable
`RegisteredHandler` service: `accepts` selects registered names and `respond`
receives borrowed sender/payload bytes for a structurally valid ETF term.
It returns an optional unversioned ETF reply. The adapter validates that
reply, bounds the complete frame, and sends it only to the authenticated
control sender. `apps/echo` wires `echo.handler.Demo` using `provide`. This
is a synchronous application seam, not a mailbox, actor registry, or generic
remote call API. The outbound side also factors its registered-name envelope,
current-PID reply extraction and tick loop into `shunt.dist`; it deals in one
structurally checked unversioned ETF term at a time, not a typed term tree.
`shunt.probe` retains the demo echo and description payload policies. The
connection owner must serialize exchanges, allocate IDs and supply a deadline.
No Erlang types or dependency in `packages/vasweft`.

## Limits / safety

- Legacy peer and Shunt use IPv4 loopback only. The new runtime node accepts explicit bind/connect addresses for controlled development; there is no native authentication or TLS. Do not expose ports to unrelated networks, connect to production clusters, or reuse a real Erlang cookie.
- Four fixed session workers, one owned socket each, no application-level admission queue. Further connections wait in the OS listen backlog. The separate outbound client supports one loopback connection through EPMD; it does not accept connections or share the echo server's workers.
- Each accepted socket has two handshake-stage deadlines (name, then challenge/reply), both `SHUNT_HANDSHAKE_MS` (default 5000). The complete connected-frame read has `SHUNT_RECEIVE_MS` (default 120000); writes use the handshake budget. Both settings accept 50-600000 ms. These are task cancellation deadlines, not a full OTP tick scheduler or hard real-time guarantees. Echo EPMD startup uses the handshake budget separately for the TCP dial and the complete registration exchange. No readiness is announced before a successful registration. The outbound client has one total `SHUNT_PROBE_MS` deadline (default 5000, range 50-600000), covering registration, lookup, handshake, and all responses.
- The echo server keeps one registration watcher alongside its four workers. EOF, I/O failure or unexpected data on the registered EPMD socket fails the scope and cancels and joins the workers before closing the listener and registration. There is no automatic reconnect, heartbeat, or guarantee of prompt detection of a silently partitioned TCP connection. This is a cooperative shutdown, not preemption of arbitrary handler code. The outbound probe races the same watcher against lookup, authentication and the batch under its original total deadline. The first completed result wins; this is not an atomic guarantee against remote registration loss concurrent with successful completion. Cancellation checks guard phase and reply-frame progress once native cancellation is observed. The owner closes the listener and registration after joining both arms. The one-shot lookup socket closes before the peer dial.
- A node name can be reserved by only one pending or active session. Duplicate connections are closed without replacing the earlier session. Reservations are released on failure, EOF, or timeout. A fresh attempt may need to retry until closure has been observed. No full OTP simultaneous-connect/alive negotiation. A local unauthenticated peer can temporarily reserve a name or occupy a slot.
- The independent native peer has one connection, one configured batch of 1–32 ordered exchanges, and a total deadline across the accept/dial and batch. It does not authenticate clients or correlate replies with independent request IDs. Both endpoints must be configured for the same count.
- 1 MiB frame limit, 64-level ETF nesting and bounded aggregate arity. Each structural ETF scan also allows at most 65,536 term dispatches in total, including the root, nested containers, every map key/value and list tail. A binary or string is one dispatch regardless of byte length; embedded node-name atoms inside PID/ref/port leaf terms are bounded fields rather than separate dispatches. The complete message term includes its application wrapper. Each scan gets a fresh budget; unknown destinations and unrelated reply PIDs retain their ignore policy. Exceeding the budget fails the handled exchange/session, not unrelated peers. No application-level outbound queue. These are local subset limits, not an OTP protocol rule or a production security audit.
- ETF is a structural scanner with raw payload preservation, not a complete typed term model or canonicalizing encoder. UTF-8 atoms are length-bounded but not fully semantically validated. Unsupported fun/compressed/record/cache terms are rejected on the echo path. Mandatory flags are advertised to attempt modern OTP negotiation despite this subset; full compatibility is not claimed.
- The outbound client accepts a matching `SEND` reply for the current synthetic PID and expected application payload (exact binary for echo, fixed description tuple for describe). At most 32 sequential requests per connection; no pipelining, mailbox, arbitrary remote calls, or remote process creation. Wrong-PID and unrelated control traffic is ignored; a malformed or wrong-payload reply to the current PID aborts the batch. The deadline cannot be extended by ticks, unrelated messages, or a successful earlier exchange. PID correlation is not cryptographic authentication of an application response.
- The demo handles named echo/ping and `vasweft_info`; unknown destination/control operations are ignored. Modern control PIDs for handled names must identify the authenticated node and creation; the echo-specific embedded reply PID must exactly match the sender. Handlers run synchronously on a session worker and are not separately deadline-bounded; long/blocking application code can occupy that slot. The service contract does not bound arbitrary handler allocations or confer an independent security sandbox. No actual Erlang processes, links, monitors, aliases, remote spawn, fragments, atom caches, or Erlang supervision are provided. Node-down detection in the live test is performed by stock OTP when the socket closes.
- The runtime demo has an in-process scripted one-restart mode, a finite local request mode and a one-connection loopback remote request mode, and a bounded sequential multi-connection host with stateful and stateless endpoints. It does not recover from traps, OS process loss or arbitrary user-code failure; remote sessions do not restart workers. Host state is volatile and only survives between connections of the same process. It does not promise delivery after disconnect or persistence. Blood ownership checking is pre-alpha.
- MD5 is used only because Erlang distribution requires it; it is not a modern security protocol. `std.Redacted` avoids accidental logging; no memory-zeroization promise.

## References

- [Blood](https://blood-lang.org) and its [source](https://github.com/anomalyco/blood)
- [Erlang distribution protocol](https://www.erlang.org/doc/apps/erts/erl_dist_protocol.html)
- [External Term Format](https://www.erlang.org/doc/apps/erts/erl_ext_dist.html)

## Project status

Built with [Blood](https://blood-lang.org). Vasweft is an unofficial community
project, not affiliated with Anomaly or the Erlang/OTP project. Licensed under
[MIT](LICENSE).
