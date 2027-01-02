# Examples

Each composition selects only the packages it needs. Independent consumers
in this directory copy those packages into a fresh Blood workspace. Workspace
reference apps are members of the repository workspace and are produced by
`bash scripts/build.sh`. Pin Blood 0.0.30. Native RPC is plaintext and
unauthenticated; use loopback. Shunt cookie authentication is not encrypted
transport. Exact API contracts live in the [technical guide](../docs/guide.md).

## Choose a composition

| Need | Start here | Packages |
|---|---|---|
| Typed local admission and exact ownership | [bindings](bindings/README.md) | `vasweft_identity`, `vasweft_service` |
| Optional typed workers and replacement | [dispatch](dispatch/README.md), then `local-worker` / `pooled-worker` | Pulse, `vasweft_execution` |
| Direct remote calls | [remote](remote/README.md) | `vasweft`, `vasweft_rpc`, service contract |
| Discovery without a transport dependency | [observation](observation/README.md) | `vasweft_identity`, `vasweft_topology` |
| Optional TCP observation | `cluster-example` | `vasweft_topology_rpc` |
| Optional BEAM interoperability | `federated-worker` | `shunt`, `shunt_runtime` |

`scripts/build.sh` already constructs and runs the four independent consumers
from fresh source workspaces. The recipes below are the same commands for a
manual run.

## Independent consumers

Blood 0.0.30 requires `.Path` dependencies to resolve inside one workspace.
Copy only the selected packages. These recipes work offline with the pinned
toolchain. Git subdirectory consumption is documented in each recipe; local
Git fetching has been exercised, and remote repository access still depends
on the consumer's credentials.

### Typed bindings

Network-free and actor-free. One application-defined binding enum holds a
constant and a mutable shared resource. The run covers typed admission,
duplicate-name rejection, scoped retirement, exact-reference fencing,
replacement with fresh state, a surviving sibling, and irreversible owner
quiescence.

```sh
consumer=$(mktemp -d)
cp -a examples/bindings/. "$consumer/"
mkdir "$consumer/deps"
cp -a packages/vasweft-identity packages/vasweft-service "$consumer/deps/"
(cd "$consumer" && blood check && blood build bindings.main -o bindings && ./bindings)
# independent bindings: typed admission; scoped retirement; sibling retained; quiescent
```

See [bindings](bindings/README.md) for the ownership contract and a
revision-pinned Git manifest.

### Bounded batch dispatcher

A separate workspace that uses only public Pulse and `vasweft_execution`
APIs. Application rejection (job size or exhausted budget) is distinct from
mailbox admission. One fresh replacement is selected on exhaustion; jobs are
not replayed.

```sh
consumer=$(mktemp -d)
cp -a examples/dispatch/. "$consumer/"
mkdir "$consumer/deps"
cp -a vendor/pulse packages/vasweft-execution "$consumer/deps/"
(cd "$consumer" && blood check && blood build dispatch.main -o dispatch && ./dispatch)
# independent dispatch: typed jobs; selected fresh replacement
```

See [dispatch](dispatch/README.md).

### Local catalog observation

Identity and topology only. Two independently owned registries supply
catalogs. A finite observer waits for a configuration change; a delayed
observation cannot restore a retired route. Locators are application-local
enums, not sockets.

```sh
consumer=$(mktemp -d)
cp -a examples/observation/. "$consumer/"
mkdir "$consumer/deps"
cp -a packages/vasweft-identity packages/vasweft-topology "$consumer/deps/"
(cd "$consumer" && blood check && blood build observation.main -o observation && ./observation)
# independent observation: local catalogs; retarget; delayed result fenced
```

See [observation](observation/README.md). TCP observation is a separate
selection (`vasweft_topology_rpc`) and is shown by `cluster-example`.

### Direct remote service

`stateless-service` and `native-call` build from the four public packages in
[remote](remote/README.md), without Pulse, topology, Shunt, or another
application package. The mandatory build uses that independent workspace.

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

In separate terminals:

```sh
./stateless-service analysis 127.0.0.1:19001
./native-call direct client analysis 127.0.0.1:19001 analyze abc
# ok bytes=3 sum=294 zeros=0
```

`direct` is a consuming named exchange. `call` and `arrivals` reuse a
session. `ref` and `invoke-ref` perform one-shot exact exchanges. Uncertain
work is not replayed.

## Workspace reference apps

From the repository root, after `bash scripts/build.sh`:

### Local supervised typed worker

```sh
./build/local-worker
# typed worker replaced; sibling retained state
```

`apps/typed-worker` owns the application operation, command, result, state
and handler. Pulse supplies scoped actor execution. `vasweft_execution`
selects bounded replacement after the previous incarnation has joined. The
sibling keeps its state. This composition needs Scheduler and application
Stdio only.

### Pooled typed workers

```sh
./build/pooled-worker
# pooled workers: replacement fresh; siblings retained state
```

The same typed worker runs three independent states on an upstream Pulse
pool of two workers. Replacing one entity starts with fresh state and fences
its old reference. No remote service or mandatory supervision policy is
selected.

### Direct service from the repository build

The same `stateless-service` and `native-call` binaries are also copied into
`build/` by the repository build:

```sh
./build/stateless-service analysis 127.0.0.1:19001
./build/native-call direct client analysis 127.0.0.1:19001 analyze abc
```

The server registers `echo` and `analyze` and evaluates both directly.
Catalog observation is disabled.

### Cluster observation and routing

Start three loopback hosts, then call or route:

```sh
./build/cluster-example host alpha 127.0.0.1:19003
./build/cluster-example host beta 127.0.0.1:19004 alpha 127.0.0.1:19003
./build/cluster-example host gamma 127.0.0.1:19005 alpha 127.0.0.1:19003 beta 127.0.0.1:19004
./build/native-call call caller gamma 127.0.0.1:19005 job 'one abc'
./build/native-call call caller beta 127.0.0.1:19004 ledger 'get one'
./build/cluster-example route caller analyze abc alpha 127.0.0.1:19003
```

Each host prints `ready:` with its bound address. Topology observation is
optional and is not membership authority. Route selection uses an explicit
freshness policy. The [guide](../docs/guide.md#optional-topology-example)
covers service subsets, managed replacement, owner-selected drain, binary
chunk processing, process-isolated analysis, Unix-socket ingress, and the
bounded feed.

### Federated typed worker

Native TCP can run alone. Shunt additionally needs a disposable local cookie
and an already running local EPMD:

```sh
./build/federated-worker federated 127.0.0.1:19002
# Or, with Shunt:
SHUNT_COOKIE=development-only ./build/federated-worker federated 127.0.0.1:19002 worker 127.0.0.1
./build/native-call call client federated 127.0.0.1:19002 ledger 'put key value'
./build/native-call call client federated 127.0.0.1:19002 ledger 'get key'
```

The host prints `ready:` and either `shunt-disabled` or `shunt:` with the
registered name. Native TCP and Shunt resolve the same exact references and
reach the same pooled `ledger` and `staging` state. The
[guide](../docs/guide.md#federated-typed-worker) covers owner-local control,
projection stop, and the unattended both-projections policy.

## Fixtures and standalone experiments

`apps/echo` and `apps/probe` are Shunt fixtures. `apps/peer` is a toy
sequential protocol and is not part of the public framework surface.
Bounded workload characterization is in
[measurements](../docs/measurements.md).
