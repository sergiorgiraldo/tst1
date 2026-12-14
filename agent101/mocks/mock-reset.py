from pprint import pprint
from types import SimpleNamespace
from unittest.mock import Mock, patch

import research

client = Mock()
client.responses.create.return_value = SimpleNamespace(
    status="completed",
    output=[],
    output_text="Compare injuries per cycling trip.",
)

with patch("builtins.input", side_effect=[
    "How should we measure bike-lane safety?",
    "/reset",
    "How would you measure that?",
    "/exit",
]):
    research.chat(client, "gpt-6-luna")

calls = client.responses.create.call_args_list
for number, call in enumerate(calls, start=1):
    print(f"\nCall {number}")
    pprint(call.kwargs["input"])

assert len(calls) == 2, f"Expected two API calls, got {len(calls)}"
assert calls[1].kwargs["input"] == [
    {"role": "user", "content": "How would you measure that?"}
]
print("\nReset check passed.")