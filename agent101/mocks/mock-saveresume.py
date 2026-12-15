from pathlib import Path
from pprint import pprint
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import research


def run_chat(lines, reply, *args):
    client = Mock()
    client.responses.create.return_value = SimpleNamespace(
        status="completed", output=[], output_text=reply
    )
    argv = ["research.py", "--model", "gpt-6-luna", *args]

    with (
        patch("sys.argv", argv),
        patch.dict("os.environ", {"OPENAI_API_KEY": "mock-key"}),
        patch.object(research, "OpenAI", return_value=client),
        patch("builtins.input", side_effect=lines),
    ):
        research.main()

    client.responses.create.assert_called_once()
    return client.responses.create.call_args_list[0].kwargs


with TemporaryDirectory() as folder:
    file = str(Path(folder) / "bike-lanes.json")
    question = "Which metric should I track?"
    answer = "Track injuries per cycling trip."
    follow_up = "How do I measure the first metric?"

    run_chat([question, f"/save {file}", "/exit"], answer)
    request = run_chat([follow_up, "/exit"], "Count cycling trips.", "--resume", file)

    pprint(request["input"])
    assert request["input"] == [
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer},
        {"role": "user", "content": follow_up},
    ]
    assert request["max_output_tokens"] == 600