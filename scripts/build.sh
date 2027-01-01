#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
BLOOD=${BLOOD:-blood}
if ! "$BLOOD" --version | grep -q '^blood 0\.0\.29\b'; then
  echo 'This experiment is pinned to Blood 0.0.29.' >&2
  exit 1
fi
mkdir -p build
"$BLOOD" check
"$BLOOD" test
"$BLOOD" lint
"$BLOOD" build echo.main -o build/echo
"$BLOOD" build peer.main -o build/peer
"$BLOOD" build probe.main -o build/probe
"$BLOOD" build native_fixture.main -o build/native-fixture
"$BLOOD" build shunt_fixture.main -o build/shunt-fixture
