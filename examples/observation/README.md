# Independent observation

This consumer selects only `vasweft_identity` and `vasweft_topology`. Its
locator is an application-local enum, not a socket or encoded address. The
catalogs come from two independently owned, real name registries. A finite
observer submits a coherent snapshot, waits for a configuration change, and
then observes the replacement. The old reference is invalidated and a delayed
observation cannot restore it. There is no transport, service host, actor
engine, filesystem or Random capability in this composition.

With pinned Blood 0.0.29, from the Vasweft checkout:

```sh
consumer=$(mktemp -d)
cp -a examples/observation/. "$consumer/"
mkdir "$consumer/deps"
cp -a packages/vasweft-identity packages/vasweft-topology "$consumer/deps/"
(cd "$consumer" && blood check && blood build observation.main -o observation && ./observation)
```

For revision-pinned Git consumption, copy `app/main.blood` into a standalone
package and use the following manifest with an accessible repository URL and
full published commit (identical for both dependencies):

```blood
Package {
    name: "observation", version: "0.1.0", entry: "observation.main",
    toolchain: "0.0.29", caps: [.Scheduler, .Stdio],
    deps: [
        Dep { name: "vasweft_identity", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft-identity" }, caps: [] },
        Dep { name: "vasweft_topology", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft-topology" }, caps: [.Scheduler] }
    ]
}
```

Run `blood pkg lock`, `blood check`, `blood build observation.main -o observation`
and the executable. Keep the generated lockfile. For local Git qualification
only, Blood requires `BLOOD_PKG_ALLOW_LOCAL=1` for transitive local URLs.

## Observation contract

`Topology<A>` stores a typed application-selected locator (`Clone`, `Eq`,
`Portable`, `Storable`). `Topology.issue(slot, epoch)` obtains a sealed attempt
for that topology; `apply` ignores foreign, superseded and retired attempts.
`apply` reports the disposition of each attempt. A regressed revision or
contradictory equal-revision entry set for the same incarnation withdraws
availability without replacing the last good catalog. Observations are not
execution leases, and reachability does not prove death. The selection policy
explicitly chooses `Freshness.AnyAge` or `.Within { now_ns, max_age_ns }`; the
finite example supplies its own timestamp and clock sample (zero), not a native
clock. Age filtering produces no lifecycle event and never proves retirement.
The application owns the observation provider and its configuration validation.

`with_driver` lends one linear driver token to a scoped callback. Use ordinary
Blood tasks to select concurrent slots; `drive_slot` allows at most one active
callback per slot and rejects foreign/out-of-range/duplicate drivers. Retarget
cancels and joins the previous callback before entering the replacement. A
finite callback waits for a configuration change instead of busy looping. A
continuous provider can choose its own observation and retry policy. Join all
slot tasks before the enclosing driver scope and topology end.

The TCP composition selects `vasweft_topology_rpc` separately. This example
intentionally does not select it.
