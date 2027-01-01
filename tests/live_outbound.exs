# Stock OTP acceptor for the bounded native Blood probe. No BEAM-side connect.
expected_node = System.fetch_env!("SHUNT_OUTBOUND_NODE") |> String.to_atom()
expected_text = System.fetch_env!("SHUNT_OUTBOUND_TEXT")
count = System.get_env("SHUNT_PROBE_COUNT", "1") |> String.to_integer()
true = count in 1..32
true = Process.register(self(), :vasweft_probe)
IO.puts("VASWEFT_OUTBOUND_READY")

_seen = Enum.reduce(1..count, MapSet.new(), fn index, seen ->
  receive do
    {:shunt, :echo, from, ^expected_text} when is_pid(from) ->
      unless node(from) == expected_node and expected_node in Node.list(:hidden) do
        raise "expected a hidden connection initiated by the Blood peer"
      end
      if MapSet.member?(seen, from), do: raise("synthetic PID reused")
      if index == 1 do
        true = :erlang.monitor_node(expected_node, true)
      end
      # Deliver replies to previous synthetic PIDs with exactly the same
      # payload. Only the current PID is eligible to complete this exchange.
      Enum.each(seen, fn previous -> send(previous, {:shunt, :echo_reply, expected_text}) end)
      send(from, {:shunt, :echo_reply, expected_text})
      IO.puts("OTP outbound echo OK (#{index}/#{count})")
      MapSet.put(seen, from)
    other -> raise "unexpected outbound message: #{inspect(other)}"
  after
    15000 -> raise "outbound echo timeout"
  end
end)
IO.puts("OTP outbound #{count} distinct PID(s) OK")

receive do
  {:nodedown, ^expected_node} -> IO.puts("OTP outbound nodedown OK")
after
  15000 -> raise "outbound nodedown timeout"
end
