#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
BLOOD=${BLOOD:-blood}
if ! "$BLOOD" --version | grep -q '^blood 0\.0\.29\b'; then
  echo 'This experiment is pinned to Blood 0.0.29.' >&2
  exit 1
fi
mkdir -p build
printf 'Blood build: BLOOD_JOBS=%s; BLOOD_THREADS=%s\n' "${BLOOD_JOBS:-auto}" "${BLOOD_THREADS:-auto}"
"$BLOOD" check
"$BLOOD" test
# Also exercise the new local call/cleanup tests on real native threads.
"$BLOOD" test --tag local_execution --engine native
"$BLOOD" test --tag rpc_contract --engine native
"$BLOOD" lint
# Check the standalone process-fixture package without running its real sockets.
BLOOD_ABS=$(realpath "$(command -v "$BLOOD")")
(cd tests/process-fixture && "$BLOOD_ABS" check && "$BLOOD_ABS" lint)
"$BLOOD" build echo.main -o build/echo
"$BLOOD" build peer.main -o build/peer
"$BLOOD" build probe.main -o build/probe
"$BLOOD" build native_fixture.main -o build/native-fixture
"$BLOOD" build shunt_fixture.main -o build/shunt-fixture
"$BLOOD" build stateless_service.main -o build/stateless-service
"$BLOOD" build local_worker.main -o build/local-worker
"$BLOOD" build pooled_worker.main -o build/pooled-worker
"$BLOOD" build native_call.main -o build/native-call
"$BLOOD" build cluster_example.main -o build/cluster-example
"$BLOOD" build federated_worker.main -o build/federated-worker
# Run the independent typed worker with no network capability.
output=$(timeout 15s build/local-worker)
[[ "$output" == 'typed worker replaced; sibling retained state' ]]
printf 'PASS local-worker: %s\n' "$output"
pooled=$(timeout 15s build/pooled-worker)
[[ "$pooled" == 'pooled workers: replacement fresh; siblings retained state' ]]
printf 'PASS pooled-worker: %s\n' "$pooled"
# Demonstrate real package selection in a fresh independent workspace.
consumer=$(mktemp -d)
trap 'rm -rf -- "$consumer"' EXIT
mkdir "$consumer/dispatch"
cp -a examples/dispatch/. "$consumer/dispatch/"
mkdir "$consumer/dispatch/deps"
cp -a vendor/pulse packages/vasweft-execution "$consumer/dispatch/deps/"
(cd "$consumer/dispatch" && "$BLOOD_ABS" check && "$BLOOD_ABS" build dispatch.main -o dispatch)
independent=$(timeout 15s "$consumer/dispatch/dispatch")
[[ "$independent" == 'independent dispatch: typed jobs; selected fresh replacement' ]]
printf 'PASS independent consumer: %s\n' "$independent"
mkdir "$consumer/bindings"
cp -a examples/bindings/. "$consumer/bindings/"
mkdir "$consumer/bindings/deps"
cp -a packages/vasweft-identity packages/vasweft-service "$consumer/bindings/deps/"
(cd "$consumer/bindings" && "$BLOOD_ABS" check && "$BLOOD_ABS" build bindings.main -o bindings)
bindings=$(timeout 15s "$consumer/bindings/bindings")
[[ "$bindings" == 'independent bindings: typed admission; scoped retirement; sibling retained' ]]
printf 'PASS independent bindings: %s\n' "$bindings"
