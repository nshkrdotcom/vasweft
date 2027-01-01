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
"$BLOOD" test --tag runtime_call --engine native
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
"$BLOOD" build runtime_node.main -o build/runtime-node
# Independent CLI smoke expectation; the demo itself checks every transition.
output=$(timeout 15s build/runtime-demo)
if [[ "$output" != 'restarted counter: 5; sibling: 11' ]]; then
  printf 'Unexpected runtime demo output: %s\n' "$output" >&2
  exit 1
fi
printf 'PASS runtime-demo: %s\n' "$output"
# Externally supplied, alternating named requests must retain separate state.
output=$(timeout 15s build/runtime-demo request counter 2 sibling 7 counter 3 sibling 4)
if [[ "$output" != $'counter: 2\nsibling: 7\ncounter: 5\nsibling: 11' ]]; then
  printf 'Unexpected local request output: %s\n' "$output" >&2
  exit 1
fi
printf 'PASS runtime-demo named calls:\n%s\n' "$output"
# Reject invalid input before spawning workers, with no partial output.
for invalid in 'request' 'request unknown 1' 'request counter -1' 'request counter 1 sibling' 'host 0 0' 'host 0 9' 'host 0' 'invoke 0 counter 1' 'invoke 1 sibling 1'; do
  set +e
  # Intentional word splitting of these fixed, literal test arguments.
  output=$(timeout 15s build/runtime-demo $invalid 2>&1)
  rc=$?
  set -e
  if [[ $rc != 2 || -n "$output" ]]; then
    printf 'Unexpected invalid request result: %s (exit %s): %s\n' "$invalid" "$rc" "$output" >&2
    exit 1
  fi
done
printf 'PASS runtime-demo invalid input (9 cases)\n'
