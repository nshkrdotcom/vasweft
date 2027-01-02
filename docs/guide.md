# Vasweft 🩸

<img src="../assets/vasweft-icon.svg" alt="Vasweft blood-drop and weft mark" width="96" align="right">

> A native Blood experiment in distributed runtime composition and Erlang interoperability.

**Early pre-alpha.** Blood has no backward compatibility before 1.0, its
ownership checker has known gaps, and its crypto and TLS implementations are
unaudited. Vasweft is experimental and not for production. Use loopback by default; explicit private-interface addresses are for controlled development only. The native runtime protocol has no authentication or encryption.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](../LICENSE)
[![Blood](https://img.shields.io/badge/written_in-Blood-ff1739?style=flat-square)](https://blood-lang.org)

Built with [Blood](https://blood-lang.org). An unofficial community experiment,
not affiliated with or endorsed by Anomaly. [Project artwork](../assets/README.md).

Vasweft is a Blood-native runtime construction framework. Application code
selects execution, communication, identity, lifetime and remote exposure
through ordinary packages, typed values, effects and layers. No actor engine,
networking, supervision or persistence is required for every application.

## Architecture

![Implemented composition and package boundaries](../assets/vasweft-architecture.svg)

| Package | Host capabilities | Responsibility |
|---|---|---|
| `vasweft_identity` | None | Named owner-local registry, generations, revisions, exact reference values and canonical encoding |
| `vasweft_execution` | Scheduler | Bounded replacement policy over joined typed incarnations |
| `vasweft` | Net | Bounded byte-stream framing and deadline-aware I/O |
| `vasweft_service` | Scheduler | Application-selected owner identity, typed binding ownership, admission, remote outcomes and optional catalog observation; no Net or Random |
| `vasweft_rpc` | Net, Scheduler | Native wire envelopes, TCP connection ownership, concurrent sessions and correlation |
| `vasweft_topology` | Scheduler | Typed locators, stamped observations, selection, event journal and scoped observation; no Net, Random or RPC |
| `vasweft_topology_rpc` | Net, Scheduler | Optional TCP observation adapter, explicit refresh and continuous watches |
| `shunt` | Net, Random | EPMD, cookie authentication, ETF and supported Erlang distribution |
| `shunt_runtime` | Net, Random, Scheduler | Optional Shunt projection of the same remote service |
| `pulse` (vendored upstream) | Scheduler | Optional typed actors, bounded delivery and dedicated/pooled execution |

The local example uses only `typed_worker`, Pulse and `vasweft_execution`
plus application Stdio. Direct execution does not import Pulse. Federated
execution uses exactly the same `typed_worker` source as the local example.
The pooled example selects the same typed worker and Pulse without the
replacement-policy package. The topology example selects the optional TCP observation adapter and has no Shunt dependency.
Shunt and the worker projection depend on the common service contract, not
native RPC. Only the actual network adapters select transport.

## Build and acceptance

Pin Blood 0.0.30 (Linux #b47e811c, Windows #29ac5249, store #0a10e4f8).
From the workspace root, with Clang and the installed toolchain:

```sh
bash scripts/build.sh
bash scripts/test-fixture.sh native
bash scripts/test-fixture.sh shunt
bash scripts/test-fixture.sh cluster
python3 -u tests/wire.py
python3 -u tests/live.py
```

The live lane requires real EPMD and stock OTP/Elixir. Exit 77 is unavailable,
not a pass. The native fixtures use Blood's process APIs and independently
running binaries. Wire tests encode packets independently of production codecs.
Root tests include deterministic and native execution contracts. External
binary tests disable cached verdicts. Respect Blood's automatic compiler worker
policy; `BLOOD_THREADS` controls a different runtime limit. Use explicit
platform results rather than inferring Windows behavior from Linux.

## Independent reference compositions

### Direct service

```sh
./build/stateless-service analysis 127.0.0.1:19001
./build/native-call call client analysis 127.0.0.1:19001 analyze abc
# ok bytes=3 sum=294 zeros=0
```

The server registers `echo` and `analyze`, and evaluates both directly. There
is no actor, supervisor, topology, Shunt or durability dependency. Catalog
observation is disabled. Its ordinary
`stateless_service.summarize` computation has no remote effects.

### Local supervised typed worker

```sh
./build/local-worker
# typed worker replaced; sibling retained state
```

`apps/typed-worker` defines application `Operation`, linear `Command`, typed
`Result`, state and handler. A `Tell` carries no reply. A request carries a
linear `pulse.Reply<Result>`. Pulse provides scoped actor execution and bounded
`try_send`; rejected messages are reclaimed explicitly. The small local
`pulse.Ref.try_ask` extension reuses Pulse's existing reply slot and wait, with
immediate admission rather than waiting for capacity. `typed_worker.request`
distinguishes Busy, Closed and Cancelled before admission from Deadline or
Interrupted uncertainty after admission. A caller timeout
is not worker cancellation. The native and deterministic tests establish queue
saturation, old-reference rejection, failure observation, fresh replacement and
surviving sibling state. `vasweft_execution.supervise` chooses bounded replacement
only after the previous incarnation has joined. Its policy is independent of
message types and transport. Typed failure here is deliberate application failure,
not containment of a native process-fatal trap.

### Pooled typed workers

```sh
./build/pooled-worker
# pooled workers: replacement fresh; siblings retained state
```

The same `typed_worker.handle` (with selected terminal reporting) executes three independent stateful entities
through an upstream Pulse pool of two workers. Replacing one entity starts
with fresh state and fences its old reference; the other entities keep their
state. This composition needs only Scheduler and application Stdio. It selects
neither remote services nor a mandatory supervision policy.

### Independent package consumption

[`examples/dispatch`](../examples/dispatch/README.md) is a separate workspace
recipe for a bounded batch-processing worker. It uses only the public Pulse
and `vasweft_execution` APIs, no Vasweft application code. It distinguishes
application rejection from admission rejection, selects one fresh replacement
on exhausted budget, and never replays work. The build lane constructs and
runs this consumer from a fresh source workspace, with Scheduler and application
Stdio only. See the recipe for Blood 0.0.30's local path dependency constraints.

[`examples/bindings`](../examples/bindings/README.md) is an independent, network-
and actor-free consumer of `vasweft_identity` and `vasweft_service`. It uses
one application-defined binding enum for a direct constant and a mutable
resource, with typed admission, atomic current-name selection, scoped registration and exact replacement.
The recipe also shows how to consume these libraries as revision-pinned
Git subdirectory packages. The local Git fetch path has been exercised;
remote repository access is still dependent on the consumer's credentials.

[`examples/observation`](../examples/observation/README.md) selects only identity
and topology, with Scheduler and application Stdio. Local registry snapshots
are observed through application-defined typed locators. A finite driver
waits for retargeting; a stale or foreign observation cannot restore a route.
Neither native RPC nor the service host is a dependency.
[`examples/remote`](../examples/remote/README.md) shows the direct TCP service
consumed as four revision-pinned Git subdirectory packages, with no topology
or actor dependency. The recipe reuses the existing service source.

### Federated typed worker

With a disposable local cookie and an already running local EPMD:

```sh
SHUNT_COOKIE=development-only ./build/federated-worker federated 127.0.0.1:19002 worker 127.0.0.1
./build/native-call call client federated 127.0.0.1:19002 ledger 'put key value'
./build/native-call call client federated 127.0.0.1:19002 ledger 'get key'
```

The `worker_projection` application library translates bytes into the same typed
operations used by the local app. It retains a typed worker reference without
choosing an execution engine, spawning a task, requiring a direct-service
handler or knowing any other host binding variant. Federation chooses a single
Pulse pool with two workers and two independent states (`ledger` and `staging`),
registered before either listener announces readiness. Native TCP and Shunt
resolve the same exact references and reach the same corresponding state.
The ledger accepts `put KEY ` followed by up to 4096 opaque bytes; only the
command and key are text. `get KEY` returns the stored bytes without UTF-8
conversion. Typed local operations own `std.bytes.Bytes` values directly.
`native-call` still takes text arguments; its diagnostic output writes the
status prefix, raw result bytes and a newline, not a binary framing format.
Each selected listener owns its own socket and Shunt owns its own EPMD
registration. A shared one-shot start flag enables request processing only
after both selected listener setups succeed; a failed selected setup closes
all acquired descriptors without announcing readiness. EPMD loss joins Shunt
sessions and closes its listener and registration, leaving native RPC and the
pool alive. Omitting the final `ALIVE HOST` arguments selects native-only
operation without reading Shunt configuration or contacting EPMD. This is
runtime selection within the example; it does not remove Shunt from this
binary's manifest. The independent typed bindings and local worker examples
remain free of that dependency. This federation uses no automatic worker
replacement or catalog observation. An application-local state-release flag
selects replacement only when the owner requests it.
The cluster instead chooses a dedicated, supervised worker alongside its
own heterogeneous direct bindings. `tests/live_federated.exs` and
`FederatedRuntime` in the independent wire suite verify cross-protocol state
sharing, sibling isolation and exact fencing.

For an owner-controlled foreground host, select a bounded drain observation
in milliseconds and keep its stdin open:

```sh
SHUNT_COOKIE=development-only ./build/federated-worker --control 50 federated 127.0.0.1:19002 worker 127.0.0.1
# Or select only native TCP:
./build/federated-worker --control 50 federated 127.0.0.1:19002
```

The local owner can issue `status`, `quiesce` (prints `quiescing`, then
`drained` or `drain-pending`), `stop-shunt`, `stop-native`, and `stop`.
`retire-ledger`, `retire-staging`, `replace-ledger` and `replace-staging`
select a single pooled resource without restarting either projection or the
other resource. The owner first retires the exact lease, then closes the
old mailbox; Pulse handles already queued messages. A bounded observation
of the pool's state-release hook returns `COMMAND:pending` or `COMMAND:done`.
A pending slot remains absent; a later owner-selected command can observe
its release and install fresh state. The replacement never receives old
messages or values; old exact references remain stale. Repeated retirement
is idempotent. Each slot retains at most one worker-state lifetime before
starting another. `done` reports state release (and registration of fresh
state for replacement), not completion of every retained admission callback,
remote receipt, or entire pool join. Quiescence permanently refuses further
worker changes (`workers-closed`). A replacement selected after a previous
successful replacement intentionally replaces that new generation again;
these local commands are not retry-safe remote management operations.
`status` prints one bounded local snapshot, for example
`native:running shunt:registration-lost native-ended:2 native-last:read-protocol`.
Projection termination status is retained after owned cleanup, including
registration loss rather than explicit stop; repeated stops do not overwrite it.
Native session count saturates and the last observed retirement reason replaces
the previous one. There is no event history, peer payload, remote health proof
or authenticated identity in this snapshot. The owner still selects what to
do; it does not automatically exit while awaiting stdin. Quiescence cuts
admission for both projections but leaves their sessions available for
explicit rejection and existing replies. Stopping just one projection
cancels and joins its listener/session scope, closes its descriptors, and
acknowledges `shunt-stopped` or `native-stopped` only after that cleanup;
the sibling can keep using the same pooled states and exact references.
Stopping an already absent projection is idempotent. No automatic restart.
`stop` or EOF closes admission, requests both projection stops and exits after
joining the remaining application scopes; final `stopped` follows pool
teardown. This operator-driven local pipe is not a remote admin endpoint;
its trusted owner selects when to stop. It does not guarantee preemption of
arbitrary application cleanup or remote delivery of admitted replies.

For unattended operation requiring both projections, select the explicit
application policy (not combinable with `--control`):

```sh
SHUNT_COOKIE=development-only ./build/federated-worker --require-shunt federated 127.0.0.1:19002 worker 127.0.0.1
```

Both must be configured. After selected startup, termination of either
required projection closes shared admission, requests sibling cancellation,
joins the selected application scopes and exits with failure. The default
native-primary mode continues serving native RPC after Shunt registration
loss. Neither policy restarts a projection or replays an invocation. A
required-projection failure may interrupt admitted work; no rollback or
remote reply guarantee follows from the joined local exit.

### Owner-selected quiescence

`Node.quiesce()` is irreversible for that owner lifetime. Under the same
registry mutex as registration and admission, it closes the gate, withdraws
all current entries and preserves the usual per-retirement revision increments.
It releases the detached registry ownership outside the lock. Existing leases
must still be consumed (their retire operation is now false). A callback that
was admitted before the cutoff retains its exact binding and generation/global
permits through cleanup; a new same-owner admission is rejected with `Closed`.
The first transition returns true; subsequent calls return false. A new owner
requires a new incarnation identity.

`Node.await_drained(wait_ms)` is an application-local bounded observation
(1–10000 ms), returning `Ok(true)` only after the quiescence withdrawal and
admitted callback cleanup finish, `Ok(false)` while pending, or a typed rejection
for invalid or cancelled observation. It does not cancel a callback, wait for
independent lease-owner cleanup, join workers/listeners, or establish delivery of
network replies. The initiating quiesce call itself releases detached bindings
synchronously, so arbitrary binding cleanup is not made time-bounded. Keep
binding release outside the registry lock and do not await a drain from an
operation whose own completion is required by that drain. No network, actor,
clock service or new package is needed to select this local policy.

### Optional topology example

```sh
./build/cluster-example host alpha 127.0.0.1:19003
./build/cluster-example host beta 127.0.0.1:19004 alpha 127.0.0.1:19003
./build/cluster-example host gamma 127.0.0.1:19005 alpha 127.0.0.1:19003 beta 127.0.0.1:19004
./build/native-call call caller gamma 127.0.0.1:19005 job 'one abc'
./build/native-call call caller beta 127.0.0.1:19004 ledger 'get one'
./build/cluster-example route caller analyze abc alpha 127.0.0.1:19003
```

`host-services NAME ADDRESS echo,analyze` selects a subset. The loopback-only
`host-managed NAME ADDRESS ledger,echo` selects bounded replacement with
`vasweft_execution.supervise` and explicit replacement and retirement commands.
For selected local process control, `host-drain NAME ADDRESS ledger,wait,echo 50`
uses IPv4 loopback and a 50 ms drain-observation budget (1–10000 ms supported).
The owning stdin pipe accepts `quiesce` and `stop` as separate lines. Quiescence
atomically withdraws all registrations and rejects new admission and replacement;
existing catalog observers and connections can still observe withdrawal and
receive outstanding results. The host prints `quiescing`, then `drained` or
`drain-pending`. A later `quiesce` observes again without reopening or mutating
revision. `stop` or stdin EOF requests scoped cancellation and teardown;
`stopped` is emitted after the owning host returns and its scopes and resources
are joined. Drain does not promise reply delivery or forcibly terminate arbitrary
callbacks; the local owner selects when to stop. No remote shutdown service or
authentication claim is added. Keep the control pipe under the owner's authority.

For a larger binary workload, select distinct roles on the same three nodes
(use free loopback ports and keep the three hosts running):

```sh
./build/cluster-example host-services alpha 127.0.0.1:19003 analyze
./build/cluster-example host-services beta 127.0.0.1:19004 ledger
./build/cluster-example host-services gamma 127.0.0.1:19005 route alpha 127.0.0.1:19003 beta 127.0.0.1:19004
./build/cluster-example process caller gamma 127.0.0.1:19005 sample < input.bin
./build/native-call call caller beta 127.0.0.1:19004 ledger 'get sample'
```

`process` reads raw stdin using `Stdio.read_in_max`, with at most four
32 KiB input chunks per batch. The gateway forwards opaque bytes after the
service-name prefix, using its existing observed sessions. The client resolves
one exact gateway endpoint, consumes indexed results into byte-count, byte-sum
and zero-count totals, and prints cumulative `processed` summaries before
reading another batch. The final partial batch is accepted. Only after EOF
and successful analysis does it issue one ledger put; `ok` requires the
confirmed `stored` response. No automatic replay, per-chunk ledger growth,
whole-input buffering, or new stream protocol. The application selects a
60-second RPC deadline including connection setup and all batches; blocking
stdin is not itself timed, so use finite redirected input or a progressing
producer. Earlier progress is not a claim of final storage. This is bounded
unary chunk composition, not a bidirectional streaming API or a transactional
pipeline. Each gateway route uses the application's current freshness policy;
there is no promise of a single downstream snapshot across the entire input.

For process isolation of the analyzer, select the existing workload's worker
and ledger together in an application-owned host, with a separate gateway:

```sh
./build/cluster-example host-isolated alpha 127.0.0.1:19003
./build/cluster-example host-services gamma 127.0.0.1:19005 route alpha 127.0.0.1:19003
./build/cluster-example process caller gamma 127.0.0.1:19005 sample < input.bin
./build/native-call call caller alpha 127.0.0.1:19003 ledger 'get sample'
```

The owner starts the same executable as a loopback-only analyzer child, at an
OS-assigned port. A local stderr line `analyzer:PID PORT` announces child
readiness and its configured locator, not a completed topology observation.
The public `analyze` binding forwards through the existing observer-owned
session and exact child endpoint; the owner retains its own ledger and echo
bindings. On an abnormal child exit the application may select **one** fresh
process after reaping the old one. The topology configuration is withdrawn and
established again; old child references cannot redirect to the replacement.
The owner's own service references remain stable. A call encountering the
transition can fail or be uncertain; the owner never replays uncertain calls.
Normal exit, startup or wait failure, and cancellation do not select a
replacement. Quiescence closes the owner's admission as before; the policy
does not start a replacement after observing withdrawal. Use the owner's
existing stdin `stop` (or EOF) to join and reclaim the child before `stopped`.
This is a selected process lifetime, not a general OS supervisor, hard-crash
cleanup promise, security sandbox, or remote management service.

For a local producer, the gateway can instead select a Unix-domain socket
using Blood's `Unix.listen_with_mode`, with no TCP listener on that gateway.
Keep alpha and beta running as above. In a shell that owns a fresh, private
socket directory, start the gateway and run the producer:

```sh
route_dir=$(mktemp -d /tmp/vasweft-local.XXXXXXXX)
./build/cluster-example host-services gamma "unix:$route_dir/gateway.sock" route alpha 127.0.0.1:19003 beta 127.0.0.1:19004 &
gateway=$!
# Wait for ready:unix:... before running the producer.
./build/cluster-example process caller gamma "unix:$route_dir/gateway.sock" sample < input.bin
# Stop the gateway, then clean up the owner-selected directory.
kill "$gateway"
wait "$gateway" || true
rm -f -- "$route_dir/gateway.sock"
rmdir -- "$route_dir"
```

The local socket is created with mode 0600; use a directory accessible only to
the application owner. The listener refuses an occupied pathname; the owner
is responsible for removing the socket file after stopping the process.
`process` uses `Unix.connect` and the existing consuming `connect_on` with
its original deadline; the gateway uses the same `serve` and session lanes.
All downstream locators remain TCP. The mode is available for `host` and
`host-services` on Blood's Linux/macOS Unix layer (Linux qualified here);
native Windows retains TCP because that layer does not support Unix sockets.
This is local filesystem-mediated access, not TLS, remote caller authentication,
or an authenticated logical identity. No generic transport interface was added.

For independently paced transient events, explicitly select both feed endpoints
on one host (ordinary TCP on both platforms):

```sh
./build/cluster-example host-services feed 127.0.0.1:19006 feed-offer,feed-next
# In separate client shells; the pull can precede the offer.
./build/native-call call consumer feed 127.0.0.1:19006 feed-next ''
./build/native-call call producer feed 127.0.0.1:19006 feed-offer event
```

The application owns one Blood bounded `Channel<Bytes>` only when selected.
Producer and consumer bindings retain independent `Sink` and `Receiver` handles;
each endpoint admits at most four concurrent calls. Offers accept 1–4096 opaque
bytes, return `queued` only on enqueue, and refuse a full 16-item backlog with
`feed full`. An empty-payload pull removes one item or waits up to one second
within its original call deadline (`feed empty` on an ordinary empty timeout).
Use separate producer and consumer sessions, and pace offers from confirmed
outcomes. Competing consumers take items, not broadcast copies. A successful
enqueue is not confirmation of processing; loss of an enqueue/dequeue reply
is uncertain and must not be replayed automatically. Owner shutdown releases
unconsumed items; there is no durability, acknowledgement/redelivery protocol,
or delivery promise. Existing unary RPC suffices; no wire streaming layer.

The topology application enables the catalog service; `watch` and `discover`
select `vasweft_topology_rpc` to observe configured TCP peers.
The same generic observation state, journal, selection and driver are usable
with local or other application-defined locators. The adapter owns TCP
connection classification, catalog watches and retry policy. A host may select
`Sessions` to publish its continuous observer's existing multiplexed sessions
after accepted catalog observation. Calls share those sessions; no second pool
or heartbeat is started. Exact route calls still fence the selected incarnation
and generation. When a retained session proves a call was unsent (`Closed`),
one fresh direct exchange may attempt the same endpoint within the original
deadline. Named forwarding can repeat read-only resolution on a fresh stream
only against the same claimed incarnation while recovering a closed session.
Uncertain invocations are never replayed. Unavailable publications select the
existing one-shot path; the observer owns reconnect and withdrawal. Join the
observer and callers before closing `Sessions`.
`Topology.issue`/`apply` fence attempts to their originating owner,
configuration epoch and issuance order. `with_driver` and `drive_slot` scope
one driver and one active callback per slot; retarget cancels and joins before
replacement. Finite callbacks wait for new configuration instead of polling.
Topology is not a membership authority: unreachable is not retired; missing,
ambiguous and incomplete observations remain distinct. A lower revision or
different entry set at the same revision and incarnation is an invalid catalog,
not a new confirmation. The last good snapshot stays available for diagnostics
but contributes no routes. `Topology.apply` reports accepted, ignored or
invalid-catalog updates, so a continuous provider can retire a contradicted
stream and reconnect with backoff. Enumeration order alone is not a change.

Selection explicitly chooses `Freshness.AnyAge` or `Freshness.Within {
now_ns, max_age_ns }` against the caller's monotonic clock. A finite policy
excludes missing, future or too-old confirmations. Unique selection requires
all configured observations to qualify, even peers not advertising the requested
service; candidate enumeration may return a partial set. The age predicate
never mutates state or generates journal events, and cannot guarantee that a
peer remains reachable after selection. The cluster selects 3 seconds (its
watch-operation budget); finite local observers may select their own policy
without acquiring clock or networking capabilities. Journal gaps require a
new coherent baseline. The cluster tests establish real process lifetimes,
correlation, stale fencing and observer behavior. The example uses the shared
worker adapter; there is no separate byte mailbox implementation.

## Public runtime contracts

`Node<B>` holds an application-selected `Binding` type, which supplies retain
and release. Registration returns a linear owner lease and installs the exact
binding atomically. `Node.admit<B,T>` retains the selected binding under the
registry lock, then runs an application-selected typed callback outside that
lock under a scoped admission permit. Retain must be nonblocking and must not
reenter the node; release runs outside the lock. Retirement fences future
admission, but the old resource remains owned until admitted callbacks end.
Cancellation observed before binding selection rejects admission as Cancelled;
cancellation after selection is not rollback. The retained binding and execution
permit are released when the admitted callback unwinds.
Registration additionally selects `Admission.Global` (the default, no extra
permit object) or `Admission.Bounded(n)` (1 through the node's execution
limit). Both exact and named admission acquire the same nonblocking
per-generation permit under the registry lock, in addition to the global
permit. Saturation returns Busy before callback entry; no waiting, fairness,
or reservation of sibling capacity is promised. Retirement drops the registry's
share, not the admitted callback's share; replacement receives a fresh limit.
Permit release follows retained-binding cleanup, including cancellation unwind. For owner-local logical
selection, `Node.admit_named<B,T>` atomically selects the current registration,
retains its binding, and lends the callback the selected exact reference.
It returns Missing for an absent current name (if a permit was available),
whereas an obsolete exact reference is Stale. Neither form automatically
retries or follows a replacement after selection.
`Node.with_registration` is the scoped alternative to an explicitly owned
lease: register, invoke the callback with an exact reference, then retire
the registration on scope exit. Return callback failures as values; use
`register` and `EndpointLease.retire` for explicit failure propagation or
custom lifetime ownership. The reference types and canonical codec are in
`vasweft_identity.reference`; equality compares all exact identity fields.
`node` takes an application-selected `Identity`; its identity cannot be
changed after construction. The caller must not reuse an incarnation for the
same owner name across distinct lifetimes whose references could coexist.
Networked reference applications draw 16 fresh bytes from `std.sys.Random`
and use the pure `vasweft_identity.reference.identity_from_entropy` helper.
A local application may choose a distinct deterministic identity instead.
The helper validates the name and byte length, not the quality or uniqueness
of the entropy. Service admission itself requires no Random effect.
Admission does not itself promise acceptance by a worker. A heterogeneous host uses its own linear enum of
binding choices. `Remote` is a shareable effect service consumed by TCP and Shunt;
it does not select an execution engine. `Catalog` is a separate effect selected
by native RPC listeners. `Catalog.Disabled` explicitly rejects observation;
`Node` with zero watchers allocates no revision notification flags. Shunt
requires only `Remote`. `Node.invoke` is the optional byte
projection built on typed admission. Both native TCP and Shunt use
`resolve_remote` and `invoke_remote` to validate the requested name, exact
owner, nonzero generation, request length and response length, including
custom `Remote` layers that do not use `Node`. A completed oversized response
is uncertain, not rejected before admission. The layer still owns atomic
binding admission; the shared boundary applies the remaining work budget to
resolution and invocation. `Remote.invoke` receives the local `Deadline` and
must preserve it when forwarding or waiting for an application worker. A custom
layer must keep identity reads nonblocking and check the remaining budget at its
admission boundary. Native listeners select `Limits.work_ms` as an ingress cap;
Shunt callers provide `shunt_runtime.Projection(work_ms)` independently. A
stock OTP request has no caller-duration field, so Shunt starts its own local
work deadline at projection receipt. The worker projection independently caps
reply waiting and uses only time remaining at mailbox submission. These are
cooperative task deadlines, not preemption of arbitrary application code or
rollback of admitted work.
Remote projections encode outcomes; typed local computation never constructs one.

Native protocol v2 uses a four-byte bounded length frame, `VW` version 2,
128-bit process incarnations and 1--128 byte ASCII names. Requests have strictly
increasing nonzero connection-local IDs (gaps are permitted) and calls target
exact generations. Resolve (3), Call (4), Catalog (7) and Watch (9) bodies use:
`VW`, version 2, opcode, u64 ID, 16-byte incarnation, u64 generation, u64
remaining milliseconds, u16 name length, name, and operation-specific bytes
(all integer fields big-endian). Duration is positive and at most
`i64.MAX / 1_000_000`; invalid durations reject the connection. Status 6 is
Deadline, proving rejection before application admission (or expiry of a
read-only control). Status 5 Unknown still represents uncertainty after
possible admission. Native v1 hello is rejected, with no fallback. The opaque
exact-reference codec (`VW` version 1, kind 6) and Shunt/OTP envelope remain
unchanged.
Payloads are at most 64 KiB. When enabled, catalog revisions and separate
bounded watches identify registration changes. Disabled observation is a
rejection, not an empty catalog. `Session.catalog`, `Session.watch` and
`Session.resolve_endpoint` return typed results: an unavailable reply is not
remote rejection or saturation. Malformed catalog/watch payloads have an
explicit InvalidReply cause. The TCP observation adapter distinguishes catalog
refusal, unavailable stream and invalid catalog without treating any as empty.
For a one-shot catalog, consuming `Connection.catalog` uses the same decoder
and the direct exchange path, returning the claimed owner and snapshot without
starting a multiplexed pump. `Directory.refresh` shares the caller's Deadline
among bounded parallel observations; the cluster CLI route spends its existing
5s budget across discovery (capped at 3s from the same start) and invocation.
No fresh invocation budget or rediscovery on failure. A
continuous observer does not publish a new failure observation when its own
cancellation has already been observed. Initial catalog success does not reset
retry delay: a valid watch response after the selected stable interval does.
Valid unchanged replies refresh `View.confirmed_at_ns` (local monotonic time)
without catalog or journal changes when the confirmed entry set is consistent. It is last confirmation, not membership
or a wall-clock timestamp; retargeting clears it and unreachability retains it.
Session clients can select independent asynchronous exact calls with
`Session.submit(Call { endpoint, payload }, until)`, which returns a linear
`Ticket` or typed `Rejection` before transmission. `Ticket.wait` or `abandon`
consumes each one. `Ticket.wait` returns the same `Outcome` as `Session.invoke`:
writer-proven expiry or retirement before transmission is
`RejectedBeforeAdmission { cause: Deadline/Closed }`; uncertainty after possible
transmission or while proof is absent remains `Uncertain { cause: Deadline/Interrupted }`.
A received `Unknown` maps to `Uncertain { cause: Remote }`. Raw operation,
correlation ID and wire-response access are private to the client. Grouped
`Session.invoke_arrivals(calls, until, consume)` consumes an owned vector of
exact `Call` values and calls the consumer with each typed `Arrival` as soon as
it is available, using the original input index. The caller's task runs the
consumer outside the session lock; there is no collector task or accumulated
reply vector. It returns the number delivered. Return `false` from the consumer
to stop delivery; remaining operations may still execute and retain correlation.
If collection reaches the original deadline or is interrupted, unresolved
indices receive conservative `Uncertain` outcomes unless delivery stops early.
Time spent consuming does not renew the submission deadline. A group rejected
before enqueue sends nothing and calls no consumer. Exact reference, payload
and deadline checks are shared by direct, individual and grouped paths. No
synthetic wire response represents a local failure.
`Session.resolve_endpoints` internally correlates replies and returns exact
references in input order only when every resolution succeeds. The sole writer marks each pending ID
started under the admission lock before its first possible write. A reply
to an unstarted reservation is a protocol violation, even with the correct
ID and generation. Started does not prove any bytes actually left the
host: interruption after that boundary is conservatively uncertain. This
is a correlation fence, not authentication.
A caller may time out before proof of nontransmission and must then treat the
result as uncertain. Abandoning or timing out a ticket does not cancel remote
work or free its slot until reply, writer-proven nontransmission or retirement. Observed native cancellation before enqueue rejects with
`Cancelled` without consuming a correlation ID or sending a frame (including
typed `submit` and typed groups). Cancellation racing actual admission is not rollback.
`scope_cancelled` is not implemented by the pinned BIR VM; these cancellation
guards are qualified on the native engine.
Arrival order is not operation order. The client validates millisecond budgets
before converting to signed nanoseconds. Default
limits: 16 connection owners, 8 active call slots per connection, 32 global execution
permits, 32 pending requests, 8 watchers when selected, 30 s server idle and
independent 10 s server work and frame-write budgets. Per connection, short
Resolve/Catalog controls have a bounded 32-frame lane and their own worker;
watch has a separate one-frame lane and worker. A single idle call receiver
forks scoped application tasks only for actual queued calls; each task returns
its slot after handler cleanup and reply admission and is joined before reuse.
The fixed cluster composition sizes its observation slots to the configured
peers (at least one registry slot), not the protocol maximum. Blood 0.0.29
native tasks have a separate finite carrier-thread ceiling, affected by host
PID limits; runnable width alone does not describe blocked task occupancy.
Configured maxima are bounds, not guaranteed simultaneous capacity on every
host or for arbitrary nesting in handlers. Cluster hosts report actual carrier
limit, runnable width and peer count on stderr for failure diagnosis.
The default 32-frame output
queue never blocks reply producers: a full queue retires the whole connection,
including its admitted tasks, instead of silently dropping a correlated reply.
Queued bytes are bounded by frame count times the maximum encoded packet, plus
active producers/writer and OS socket buffers. A transient full output queue
can shed a healthy peer; this is a selected fail-closed overload policy.
The `stateless-service` example accepts optional connection-count, output-frame
count and write-millisecond arguments for controlled pressure experiments. Client `HealthLimits` independently selects
30 s complete-frame read, 10 s complete-frame write and 30 s oldest unresolved
reservation by default. The latter includes local queue residence and abandoned
tickets even if other replies arrive. Any limit retires the entire session:
no ID recycling, retry or silent loss. A healthy but idle client also retires
when its read deadline expires; there is no heartbeat. The native-call tool
selects these limits with `VASWEFT_RPC_READ_MS`, `VASWEFT_RPC_WRITE_MS` and
`VASWEFT_RPC_IN_FLIGHT_MS` (positive milliseconds). These are cooperative
native cancellation policies, independent of the per-operation deadline.
The caller owns listeners and leases and joins their scopes. For ordinary client
composition, `connect` returns a linear `Connection`, which owns the
handshaken socket but no pending-request state. `Peer.connect` offers the same
linear owner as a typed result, distinguishing invalid configuration, wrong
peer identity (`Stale`), observed cancellation, deadline, invalid reply, and unavailable transport.
Topology and both exchange modes use this boundary. Applications that already
own a connected blocking byte stream from the current `Net` layer can consume
it with `client.connect_on(move fd, local, expected, until, capacity, health)`.
The caller supplies the original deadline, including any route setup it has
performed; configuration, cancellation, expiry and handshake failure close
that stream. It is not a TLS stream adapter. On ingress, `serve(listener,
policy, limits)` borrows the listener and consumes accepted sockets through
`serve_connection(move fd, policy, limits)`; the latter also accepts an
application-owned connected blocking stream and closes it on every exit.
`serve_connection` reports a typed local `SessionEnd` after owned cleanup
(handshake/read/write fault, output saturation, cancellation or internal
failure); invalid configuration fails before I/O. The first locally observed
cause wins before consequent cancellation, not a claim about remote failure
order or application execution. `serve` joins its acceptors and reports an
uncancelled accept error as `std.sys.IoError` instead of silently losing
accept capacity. This deliberately treats any uncancelled accept error as a
listener failure, leaving retry/restart to the owner. Ordinary session
failures remain isolated. Select `serve_observed` with a `vasweft_rpc.Events`
layer when local session-end observation is useful. `Events.ended` runs after
owned socket/session cleanup and before accept-slot reuse; keep it bounded
because it executes synchronously. `serve` selects `Quiet`. No additional
observer task, queue, peer text or application outcome is implied.
For multiplexing consume the client connection using
`vasweft_rpc.client.Connection.with_running(move connection) { retained => ... }`,
which transfers the linear socket to a single pump. Reader, writer and
oldest-in-flight monitor share its scope; retirement closes admission, completes
started unresolved tickets as interruption, rejects unstarted reservations
as locally not sent, discards queued frames and joins pump tasks
before the owner closes the socket, even if the borrowing callback continues.
The callback borrows a sealed `SessionRef`; `retained.with { running => ... }`
borrows the underlying `Session`. Explicit `retain` and `release` share only
request state, not the connection owner. The scope always joins and stops the
pump before returning; a retained retired session rejects new admissions.
`peer_claim()` returns a value copy of the unauthenticated logical routing
identity. Pump start, stop and final state disposal remain private. An unused
connection can be consumed by `Connection.close`. The callback must consume or
transfer its independently owned tickets and return failures as values. A
pending transferred ticket returns uncertainty after possible write start,
`RejectedBeforeAdmission { cause: Closed }` before write start, or a previously received completion. Use `Session.resolve_endpoint` to
retain an exact reference, `Session.invoke` for that reference, or
`Session.invoke_named` to resolve once and call within the same live scope.
For one-shot work, consuming `Connection.resolve_endpoint` and `Connection.invoke` avoid a pump for an exact read-only resolution or exact call. `Connection.call_named` consumes the owned connection and
returns `NamedResult.NotResolved(cause)` or `NamedResult.Invoked(outcome)`.
It resolves once, then invokes the exact reference directly on that stream,
with no pump, ticket queues or correlation table. `invoke_named` and
`invoke_exact` use this sequential exchange; the `native-call direct` example
selects it explicitly. Each exchange is bounded by the strictest of its caller,
read, write and in-flight limits, conservatively applied to the whole exchange.
Wrong reply ID or generation retires the stream; any failure after possible
call transmission is uncertain. No retry or resynchronization.
Resolution failure is before application admission; generic negative response
does not distinguish absence from refused disclosure.

Choose one local `Deadline` using `vasweft_rpc.client.deadline(ms)` or pure
`vasweft_service.deadline_at(monotonic_now_ns, ms)`. Pass the same value through
`connect`, resolve, invoke, grouped calls and forwarding. A reusable session may have
independently selected deadlines for different operations. Dial and handshake
spend this same budget; local queueing and subsequent phases do not renew it.
The writer stamps the remaining whole milliseconds just before sending; the
server stamps a new local deadline at complete request receipt, caps ordinary
work at its independently selected policy, and spends it through queueing and
handler/forwarding. Watch has its separately selected wait and operation
budget. The caller's own clock also bounds waiting for the reply. The CLI
selects the total operation budget with `VASWEFT_RPC_CALL_MS` (default 10000;
5000 for ref). Relative duration does **not** deduct unobserved transmission,
network transit or frame assembly time; clocks on different machines are not
compared. Within a process time is monotonic, checked, capped and rounded down;
no synchronized absolute global deadline or hard realtime claim is made.
Cancellation or expiry observed before a new phase prevents that phase from
submitting work. No implicit rediscovery or replay. The cluster job/relay example identifies a downstream
refusal as an outer application failure with service/stage/cause; a downstream
uncertain outcome stays uncertain. It does not imply the outer handler was
never admitted.

Both native RPC and
Shunt serialize only the blocking accept on each listener; accepted connections
retain concurrent independent owners.

Known pre-admission rejection, completed application failure and uncertainty are
different outcomes. Timeout or lost reply is never proof of no execution, and
there is no automatic replay. Identity is not authentication. Native v2 is plaintext, its hello is unauthenticated,
and the expected peer name is only a logical fence. Use only controlled networks
and trusted peers; no confidentiality, authenticated identity or authorization
is provided by native RPC. Do not expose the listeners to untrusted networks.

### Dedicated externally protected routes (experimental)

Each native listener selects `ClaimPolicy.TrustedNetwork` (accept any valid
hello claim) or `ClaimPolicy.Expected(name)` (require one configured logical
name). The latter refuses mismatched hellos before disclosing server identity,
creating request lanes or invoking handlers. An incarnation remains a fencing
value, not a credential. This is a route-consistency check, **not** native
caller authentication or service-level authorization. A matching claim on an
unprotected TCP socket is still forgeable.

The stateless example selects a dedicated claim with
`VASWEFT_RPC_EXPECTED_CALLER=caller`; in that mode it rejects non-IPv4-loopback
binds before readiness. The route operator must separately authenticate the
transport and restrict access to both plaintext legs. Loopback alone does not
exclude other local processes. All other existing examples explicitly select
the controlled trusted-network policy. No certificate identity is inferred
from an FD, a hello, a catalog, or an exact reference.

For a concrete, optional authoring experiment, `python3 tests/mtls_route.py`
uses already-installed `socat` (OpenSSL support) and `openssl` to create
disposable certificates and one-connection loopback TLS 1.3 bridges. The
client bridge checks the server certificate name, the server bridge checks
one caller certificate name, and the backend selects the matching logical
claim. Direct and multiplexed native calls share unchanged native v2 bytes.
The independent oracle checks wrong, absent and untrusted client certificates
before any backend connection; a wrong server name may still open a backend
TCP socket but must forward zero native bytes. Valid TLS with a mismatched
logical claim is refused. The experiment is not a production proxy service,
provisioning procedure, or native TLS implementation; it is not part of the
mandatory portable build. The backend reports no CRL checking, and the
pinned Blood TLS package is explicitly unaudited and lacks client certificate
authentication. No claim of production security, general authenticated
principal propagation, authorization or externally exposed listener safety.

No durability,
replication, consensus, universal runtime builder or process-crash isolation is
provided. `vendor/pulse/UPSTREAM.md` records the exact optional upstream source.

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

### C. Standalone native peer experiment

The deliberately simple sequential ping/pong protocol is private to `apps/peer/protocol.blood`. It uses the shared framing library, not an alternative public RPC interface.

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
rejects a stale creation identifier and a reply to the previous synthetic PID. No separate simulation networking stack is maintained. Concurrent production RPC session simulation remains unqualified. The
Turn 044 production overlap probe with SimHost propagates a simulated I/O
failure. The pinned SimNet implementation returns WouldBlock even for a blocking
listener/read with nothing ready; this differs from the blocking Live layer.
The primitive behavior is independently reproduced with the native test engine
(the VM refuses that primitive probe). No simulated success, alternate runtime,
or production polling workaround is claimed. The controlled same-session
contract uses real native TCP.

## Limits / safety

- Legacy peer and Shunt use IPv4 loopback only. The native RPC reference applications accept explicit bind/connect addresses for controlled development; there is no native authentication or TLS. Do not expose ports to unrelated networks, connect to production clusters, or reuse a real Erlang cookie.
- Four fixed session workers, one owned socket each, no application-level admission queue. A listener-local gate prevents competing blocking accepts on Blood 0.0.29; the gate is released before any handshake or connected work. Further connections wait in the OS listen backlog. The separate outbound client supports one loopback connection through EPMD; it does not accept connections or share the echo server's workers.
- Each accepted socket has two handshake-stage deadlines (name, then challenge/reply), both `SHUNT_HANDSHAKE_MS` (default 5000). The complete connected-frame read has `SHUNT_RECEIVE_MS` (default 120000); writes use the handshake budget. Both settings accept 50-600000 ms. These are task cancellation deadlines, not a full OTP tick scheduler or hard real-time guarantees. Echo EPMD startup uses the handshake budget separately for the TCP dial and the complete registration exchange. No readiness is announced before a successful registration. The outbound client has one total `SHUNT_PROBE_MS` deadline (default 5000, range 50-600000), covering registration, lookup, handshake, and all responses.
- The echo server keeps one registration watcher alongside its four workers. EOF, I/O failure or unexpected data on the registered EPMD socket fails the scope and cancels and joins the workers before closing the listener and registration. There is no automatic reconnect, heartbeat, or guarantee of prompt detection of a silently partitioned TCP connection. This is a cooperative shutdown, not preemption of arbitrary handler code. The outbound probe races the same watcher against lookup, authentication and the batch under its original total deadline. The first completed result wins; this is not an atomic guarantee against remote registration loss concurrent with successful completion. Cancellation checks guard phase and reply-frame progress once native cancellation is observed. The owner closes the listener and registration after joining both arms. The one-shot lookup socket closes before the peer dial.
- A node name can be reserved by only one pending or active session. Duplicate connections are closed without replacing the earlier session. Reservations are released on failure, EOF, or timeout. A fresh attempt may need to retry until closure has been observed. No full OTP simultaneous-connect/alive negotiation. A local unauthenticated peer can temporarily reserve a name or occupy a slot.
- The independent native peer has one connection, one configured batch of 1–32 ordered exchanges, and a total deadline across the accept/dial and batch. It does not authenticate clients or correlate replies with independent request IDs. Both endpoints must be configured for the same count.
- 1 MiB frame limit, 64-level ETF nesting and bounded aggregate arity. Each structural ETF scan also allows at most 65,536 term dispatches in total, including the root, nested containers, every map key/value and list tail. A binary or string is one dispatch regardless of byte length; embedded node-name atoms inside PID/ref/port leaf terms are bounded fields rather than separate dispatches. The complete message term includes its application wrapper. Each scan gets a fresh budget; unknown destinations and unrelated reply PIDs retain their ignore policy. Exceeding the budget fails the handled exchange/session, not unrelated peers. No application-level outbound queue. These are local subset limits, not an OTP protocol rule or a production security audit.
- ETF is a structural scanner with raw payload preservation, not a complete typed term model or canonicalizing encoder. UTF-8 atoms are length-bounded but not fully semantically validated. Unsupported fun/compressed/record/cache terms are rejected on the echo path. Mandatory flags are advertised to attempt modern OTP negotiation despite this subset; full compatibility is not claimed.
- The outbound client accepts a matching `SEND` reply for the current synthetic PID and expected application payload (exact binary for echo, fixed description tuple for describe). At most 32 sequential requests per connection; no pipelining, mailbox, arbitrary remote calls, or remote process creation. Wrong-PID and unrelated control traffic is ignored; a malformed or wrong-payload reply to the current PID aborts the batch. The deadline cannot be extended by ticks, unrelated messages, or a successful earlier exchange. PID correlation is not cryptographic authentication of an application response.
- The demo handles named echo/ping and `vasweft_info`; unknown destination/control operations are ignored. Modern control PIDs for handled names must identify the authenticated node and creation; the echo-specific embedded reply PID must exactly match the sender. Handlers run synchronously on a session worker and are not separately deadline-bounded; long/blocking application code can occupy that slot. The service contract does not bound arbitrary handler allocations or confer an independent security sandbox. No actual Erlang processes, links, monitors, aliases, remote spawn, fragments, atom caches, or Erlang supervision are provided. Node-down detection in the live test is performed by stock OTP when the socket closes.
- MD5 is used only because Erlang distribution requires it; it is not a modern security protocol. `std.Redacted` avoids accidental logging; no memory-zeroization promise.

## References

- [Blood](https://blood-lang.org) and its [source](https://github.com/anomalyco/blood)
- [Erlang distribution protocol](https://www.erlang.org/doc/apps/erts/erl_dist_protocol.html)
- [External Term Format](https://www.erlang.org/doc/apps/erts/erl_ext_dist.html)

## Project status

Built with [Blood](https://blood-lang.org). Vasweft is an unofficial community
project, not affiliated with Anomaly or the Erlang/OTP project. Licensed under
[MIT](../LICENSE).
