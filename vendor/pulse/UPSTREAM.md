# Pulse source dependency

Upstream: https://github.com/rbobillot/pulse
Revision: `38cfe56e596004351f4e5617a311ed11f909d09c` (v0.6.0).
MIT license, see LICENSE. The four production Blood files are unchanged from
that revision. The local manifest explicitly bounds capabilities. This is an
optional source dependency, not a Vasweft implementation or fork of its engine.
Using a workspace member makes native builds reproducible offline with the
pinned 0.0.29 compiler. Upstream's test suite is not part of this workspace;
the reference application tests the selected API and actual composition.
