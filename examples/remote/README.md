# Independent native remote consumers

`stateless-service` and `native-call` are ordinary applications of the four
public packages in this workspace. The same sources and manifests used by
the repository can be built without Pulse, topology, Shunt, or another
application package. The mandatory build selects this exact independent
workspace for both binaries; native process and wire tests use those binaries.

From the repository root, on a machine with the pinned Blood toolchain:

```sh
root=$(mktemp -d)
mkdir -p "$root/apps" "$root/packages"
cp examples/remote/workspace.blood "$root/workspace.blood"
cp -a apps/stateless-service apps/native-call "$root/apps/"
cp -a packages/vasweft packages/vasweft-identity packages/vasweft-service packages/vasweft-rpc "$root/packages/"
cd "$root"
blood check
blood build stateless_service.main -o stateless-service
blood build native_call.main -o native-call
```

In separate terminals within that workspace:

```sh
./stateless-service analysis 127.0.0.1:19001
./native-call direct client analysis 127.0.0.1:19001 analyze abc
# ok bytes=3 sum=294 zeros=0
./native-call call client analysis 127.0.0.1:19001 analyze abc echo xyz
# input-ordered results from independently submitted typed calls
```

The server owns the listener and exact binding leases, installs its direct
`Remote` layer and explicitly disables `Catalog`. A caller selects a direct
consuming exchange or a borrowed reusable session. Within
`Connection.with_running` use one original deadline:

```blood
let until = vasweft_rpc.client.deadline(2000)
let named = retained.with { session =>
    session.invoke_named("analyze", [97u8, 98, 99], until)
}
```

For separately awaited calls, resolve an exact reference first; submit the
same typed `Call` used for grouped invocation. `Session.submit` returns a
linear `Ticket` or a pre-transmission `Rejection`. `Ticket.wait` returns the
same `Outcome` as `Session.invoke`. Consume or abandon every ticket; abandonment
is not cancellation. `Ticket.wait` takes a local nanosecond wait bound capped
by the original submission deadline. No raw response, correlation ID or
response-to-name association is needed. Resolution and invocation use the same
original deadline; no replay or renewed phase budget.

For remote Git consumption, use the same four dependencies and capabilities
from the existing application manifests, with a `.Git` source specifying the
accessible repository URL, exact published commit and package subdirectory.
Run `blood pkg lock` before checking/building. Local Git subdirectory fetching
was qualified; external HTTPS fetching remains unqualified. Do not set
`BLOOD_PKG_ALLOW_LOCAL` for remote use. No production authentication or
encrypted native transport is implied; use controlled loopback endpoints.
