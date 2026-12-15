import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import dotenv_values
from openai import APIError, OpenAI, omit
from openai.types.responses import FunctionToolParam, Response, ResponseInputParam


INSTRUCTIONS = (
    "Write a short research brief. Identify important uncertainties "
    "and claims that need verification. Do not invent citations."
)


MAX_TOOL_LOOKUPS = 2
DEFAULT_SESSION_FILE = "research-session.json"

RESEARCH_NOTES = {
    "comparison_group": (
        "Choose comparison sites with similar baseline trends. Check for changes "
        "that could affect the comparison, such as construction or diverted traffic."
    ),
    "exposure": (
        "Pair incident counts with a measure of exposure, such as trips or distance "
        "traveled. Report both counts and rates."
    ),
    "confounding": (
        "relations between variables"
    )
}
LOOK_UP_NOTE: FunctionToolParam = {
    "type": "function",
    "name": "look_up_research_note",
    "description": "Retrieve a local methods note on comparison groups or exposure.",
    "parameters": {
        "type": "object",
        "properties": {"topic": {"type": "string", "enum": list(RESEARCH_NOTES)}},
        "required": ["topic"],
        "additionalProperties": False,
    },
    "strict": True,
}


def extract_citations(response: Response) -> list[tuple[str, str]]:
    citations: list[tuple[str, str]] = []
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            if part.type != "output_text":
                continue
            for annotation in part.annotations:
                if annotation.type == "url_citation":
                    citations.append((annotation.title, annotation.url))
    return citations


def respond(client: OpenAI, model: str, prompt: str, *, web: bool = False) -> Response:
    return client.responses.create(
        model=model,
        instructions=INSTRUCTIONS,
        input=prompt,
        max_output_tokens=600,
        tools=[{"type": "web_search"}] if web else omit,
        tool_choice="required" if web else omit,
        max_tool_calls=1 if web else omit,
    )


def respond_with_tool(client: OpenAI, model: str, prompt: ResponseInputParam) -> Response:
    request_input = prompt
    previous_response_id = None
    lookups_used = 0

    while True:
        tools_enabled = lookups_used < MAX_TOOL_LOOKUPS
        response = client.responses.create(
            model=model,
            instructions=INSTRUCTIONS,
            input=request_input,
            previous_response_id=previous_response_id or omit,
            max_output_tokens=600,
            tools=[LOOK_UP_NOTE] if tools_enabled else [],
            parallel_tool_calls=False if tools_enabled else omit,
        )
        if response.status != "completed" or not tools_enabled:
            return response

        call = next((item for item in response.output if item.type == "function_call"), None)
        if call is None:
            return response

        try:
            arguments = json.loads(call.arguments)
            topic = arguments.get("topic") if isinstance(arguments, dict) else None
        except json.JSONDecodeError:
            topic = None

        if (
            call.name == LOOK_UP_NOTE["name"]
            and isinstance(topic, str)
            and topic in RESEARCH_NOTES
        ):
            result = {"note": RESEARCH_NOTES[topic]}
        else:
            result = {"error": "Unsupported tool or topic."}

        request_input = [
            {
                "type": "function_call_output",
                "call_id": call.call_id,
                "output": json.dumps(result),
            }
        ]
        previous_response_id = response.id
        lookups_used += 1


def load_history(path: Path) -> ResponseInputParam:
    saved = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(saved, list) or len(saved) % 2:
        raise ValueError("Expected a JSON list of complete user and assistant exchanges.")

    history: ResponseInputParam = []
    for index, message in enumerate(saved):
        role = "user" if index % 2 == 0 else "assistant"
        if (
            not isinstance(message, dict)
            or message.get("role") != role
            or not isinstance(message.get("content"), str)
            or not message["content"].strip()
        ):
            raise ValueError(f"Expected a nonempty {role} message at position {index + 1}.")
        history.append({"role": role, "content": message["content"]})
    return history


def save_history(path: Path, history: ResponseInputParam) -> None:
    data = json.dumps(history, ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8") as file:
        file.write(data)


def chat(
    client: OpenAI, model: str, initial_history: ResponseInputParam | None = None
) -> None:
    history = list(initial_history or [])

    while True:
        try:
            question = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return

        if question == "/exit":
            return
        if question == "/reset":
            history.clear()
            print("Ready for a fresh start")
            continue
        if not question:
            continue

        command, *arguments = question.split(maxsplit=1)
        if command == "/save":
            path = Path(arguments[0] if arguments else DEFAULT_SESSION_FILE)
            try:
                save_history(path, history)
            except FileExistsError:
                print(f"{path} already exists. Choose another filename with /save.", file=sys.stderr)
            except (OSError, ValueError) as error:
                print(f"Could not save chat: {error}", file=sys.stderr)
            else:
                print(f"Saved chat to {path}")
            continue

        pending: ResponseInputParam = [*history, {"role": "user", "content": question}]
        try:
            response = respond_with_tool(client, model, pending)
        except APIError as error:
            print(f"Request failed ({type(error).__name__}).", file=sys.stderr)
            continue

        if response.status != "completed" or not response.output_text.strip():
            print("The request did not return a complete text reply.", file=sys.stderr)
            continue

        print(f"Assistant: {response.output_text}")
        history = [*pending, {"role": "assistant", "content": response.output_text}]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a short research brief.")
    parser.add_argument("question", nargs="?", help="Research question. Omit to start a chat.")
    parser.add_argument("--model", required=True, help="Model ID available to your API project")
    parser.add_argument("--web", action="store_true", help="Search the web for a one-shot question.")
    parser.add_argument("--resume", type=Path, metavar="FILE", help="Resume a saved chat.")
    args = parser.parse_args()
    if args.web and args.question is None:
        parser.error("--web requires a one-shot question.")
    if args.resume is not None and args.question is not None:
        parser.error("--resume starts an interactive chat. Omit the question.")

    initial_history: ResponseInputParam = []
    if args.resume is not None:
        try:
            initial_history = load_history(args.resume)
        except (OSError, ValueError) as error:
            parser.error(f"Could not resume chat: {error}")

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        env_file = Path(__file__).resolve().with_name(".env")
        api_key = dotenv_values(env_file, interpolate=False).get("OPENAI_API_KEY")
    if not api_key:
        parser.error("Set OPENAI_API_KEY in the environment or in .env next to research.py.")

    client = OpenAI(api_key=api_key)
    if args.question is None:
        chat(client, args.model, initial_history)
    else:
        response = respond(client, args.model, args.question, web=args.web)
        print(response.output_text)

        if args.web:
            citations = extract_citations(response)
            if citations:
                print("\nSources")
                for title, url in citations:
                    print(f"- {title} — {url}")


if __name__ == "__main__":
    main()
