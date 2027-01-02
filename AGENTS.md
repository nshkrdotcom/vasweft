# Vasweft engineering instructions

Build independently selectable Blood-native runtime mechanisms, not a universal
actor engine, RPC-only framework, BEAM clone or distributed database. Pin Blood
0.0.30: Linux #b47e811c, Windows #29ac5249, store #0a10e4f8. Consult actual guide,
standard source and dependency implementations before writing abstractions.

- Keep `vasweft_identity` capability-free, including exact reference values
  and the canonical codec. Keep `vasweft_execution` independent
  of networking, serialization, actors and application messages.
- `vasweft_service` owns application-selected immutable owner identity, exact-reference and atomic owner-local named typed admission, generic bindings,
  remote outcomes and optional catalog observation, independently of Net and Random. Callers choose non-reused incarnations; native applications draw fresh entropy. `vasweft_rpc` owns
  native wire mapping and TCP sessions. Never require byte mailboxes for typed
  local execution. Use application-owned bindings and `Remote` layers. Select
  `Catalog` independently; disabled observation rejects requests and zero
  watchers avoids revision notification allocation. Shunt needs no `Catalog`.
- `vasweft_topology` is optional observation, not authority; generic locators,
  owner-fenced attempts, journal and scoped drivers have no Net/Random/RPC
  dependency. `vasweft_topology_rpc` selects native TCP observation and
  retry policy. Native RPC must not import topology. Require explicit observation freshness policy
  at route selection; caller-selected monotonic sample, no implicit clock in
  topology and no age-generated lifecycle events. Equal-revision entry sets
  must agree regardless of enumeration order; newly observed contradictions
  or regressions withdraw routes without confirming the last good snapshot.
  Ignored stale attempts never withdraw current routes. One-shot catalog uses
  the owned sequential exchange, and directory refresh and selected invocation
  share the original deadline. Optional observer session publication shares
  request state, not transport ownership. Join the observer and callers before
  closing the table. Recover at most once from locally proven-unsent Closed
  within the original deadline and exact identity; never replay uncertainty.
  Shunt is optional
  Erlang interoperability. Keep the native and Shunt projections independent in
  lifetime; do not embed either in worker logic.
- `vendor/pulse` is the audited optional upstream snapshot. Preserve provenance
  and license; the sole local extension is documented in UPSTREAM.md. Do not
  develop a competing engine. The examples share typed
  worker logic, not a framework-specific counter runtime. Worker projection only
  converts requests and retains worker references; cluster and federation own
  their binding choices and dedicated/pooled execution lifetimes. Keep stateless,
  local, pooled, federated and topology compositions independently usable.
- Greenfield: delete obsolete code and dependencies in coherent cutovers. No
  compatibility layers or speculative durability/replication/consensus. Do not
  introduce a new scheduler or builder. Use existing Blood facilities.

