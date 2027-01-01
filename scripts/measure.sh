#!/usr/bin/env bash
# Optional bounded Linux characterization using real compiled processes.
set -euo pipefail
cd "$(dirname "$0")/.."
count=${1:-128}
bytes=${2:-1024}
server_pid=
work=$(mktemp -d)
cleanup() {
    if [[ -n "$server_pid" ]]; then kill "$server_pid" 2>/dev/null || :; wait "$server_pid" 2>/dev/null || :; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
for tool in timeout /usr/bin/time; do command -v "$tool" >/dev/null || { echo "missing $tool" >&2; exit 2; }; done
[[ -r /proc/self/status && -x build/stateless-service && -x build/native-call ]] || { echo 'Requires Linux /proc and built executables' >&2; exit 2; }
printf 'host: '; uname -sm
printf 'available CPUs: '; nproc
for spec in 'direct 1' 'session 1' 'session 4'; do
    read -r mode width <<< "$spec"
    build/stateless-service benchmark 127.0.0.1:0 > "$work/server.out" 2> "$work/server.err" &
    server_pid=$!
    port=
    for ((i=0; i<100; i++)); do
        port=$(sed -n 's/^ready:\([0-9][0-9]*\)$/\1/p' "$work/server.out")
        [[ -n "$port" ]] && break
        kill -0 "$server_pid" 2>/dev/null || { cat "$work/server.err" >&2; exit 1; }
        sleep 0.05
    done
    [[ "$port" =~ ^[0-9]+$ ]] || { echo 'no readiness' >&2; exit 1; }
    printf '\n%s width=%s server idle:\n' "$mode" "$width"
    grep -E '^(VmRSS|Threads):' "/proc/$server_pid/status"
    # Fixed per-operation budget; outer wall bound for the entire process.
    VASWEFT_RPC_CALL_MS=2000 /usr/bin/time -f 'client_peak_rss_kib=%M process_wall_s=%e' timeout 45s build/native-call measure bench benchmark "127.0.0.1:$port" "$mode" "$count" "$width" "$bytes"
    printf 'server after workload:\n'
    grep -E '^(VmRSS|VmHWM|Threads):' "/proc/$server_pid/status"
    kill "$server_pid"
    wait "$server_pid" 2>/dev/null || :
    server_pid=
done
