# Stock OTP acceptor for the one-shot native Blood probe. No BEAM-side connect.
expected_node = System.fetch_env!("SHUNT_OUTBOUND_NODE") |> String.to_atom()
expected_text = System.fetch_env!("SHUNT_OUTBOUND_TEXT")
true = Process.register(self(), :vasweft_probe)
IO.puts("VASWEFT_OUTBOUND_READY")

receive do
  {:shunt, :echo, from, ^expected_text} when is_pid(from) ->
    unless node(from) == expected_node and expected_node in Node.list(:hidden) do
      raise "expected a hidden connection initiated by the Blood peer"
    end
    true = :erlang.monitor_node(expected_node, true)
    send(from, {:shunt, :echo_reply, expected_text})
    IO.puts("OTP outbound echo OK")
  other -> raise "unexpected outbound message: #{inspect(other)}"
after
  15000 -> raise "outbound echo timeout"
end

receive do
  {:nodedown, ^expected_node} -> IO.puts("OTP outbound nodedown OK")
after
  15000 -> raise "outbound nodedown timeout"
end
