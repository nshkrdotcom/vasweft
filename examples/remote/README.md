# Fetched stateless TCP service

Use the existing direct `apps/stateless-service/main.blood` as a standalone
consumer of the four public library packages. No actor, supervision, catalog
observation, Shunt or topology package is selected. Copy that source into a
fresh standalone package directory and give it this manifest, replacing the
repository URL and full published revision consistently:

```blood
Package {
    name: "stateless_service", version: "0.1.0", entry: "stateless_service.main",
    toolchain: "0.0.29", caps: [.Net, .Random, .Scheduler, .Stdio, .Env],
    deps: [
        Dep { name: "vasweft_rpc", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft-rpc" }, caps: [.Net, .Scheduler] },
        Dep { name: "vasweft_service", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft-service" }, caps: [.Scheduler] },
        Dep { name: "vasweft_identity", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft-identity" }, caps: [] },
        Dep { name: "vasweft", source: .Git { url: "REPOSITORY_URL", rev: "PUBLISHED_COMMIT", path: "packages/vasweft" }, caps: [.Net] }
    ]
}
```

```sh
blood pkg lock
blood check
blood build stateless_service.main -o stateless-service
./stateless-service analysis 127.0.0.1:19001
```

In another terminal use an independently built Vasweft native caller:

```sh
./build/native-call call client analysis 127.0.0.1:19001 analyze abc
# ok bytes=3 sum=294 zeros=0
```

The service owns the listener and exact binding leases, installs its direct
`Remote` layer and explicitly disables `Catalog`. Use an accessible remote
repository and existing credentials; the package lock pins the selected
source. Local Git qualification uses an isolated bare repository with
`BLOOD_PKG_ALLOW_LOCAL=1` confined to that test. Do not enable this for remote
package consumption. No production authentication or encrypted transport is
implied. Use controlled loopback endpoints.

A Blood caller with a running session can use the same public contracts without
constructing wire operations or managing correlation tickets:

```blood
let resolved = session.resolve_endpoint("analyze", 2000)
let result = session.invoke_named("analyze", [97u8, 98, 99], 2000)
```

`resolve_endpoint` returns a typed rejection or exact reference for subsequent
`Session.invoke`; `invoke_named` resolves once then invokes. The two phase
budgets are independent. A received remote uncertain response is distinct from
a local timeout or connection interruption. None authorizes automatic replay.
