# Bounded workload characterization

Build the real executables with `bash scripts/build.sh`, then on Linux run `bash scripts/measure.sh 1024 1024`. Each case starts a fresh separately running stateless echo server. All calls use an exact resolved endpoint and verify the entire reply. There is no retry or sample discard; any failed call makes the run fail. The workload caps count at 1024, width at 8 and payload at 4096 bytes. Direct mode uses width one. The optional shell wrapper uses a 2 s per-operation budget and a 45 s outer limit per client process.

Compare one fresh connection per call, a reused session at width one, and a reused session at width four. The timed interval includes local workload task allocation and invocation; direct samples include dial, hello and close. Session samples exclude the initial exact resolution and session startup (reported separately as setup). Session teardown is outside the timed interval. Percentiles are nearest-rank operation latencies and include unsuccessful operations if any. Aggregate throughput is count / total seconds only for completely verified cases. `/usr/bin/time` reports process peak resident memory; `/proc` reports server lifetime resident high-water and thread counts at idle and after the workload, not peak threads. All processes use automatic Blood worker settings. Results are local controlled loopback observations, not capacity, tail guarantees, Windows measurements or production performance claims.

## Turn 059 authoring observation

One exploratory 128-call run per mode during final build completion verified every reply. After the build and real-process/wire suites ended, the following single larger comparison used 1024 calls per mode and 1024 bytes per call. Linux x86_64, five available CPUs, pinned Blood runtime, automatic worker selection (four runnable slots and carrier limit 254). Each case had a separately started server. All 3072 calls verified exactly.

| Mechanism | Calls/s | p50 (us) | p95 (us) | Max (us) | Client peak RSS (KiB) | Server lifetime high-water RSS (KiB) | Server threads idle / after |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fresh direct, width 1 | 3303 | 293 | 427 | 1477 | 1488 | 4268 | 18 / 30 |
| Reused session, width 1 | 6828 | 141 | 209 | 550 | 1616 | 2620 | 18 / 26 |
| Reused session, width 4 | 10458 | 291 | 696 | 2446 | 1872 | 2744 | 18 / 28 |

Totals respectively 309.979, 149.962 and 97.919 ms; setup respectively 1.106, 1.300 and 0.921 ms. The reused width-four stream completed more work per wall second in this run at higher individual tail latency than the serial reused stream. This compares mechanisms, not improvements against a historical baseline. Short local workloads and RSS high-water snapshots do not establish sustained saturation, memory scaling, production limits or cross-host capacity. No timing threshold was used for acceptance.
