# Vasweft experiment 001

Read README.md. This is an experimental native endpoint, not a BEAM, general actor toolkit or final architecture. Pin Blood 0.0.29. Use `blood guide`, `blood map --sig` and the versioned toolchain skill before inventing APIs. Standard library supplies live/simulated networking and MD5.

Dependency direction: `echo/probe -> shunt -> vasweft -> std`; `peer -> vasweft -> std`. Never move ETF, EPMD, node names or distribution flags into Vasweft. Do not add a transport trait or actor layer merely for architectural symmetry. The shared components should be justified by at least two actual protocols.

Start by running `./scripts/build.sh`, `python3 tests/wire.py`, then `python3 tests/live.py`. The initial import passed all three on Ubuntu 26.04 WSL2 with stock OTP 29, including two simultaneous OTP peers. The outbound experiment extends the live suite to the opposite connection direction. Revalidate after changes. Do not claim a new revision passed live acceptance unless it runs. Preserve four bounded server session workers, the outbound total deadline, deadline cancellation, name reservations, failure isolation and the stock OTP 29 baseline, the local-only boundary and the independent Python oracle. Capture actual errors/transcripts, never log real cookies. Report precise observed failures and avoid calling this fully compatible.
