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


def respond(client: OpenAI, model: str, prompt: str | ResponseInputParam):
    return client.responses.create(
        model=model,
        instructions=INSTRUCTIONS,
        input=prompt,
        max_output_tokens=600,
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


def chat(client: OpenAI, model: str) -> None:
    history: ResponseInputParam = []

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
    args = parser.parse_args()

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        env_file = Path(__file__).resolve().with_name(".env")
        api_key = dotenv_values(env_file, interpolate=False).get("OPENAI_API_KEY")
    if not api_key:
        parser.error("Set OPENAI_API_KEY in the environment or in .env next to research.py.")

    client = OpenAI(api_key=api_key)
    if args.question is None:
        chat(client, args.model)
    else:
        print(respond(client, args.model, args.question).output_text)


if __name__ == "__main__":
    main()