Keep application work and network I/O outside registry locks. Retain exact
bindings under synchronization, release owned handles, bound admissions and
join task scopes. Select optional nonblocking per-registration admission in
addition to the node-wide permit; keep permits through retained-binding cleanup
and allocate a fresh bound for a replacement generation. Avoid preallocating
idle application tasks and unused observer slots: Blood has a finite
carrier-thread ceiling distinct from runnable width, affected by PID limits.
Use `Tasks.carrier_limit()` for diagnosis and actual constrained process tests,
not fixed worker overrides or a new scheduler. Cancellation observed before selection or enqueue rejects
with Cancelled; no new application callback or request ID on that path.
Cancellation releases admitted ownership, but is not rollback. Native scope
cancellation checks are not a claim of equivalent VM semantics. Pass one checked monotonic Deadline through dial, handshake, resolution,
queue residence, invocation and forwarding. A local policy may cap remaining
work but never renew elapsed time. Native v2 transmits remaining duration at
send and stamps receiver queue ingress; no synced clocks or network-transit
deduction. Shunt starts a projection-local budget without changing OTP. The
same exact-reference codec remains independent of the native RPC version.
Abandoned or timed-out tickets retain correlation until reply, sole-writer proof of nontransmission, or session closure. The sole writer fences each reserved ID at write start under the admission lock. Reject replies to unstarted reservations; retirement and write start arbitrate under that lock. Ticket.wait returns the same typed Outcome as ordinary invocation, distinguishing proven unsent expiry/retirement, uncertainty and peer completion. Session.submit and grouped calls share exact-reference validation and typed pre-send rejection; raw wire operations, correlation IDs and response mapping are private. Groups consume owned Call values and preserve input association. No synthetic wire responses. Both projections enforce exact reference and byte bounds even for custom Remote layers. Read-only control results distinguish refusal/saturation from unavailable observations. Native ingress explicitly selects TrustedNetwork or Expected logical claim; a claim is never an authenticated principal. Expected rejects before server hello or request lanes and requires an independently protected dedicated route for authentication. Own connected blocking streams via connect_on or consuming serve_connection with the same Net layer; close on every failure; do not infer TLS from raw Fd. Optional external mTLS experiment uses existing socat/OpenSSL on disposable loopback endpoints only; no host provisioning, mandatory backend dependency, production security or arbitrary authenticated principal API. A linear handshaken Connection is consumed by one direct sequential exchange path, one scoped Session pump, or closed unused; never expose competing public pump starts. Bound output and protect short read-only control operations separately from admitted application work; full output retires the owning connection rather than silently losing correlated responses. Select
replacement policy independently; explicit cancellation does not restart.
Server SessionEnd is a first locally observed cause through joined session
cleanup, not proof of remote execution. Uncancelled listener accept failure
joins the accept group and surfaces IoError; do not silently lose workers or
retry automatically. Optional Events via serve_observed must be short and
bounded, invoked after owned session/descriptor cleanup before slot reuse.
Quiet is the default; no event queue, payload or automatic restart policy.
Owner-selected Node.quiesce closes registration/admission and withdraws the
catalog atomically, releases detached bindings outside the lock, retains
already admitted ownership through cleanup and is never reversible. Bounded
await_drained observes actual withdrawal and admitted cleanup, not transport
reply delivery, independent lease retirement, forced preemption or rollback.
Only owner-local control selects joined teardown. In the concrete federation
select optional Shunt at startup; each projection owns its listener and EPMD
registration (where applicable), starts after all selected setups succeed,
and closes after its session scope joins. Natural Shunt failure must not
leave a parked listener or stop native admission. Explicit projection stop
acknowledges actual closure; sibling state and the shared pool remain owned
until the application stops. Local federation status retains projection
termination reason and bounded native session count/last cause; Shunt
registration loss is distinct from explicit stop and repeated stop preserves
that cause. Application-local worker retirement first withdraws its exact
lease, then closes its mailbox. Select Pulse's existing state-release hook
for bounded observation; do not start a replacement while old state release
is pending. The fixed slots are owner-local and independently selected; fresh
state never inherits old messages or values, old exact references remain
fenced, and quiescence permanently forbids replacement. State release is not
entire admission drain or pool join. Unattended federation may explicitly
require both projections; terminal failure closes shared admission and joins
its sibling with nonzero exit. Native-primary remains independent of Shunt
failure. Not a remote management endpoint or membership claim. Admission drain remains independent of both
projection and worker lifetimes. No remotely callable shutdown or new
lifecycle scheduler. Separate pre-admission rejection, completion and uncertainty;
never retry potentially completed mutations automatically. No promise of native
process-fatal trap isolation, authenticated native identity or exactly-once.

## Acceptance

Run scripts/build.sh, scripts/test-fixture.sh native, shunt, cluster; independent
python3 tests/wire.py; mandatory actual stock OTP python3 tests/live.py (77 is
not a pass). Keep real process tests independent of production codecs, native
verdict caching off for external binaries, and deterministic tests where the
pinned compiler supports them. No custom scheduler, repeated blind verification
or unnecessary Python infrastructure. Respect automatic Blood worker selection.

Use controlled local interfaces and disposable cookies. Never modify firewall,
WSL networking or workstation security. Same exact source history on both
platforms. Keep private planning and workstation coordination outside source.
No website work. Preserve licenses, artwork, and the README's existing visual identity: title, SVG icon, tagline, Blood badge, architecture diagram, and attribution. Keep the license callout on its own final line. Update the architecture diagram only for implemented boundaries. Do not remove branding during technical consolidation.


Experimental foundation completion is finite: consolidate duplicated public mechanisms, make independent consumption clear, characterize bounded real workloads, explicitly retain restricted trust scope, complete actual mandatory host/OTP acceptance, and distinguish achieved foundations from future work. Do not assign a release number or imply production maturity. Prefer deleting or combining redundant mechanisms over adding surface; new example controls require a concrete deficiency. Measurements are observations, not acceptance timing targets.
