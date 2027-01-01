# Pulse source dependency

Upstream: https://github.com/rbobillot/pulse
Revision: `38cfe56e596004351f4e5617a311ed11f909d09c` (v0.6.0).
MIT license, see LICENSE. The local manifest explicitly bounds capabilities.
`pool.blood`, `watch.blood` and `later.blood` remain unchanged. The only local
production source extension is `Ref.try_ask` and `TryAskError` in `lib.blood`
(Turn 040): immediate bounded admission followed by the existing reply-slot
wait, distinguishing known rejection from post-admission uncertainty. This
replaces the typed-worker application's separate reply channel implementation.
No change to Pulse's scheduler, mailbox, reply-slot ownership or teardown.

Using a workspace member makes native builds reproducible offline with the
pinned 0.0.29 compiler. Upstream's test suite is not part of this workspace;
the reference applications exercise selected APIs and actual compositions.
Turn 042 qualified all 103 upstream tests in an isolated workspace against
the vendored code and pinned Linux compiler. The upstream test-only primitive
implementation `priv impl Message for u64` required removal of `priv` for
0.0.29; no production source or assertions were changed for qualification.
The full upstream suite is not repeated in each Vasweft acceptance lane.
