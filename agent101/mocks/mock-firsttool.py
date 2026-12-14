from pprint import pprint
from types import SimpleNamespace
from unittest.mock import Mock, patch

import research

client = Mock()
client.responses.create.side_effect = [
    SimpleNamespace(
        status="completed",
        id="resp_123",
        output=[
            SimpleNamespace(
                type="function_call",
                name="look_up_research_note",
                arguments='{"topic": "confounding"}',
                call_id="call_123",
            )
        ],
    ),
    SimpleNamespace(
        status="completed",
        output=[],
        output_text="Consider factors that could affect both the intervention and the outcome.",
    ),
]

with patch("builtins.input", side_effect=["Look up confounding.", "/exit"]):
    research.chat(client, "gpt-6-luna")

calls = client.responses.create.call_args_list
for number, call in enumerate(calls, start=1):
    print(f"\nCall {number}")
    pprint(call.kwargs["input"])