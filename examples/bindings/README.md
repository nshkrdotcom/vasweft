# Independent typed bindings

This consumer uses only `vasweft_identity` and `vasweft_service`. It selects
no actors, network transport, randomness, serialization operations or topology. The example selects an explicit identity for its single local lifetime; independent remote owners must use fresh non-reused incarnations. One
application-defined linear enum binds a constant and a mutable shared
resource. Calls have typed results. The example demonstrates rejection of a
duplicate registration without running its callback, scoped retirement,
exact-reference fencing, atomic current-name admission, replacement with fresh state and a surviving sibling. Finally the owner
selects irreversible quiescence, withdraws the remaining name, and verifies
closed admission and completed drain without adding network or clock effects.

## Local source workspace

From the Vasweft checkout, with pinned Blood 0.0.30:

```sh
consumer=$(mktemp -d)
cp -a examples/bindings/. "$consumer/"
mkdir "$consumer/deps"
cp -a packages/vasweft-identity packages/vasweft-service "$consumer/deps/"
(cd "$consumer" && blood check && blood build bindings.main -o bindings && ./bindings)
```

## Fetched packages

Blood also supports Git subdirectory packages. In a separate standalone
package directory, copy `app/main.blood` and use a `package.blood` such as
this one, replacing both `REPOSITORY_URL` and `PUBLISHED_COMMIT` with the
same accessible repository URL and full published source revision:

```blood
Package {
    name: "bindings", version: "0.1.0", entry: "bindings.main",
    toolchain: "0.0.30", caps: [.Scheduler, .Stdio],
    deps: [
        Dep { name: "vasweft_identity", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft-identity" }, caps: [] },
        Dep { name: "vasweft_service", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft-service" }, caps: [.Scheduler] }
    ]
}
```

Run `blood pkg lock`, `blood check`, then `blood build bindings.main -o bindings`
and execute the binary. Commit the generated `package.lock` in your consumer
repository to pin source content. The service's identity dependency resolves
from the same revision and subdirectory. Use an accessible remote URL and
existing credentials; no registry publication is required. The authoring
qualification used an isolated `file://` Git repository, with
`BLOOD_PKG_ALLOW_LOCAL=1` limited to that test because Blood disallows
transitive local Git URLs by default. No external remote has been qualified.

## Ownership

`Node.with_registration` lends the callback an exact endpoint reference and
always retires its linear lease at scope exit. It does not transfer the
caller's original binding. The callback may return its reference (now stale),
a typed result, or a failure value; use the explicit `register`/`retire` pair
when a different lifetime or failure-propagating callback is required. An
admitted callback retains its selected binding until it ends. `admit_named`
selects the current binding atomically and gives its callback the exact
reference. Previously resolved references still use `admit` and never silently
follow replacement. No replay,
rollback or process-fatal trap isolation is implied.

`Node.quiesce` is an owner-selected one-way cutoff, not a network service or a
worker stop command. It withdraws all current names in one registry transaction
and releases detached bindings outside the lock. Existing linear leases must
still be consumed. Already admitted callbacks retain their exact resources;
`await_drained(ms)` observes the completion of withdrawal and admitted cleanup,
not delivery of results or a promise of forced termination. Timeout leaves the
owner closed and does not cancel or roll back anything.
