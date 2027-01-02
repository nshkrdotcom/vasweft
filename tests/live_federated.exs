# Independent stock OTP consumer of the real native/ETF shared service host.
target = System.fetch_env!("SHUNT_TARGET") |> String.to_atom()
bin = System.fetch_env!("VASWEFT_RUNTIME_BIN")
address = System.fetch_env!("VASWEFT_NATIVE_ADDRESS")
true = :net_kernel.hidden_connect_node(target)
call = fn verb, args ->
  tag = :crypto.strong_rand_bytes(12)
  send({:vasweft, target}, List.to_tuple([:vasweft, verb, self(), tag | args]))
  receive do
    {:vasweft, ^tag, status, payload} -> {status, payload}
  after
    5000 -> raise "federated reply timeout"
  end
end
{:resolved, ref} = call.(:resolve, ["ledger"])
# The OTP binary is not UTF-8; the same native call path reads it verbatim.
projected = <<0, 255, 32, 10, 128, 65>>
{:ok, "stored"} = call.(:call, [ref, "put otp " <> projected])
expected = "ok " <> projected <> "\n"
{^expected, 0} = System.cmd(bin, ["call", "otp-reader", "federated", address, "ledger", "get otp"])
{"ok stored\n", 0} = System.cmd(bin, ["call", "otp-writer", "federated", address, "ledger", "put otp native"])
{:ok, "native"} = call.(:call, [ref, "get otp"])
<<header::binary-size(4), inc, rest::binary>> = ref
obsolete = <<header::binary, :erlang.bxor(inc, 1), rest::binary>>
{:stale, ""} = call.(:call, [obsolete, "delete otp"])
{:rejected, ""} = call.(:resolve, ["unknown"])
{:application_error, "not found"} = call.(:call, [ref, "get missing"])
{:ok, "native"} = call.(:call, [ref, "get otp"])
{:resolved, sibling} = call.(:resolve, ["staging"])
true = sibling != ref
{:application_error, "not found"} = call.(:call, [sibling, "get otp"])
{:ok, "stored"} = call.(:call, [sibling, "put otp sibling"])
{"ok sibling\n", 0} = System.cmd(bin, ["call", "otp-sibling-reader", "federated", address, "staging", "get otp"])
{"ok stored\n", 0} = System.cmd(bin, ["call", "otp-sibling-writer", "federated", address, "staging", "put otp staged"])
{:ok, "staged"} = call.(:call, [sibling, "get otp"])
{:ok, "native"} = call.(:call, [ref, "get otp"])
# Select a new resource generation without closing either projection. The
# orchestration peer owns the local control pipe, not the OTP caller.
IO.puts("OTP shared native ledger, exact reference and typed outcomes OK; independent pooled sibling OK")
"replaced\n" = IO.gets("")
{:stale, ""} = call.(:call, [ref, "delete otp"])
{:resolved, fresh} = call.(:resolve, ["ledger"])
true = fresh != ref
{:application_error, "not found"} = call.(:call, [fresh, "get otp"])
{:resolved, ^sibling} = call.(:resolve, ["staging"])
{:ok, "staged"} = call.(:call, [sibling, "get otp"])
{"ok stored\n", 0} = System.cmd(bin, ["call", "otp-fresh-writer", "federated", address, "ledger", "put otp fresh"])
{:ok, "fresh"} = call.(:call, [fresh, "get otp"])
# Retain a native exact reference so a later native connection must actually
# complete a rejected invocation, not just fail to connect or resolve.
{encoded, 0} = System.cmd(bin, ["ref", "otp-lifecycle", "federated", address, "ledger"])
[high, low, generation] = String.split(encoded)
:erlang.monitor_node(target, true)
IO.puts("OTP replacement fenced old generation; fresh state and sibling OK")
"quiesced\n" = IO.gets("")
{:rejected, ""} = call.(:resolve, ["ledger"])
{:rejected, ""} = call.(:call, [fresh, "delete otp"])
{"rejected \n", 0} = System.cmd(bin, ["invoke-ref", "otp-lifecycle", "federated", address, "ledger", high, low, generation, "delete otp"])
IO.puts("OTP federation waiting for Shunt down")
receive do
  {:nodedown, ^target} -> :ok
after
  5000 -> raise "federated Shunt down timeout"
end
{"rejected \n", 0} = System.cmd(bin, ["invoke-ref", "otp-lifecycle", "federated", address, "ledger", high, low, generation, "delete otp"])
IO.puts("OTP federation nodedown; native admission still closed")
