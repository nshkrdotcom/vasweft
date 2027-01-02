# Independent bounded batch dispatcher

This is a separate Blood workspace template, not a member of the Vasweft
workspace. Its application depends on just two packages: the optional Pulse
engine and Vasweft's execution policy. It imports no Vasweft example, network,
serialization, identity or topology package. A typed batch operation may be
rejected by the application (job size or exhausted budget), independently of
mailbox admission and caller cancellation. The application selects one fresh
replacement on exhaustion; no jobs are replayed.

Blood 0.0.30 requires `.Path` dependencies to resolve to members of a common
workspace. To consume the exact source packages from a Vasweft checkout, copy
only the selected packages into a fresh workspace. From the checkout root:

```sh
consumer=$(mktemp -d)
cp -a examples/dispatch/. "$consumer/"
mkdir "$consumer/deps"
cp -a vendor/pulse packages/vasweft-execution "$consumer/deps/"
(cd "$consumer" && blood check && blood build dispatch.main -o dispatch && ./dispatch)
```

`workspace.blood` pins 0.0.30 and declares the three members. The application
manifest grants Scheduler to each dependency and Stdio only to the application.
This works offline using the installed pinned toolchain. It is source-based
consumption; no package registry publication or remote Git dependency has been
established by this example.

`pulse.Ref.try_ask` uses the existing linear `Reply` mechanism with immediate
admission. `Full`, `Closed` and `CancelledBeforeAdmission` indicate no accepted
job. `AfterAdmission(reason)` indicates an unanswered admitted job; the caller
must not assume that it was never executed. An application `Receipt.Rejected`
is a confirmed application result, not an admission rejection. Replacement
policy operates on joined incarnations, not outstanding requests.
