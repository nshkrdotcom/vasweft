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
"$BLOOD" lint
# Check the standalone process-fixture package without running its real sockets.
BLOOD_ABS=$(realpath "$(command -v "$BLOOD")")
(cd tests/process-fixture && "$BLOOD_ABS" check && "$BLOOD_ABS" lint)
"$BLOOD" build echo.main -o build/echo
"$BLOOD" build peer.main -o build/peer
"$BLOOD" build probe.main -o build/probe
"$BLOOD" build native_fixture.main -o build/native-fixture
"$BLOOD" build shunt_fixture.main -o build/shunt-fixture
"$BLOOD" build runtime_demo.main -o build/runtime-demo
# Independent CLI smoke expectation; the demo itself checks every transition.
output=$(timeout 15s build/runtime-demo)
if [[ "$output" != 'restarted counter: 5; sibling: 11' ]]; then
  printf 'Unexpected runtime demo output: %s\n' "$output" >&2
  exit 1
fi
printf 'PASS runtime-demo: %s\n' "$output"
