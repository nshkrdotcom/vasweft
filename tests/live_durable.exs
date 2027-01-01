# Independent stock OTP client of the durable runtime projection.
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
    5000 -> raise "durable projection timeout"
  end
end
command = fn key, data -> <<"VDC1", 0x56574A4F42530001::64, 8::64, 19::64, 7::64, key::64, data::binary>> end
receipt = fn code, replay, sequence, data -> <<"VDR1", code, replay, sequence::64, data::binary>> end
{:resolved, ref} = call.(:resolve, ["jobs"])
expected = receipt.(0, 0, 1, "queued")
{:ok, ^expected} = call.(:call, [ref, command.(1, "submit compile sources")])
{"ok 1 replay queued\n", 0} = System.cmd(bin, ["durable-call", "otp-reader", "durable", address, "8", "19", "7", "1", "submit compile sources"])
{"ok 2 new 1 sources\n", 0} = System.cmd(bin, ["durable-call", "otp-worker", "durable", address, "8", "19", "7", "2", "claim compile worker"])
expected = receipt.(0, 1, 2, "1 sources")
{:ok, ^expected} = call.(:call, [ref, command.(2, "claim compile worker")])
expected = receipt.(2, 0, 0, "")
{:application_error, ^expected} = call.(:call, [ref, command.(2, "claim compile other")])
expected = receipt.(0, 0, 3, "done")
{:ok, ^expected} = call.(:call, [ref, command.(3, "finish compile worker 1 artifacts")])
{"ok 4 new done worker 1 artifacts\n", 0} = System.cmd(bin, ["durable-call", "otp-reader", "durable", address, "8", "19", "7", "4", "get compile"])
IO.puts("OTP shared durable job stream and exact replay OK")
