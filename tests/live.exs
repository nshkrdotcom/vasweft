# Real OTP acceptance test. Run via python3 tests/live.py, or manually with
# SHUNT_TARGET set and the echo executable already listening.
target = System.fetch_env!("SHUNT_TARGET") |> String.to_atom()

unless :net_kernel.hidden_connect_node(target) == true do
  raise "hidden node handshake failed: #{inspect(target)}"
end

unless target in Node.list(:hidden) do
  raise "expected a hidden node"
end

:erlang.monitor_node(target, true)
send({:echo, target}, {:shunt, :ping, self()})
receive do
  {:shunt, :pong} -> IO.puts("OTP ping OK")
after
  5000 -> raise "ping timeout"
end

payload = %{
  "hello" => [1, -5, 3.25, true, nil, {"tuple", <<1, 2, 3>>}],
  "ref" => make_ref(),
  "pid" => self(),
  "big" => 1208925819614629174706176,
  "bits" => <<5::3>>
}
send({:echo, target}, {:shunt, :echo, self(), payload})
receive do
  {:shunt, :echo_reply, ^payload} -> IO.puts("OTP echo OK")
  other -> raise "unexpected echo: #{inspect(other)}"
after
  5000 -> raise "echo timeout"
end

# A broad but shallow term using actual OTP encoding, with ample margin
# under the local 65,536-dispatch limit. Atoms prevent STRING_EXT packing.
wide = {List.duplicate(:vasweft_item, 8192), List.duplicate(:vasweft_other, 8192)}
send({:echo, target}, {:shunt, :echo, self(), wide})
receive do
  {:shunt, :echo_reply, ^wide} -> IO.puts("OTP bounded broad term OK")
  _ -> raise "unexpected broad term reply"
after
  5000 -> raise "broad term timeout"
end

# A second application protocol uses a bare atom, not the echo convention.
send({:vasweft_info, target}, :describe)
receive do
  {:vasweft, :native, 1} -> IO.puts("OTP named handler OK")
  other -> raise "unexpected description: #{inspect(other)}"
after
  5000 -> raise "named handler timeout"
end

if System.get_env("SHUNT_EXPECT_DOWN") == "1" do
  IO.puts("VASWEFT_WAITING_FOR_DOWN")
  receive do
    {:nodedown, ^target} -> IO.puts("OTP nodedown OK")
  after
    60000 -> raise "node down timeout"
  end
end
