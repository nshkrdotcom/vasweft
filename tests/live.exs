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

if System.get_env("SHUNT_EXPECT_DOWN") == "1" do
  IO.puts("VASWEFT_WAITING_FOR_DOWN")
  receive do
    {:nodedown, ^target} -> IO.puts("OTP nodedown OK")
  after
    60000 -> raise "node down timeout"
  end
end
