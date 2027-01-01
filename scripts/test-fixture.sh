#!/usr/bin/env bash
# Run the real socket cases using Blood's own native test runner.
set -euo pipefail
cd "$(dirname "$0")/.."
case ${1:-} in
  native) tag=native_socket ;;
  shunt) tag=shunt_socket ;;
  runtime) tag=runtime_socket ;;
  cluster) tag=cluster_socket ;;
  *) echo 'Usage: scripts/test-fixture.sh native|shunt|runtime|cluster' >&2; exit 2 ;;
esac
BLOOD=$(command -v "${BLOOD:-blood}")
BLOOD=$(realpath "$BLOOD")
if ! "$BLOOD" --version | grep -q '^blood 0\.0\.29\b'; then
    echo 'This experiment is pinned to Blood 0.0.29.' >&2
    exit 1
fi
VASWEFT_BIN_DIR=$(realpath -e "${VASWEFT_BIN_DIR:-build}")
export VASWEFT_BIN_DIR
# The compiler chooses resource-aware workers unless the caller overrides
# BLOOD_JOBS. External binaries are not covered by test verdict cache keys.
# Never accept a cached verdict in this lane, even for an unchanged test file.
export BLOOD_NO_VERDICT_CACHE=1
printf 'Blood fixture: %s; BLOOD_JOBS=%s; BLOOD_THREADS=%s\n' "$1" "${BLOOD_JOBS:-auto}" "${BLOOD_THREADS:-auto}"
cd tests/process-fixture
exec "$BLOOD" test --tag "$tag" --engine native --show-output
