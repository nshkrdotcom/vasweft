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
"$BLOOD" build local_worker.main -o build/local-worker
"$BLOOD" build pooled_worker.main -o build/pooled-worker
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
check_consumer() {
    local name=$1 expected=$2
    shift 2
    local root="$consumer/$name" output
    mkdir -p "$root/deps"
    cp -a "examples/$name/." "$root/"
    cp -a "$@" "$root/deps/"
    (cd "$root" && "$BLOOD_ABS" check && "$BLOOD_ABS" build "$name.main" -o "$name")
    output=$(timeout 15s "$root/$name")
    [[ "$output" == "$expected" ]]
    printf 'PASS independent %s: %s\n' "$name" "$output"
}
# The remote pair used by mandatory process/wire acceptance must itself
# build without Pulse, Shunt, topology, or any other application package.
root="$consumer/remote"
mkdir -p "$root/apps" "$root/packages"
cp examples/remote/workspace.blood "$root/workspace.blood"
cp -a apps/stateless-service apps/native-call "$root/apps/"
cp -a packages/vasweft packages/vasweft-identity packages/vasweft-service packages/vasweft-rpc "$root/packages/"
binaries=$(realpath build)
(cd "$root" && "$BLOOD_ABS" check && "$BLOOD_ABS" build stateless_service.main -o stateless-service && "$BLOOD_ABS" build native_call.main -o native-call)
cp "$root/stateless-service" "$root/native-call" "$binaries/"
printf 'PASS independent remote: selected packages only; process and wire fixtures exercise these binaries\n'
check_consumer dispatch 'independent dispatch: typed jobs; selected fresh replacement' vendor/pulse packages/vasweft-execution
check_consumer bindings 'independent bindings: typed admission; scoped retirement; sibling retained; quiescent' packages/vasweft-identity packages/vasweft-service
check_consumer observation 'independent observation: local catalogs; retarget; delayed result fenced' packages/vasweft-identity packages/vasweft-topology
