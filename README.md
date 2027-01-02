# Vasweft 🩸

<img src="assets/vasweft-icon.svg" alt="Vasweft blood-drop and weft mark" width="96" align="right">

> A native Blood experiment in distributed runtime composition and Erlang interoperability.

[![Blood](https://img.shields.io/badge/written_in-Blood-ff1739?style=flat-square)](https://blood-lang.org)

An experimental Blood-native framework for constructing independently composed local and distributed runtimes. Application code selects identity, execution, communication and lifetime through ordinary packages, typed values, effects and layers. No required actor engine, universal runtime owner, networking or persistence.

**Early pre-alpha; experimental, not production-ready.** Blood has no backward compatibility before 1.0, its ownership checker has known gaps, and its crypto and TLS implementations are unaudited. Native RPC is plaintext and unauthenticated; use loopback by default and controlled trusted development networks only. A claimed peer name is not an authenticated principal. Shunt implements a bounded subset of Erlang distribution; cookie authentication is not encrypted transport. Do not expose either projection to untrusted peers. See the [technical guide](docs/guide.md#limits--safety) for precise limitations.

## Architecture

![Implemented composition and package boundaries](assets/vasweft-architecture.svg)

## Select the mechanisms you need

Choose a composition from the [examples](examples/README.md) index. Independent consumers copy only the selected packages; workspace apps are built by `scripts/build.sh`.

| Need | Packages | Working consumer |
|---|---|---|
| Typed local admission and exact ownership | `vasweft_identity`, `vasweft_service` | [bindings](examples/bindings/README.md) |
| Optional typed workers and replacement | Pulse, `vasweft_execution` | [dispatch](examples/dispatch/README.md), `local-worker`, `pooled-worker` |
| Direct remote calls | `vasweft`, `vasweft_rpc`, service contract | [remote](examples/remote/README.md), `stateless-service` |
| Discovery without a transport dependency | `vasweft_identity`, `vasweft_topology` | [observation](examples/observation/README.md) |
| Optional TCP observation | `vasweft_topology_rpc` | `cluster-example` |
| Optional BEAM interoperability | `shunt`, `shunt_runtime` | `federated-worker` |

The [package boundary diagram and detailed contracts](docs/guide.md#architecture) explain capability requirements, exact-generation fencing, cooperative deadlines, rejection versus uncertainty, bounded resources, independent projection lifetimes and trust boundaries. The toy sequential `peer` protocol is a standalone experiment, not part of the public framework surface.

## Build and check

Use the pinned Blood toolchain (0.0.30, Linux #b47e811c / Windows #29ac5249, store #0a10e4f8), Clang and the repository's existing scripts. Run from the repository root:

```sh
bash scripts/build.sh
bash scripts/test-fixture.sh native
bash scripts/test-fixture.sh shunt
bash scripts/test-fixture.sh cluster
python3 -u tests/wire.py
python3 -u tests/live.py
```

The final command launches actual stock EPMD and OTP/Elixir peers. Exit 77 means unavailable, not successful interoperability. Native fixtures and the independent wire oracle exercise real compiled processes and sockets. The stateless server and native client are built in the isolated remote consumer workspace, not the complete application workspace. Do not infer Windows qualification from Linux.

## Try a direct service

```sh
# Terminal 1
./build/stateless-service analysis 127.0.0.1:19001
# Terminal 2
./build/native-call direct client analysis 127.0.0.1:19001 analyze abc
```

Expected: `ok bytes=3 sum=294 zeros=0`. `direct` performs a consuming named exchange without a multiplexed pump. `call` and `arrivals` select reusable sessions; `ref` and `invoke-ref` perform one-shot exact exchanges. No automatic replay of uncertain work. For typed network-free use, start with the independent bindings example instead.

## Further use

- [Examples](examples/README.md) — independent consumers and workspace reference apps, with the shortest run commands.
- [Reference compositions and public contracts](docs/guide.md) — exact API semantics, local and pooled workers, discovery, shared native/OTP state, application-selected quiescence and recovery.
- [Bounded workload characterization](docs/measurements.md) — reproducible comparison of direct connections and session reuse, not a performance or production-readiness claim.
- [Engineering constraints](AGENTS.md) — implementation boundaries and acceptance policy.

Built with [Blood](https://blood-lang.org). An unofficial community experiment,
not affiliated with or endorsed by Anomaly. [Project artwork](assets/README.md).

Licensed under [MIT](LICENSE).
