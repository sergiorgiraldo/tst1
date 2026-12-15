from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import research

text = "The city published an evaluation."
text_part = NS(
    type="output_text",
    text=text,
    annotations=[
        NS(
            type="url_citation",
            title="City cycling evaluation",
            url="https://example.com",
            start_index=0,
            end_index=len(text),
        )
    ],
)

response = NS(
    status="completed",
    output_text=text,
    output=[
        NS(type="web_search_call", id="ws_1", status="completed"),
        NS(type="message", role="assistant", content=[text_part]),
    ],
)

assert research.extract_citations(response) == [
    ("City cycling evaluation", "https://example.com")
]

client = Mock()
client.responses.create.return_value = response
stdout = StringIO()
argv = ["research.py", "--model", "gpt-6-luna", "--web", "Find a cycling evaluation."]
with patch.dict("os.environ", {"OPENAI_API_KEY": "mock-key"}), \
     patch.object(research, "OpenAI", return_value=client), \
     patch("sys.argv", argv), redirect_stdout(stdout):
    research.main()

client.responses.create.assert_called_once()
request = client.responses.create.call_args.kwargs
assert request["input"] == "Find a cycling evaluation."
assert request["tools"] == [{"type": "web_search"}]
assert request["tool_choice"] == "required"
assert request["max_tool_calls"] == 1
assert stdout.getvalue() == (
    f"{text}\n\nSources\n- City cycling evaluation — https://example.com\n"
)

text_part.annotations = []
assert research.extract_citations(response) == []
print("One-shot web search, citation output, and no-citation checks passed.")
