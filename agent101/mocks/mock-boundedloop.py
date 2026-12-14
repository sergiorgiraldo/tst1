from pprint import pprint
from types import SimpleNamespace
from unittest.mock import Mock, patch

import research

client = Mock()
client.responses.create.side_effect = [
    SimpleNamespace(
        status="completed",
        id="resp_1",
        output=[
            SimpleNamespace(
                type="function_call",
                name="look_up_research_note",
                arguments='{"topic": "exposure"}',
                call_id="call_exposure",
            )
        ],
    ),
    SimpleNamespace(
        status="completed",
        id="resp_2",
        output=[
            SimpleNamespace(
                type="function_call",
                name="look_up_research_note",
                arguments='{"topic": "confounding"}',
                call_id="call_confounding",
            )
        ],
    ),
    SimpleNamespace(
        status="completed",
        output=[],
        output_text="Compare injuries per trip and account for changes in nearby traffic.",
    ),
]

with patch("builtins.input", side_effect=[
    "How should I evaluate whether protected bike lanes improve safety?",
    "/exit",
]):
    research.chat(client, "gpt-6-luna")

calls = client.responses.create.call_args_list
for number, call in enumerate(calls, start=1):
    print(f"\nCall {number}")
    pprint(call.kwargs)

assert len(calls) == 3
assert calls[1].kwargs["input"][0]["call_id"] == "call_exposure"
assert calls[2].kwargs["input"][0]["call_id"] == "call_confounding"
assert not calls[2].kwargs.get("tools")