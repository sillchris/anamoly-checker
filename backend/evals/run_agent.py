"""Run an LLM agent against the MCP server and score it on the eval questions.

From backend/, with the database up, the venv active, Ollama running and a model pulled:

    python -m evals.run_agent --model qwen3:4b

The model call is one function (see ModelFn), so another model or provider only needs
its own function with the same shape. The agent loop and scoring do not change.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import urllib.request
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from evals.eval_set import Question, build_eval_set, grade

Message = dict[str, Any]
# A model takes the conversation and the tool definitions and returns the next message.
ModelFn = Callable[[list[Message], list[Message]], Message]
# Calls one MCP tool by name and returns its output as text.
CallTool = Callable[[str, dict[str, Any]], Awaitable[str]]

SYSTEM_PROMPT = (
    "You are a ledger analyst. Use the tools to answer questions about payments. "
    "Never guess numbers, ids or vendor names: get them from a tool. "
    "If a tool returns an error, read it and try again with corrected arguments. "
    "Answer briefly and include the specific transaction ids, vendors and amounts."
)
MAX_TOOL_OUTPUT = 6000
NO_THINK_SWITCH = " /no_think"  # Qwen3's own switch for skipping its reasoning phase


@dataclass
class Run:
    answer: str = ""
    tools_called: list[str] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)  # name and arguments sent
    steps: int = 0
    stop_reason: str = "answered"
    meta: list[dict[str, Any]] = field(
        default_factory=list
    )  # per model call, if the model gives it


def ollama_chat(
    model: str,
    host: str = "http://localhost:11434",
    num_ctx: int = 8192,
    num_predict: int = 2048,
) -> ModelFn:
    """Build a ModelFn that talks to a local Ollama server.

    num_ctx is the context window. Ollama's default is small, and the tool descriptions
    plus a few tool results can fill it, at which point the oldest text is silently dropped.
    num_predict caps one reply so a model that rambles cannot run for minutes.
    """

    def chat(messages: list[Message], tools: list[Message]) -> Message:
        body = json.dumps(
            {
                "model": model,
                "messages": messages,
                "tools": tools,
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_ctx": num_ctx, "num_predict": num_predict},
            }
        ).encode()
        request = urllib.request.Request(
            f"{host}/api/chat", data=body, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=600) as response:
            data = json.load(response)
        reply: Message = data["message"]
        reply["_meta"] = {
            "done_reason": data.get("done_reason"),  # "length" means the reply was cut off
            "thinking_chars": len(reply.get("thinking") or ""),
            "prompt_tokens": data.get("prompt_eval_count"),
            "reply_tokens": data.get("eval_count"),
        }
        return reply

    return chat


def clean_answer(text: str) -> str:
    """Drop any <think> block a reasoning model leaves in its answer."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _arguments(raw: Any) -> dict[str, Any]:
    """Tool arguments as a dict, without the nulls small models like to send for optional fields."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if v is not None}


async def run_agent(
    prompt: str,
    chat: ModelFn,
    call_tool: CallTool,
    tools: list[Message],
    max_steps: int = 8,
    system_prompt: str = SYSTEM_PROMPT,
) -> Run:
    """Let the model call tools until it answers, or until max_steps model calls are used."""
    messages: list[Message] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]
    run = Run()
    for _ in range(max_steps):
        run.steps += 1
        reply = dict(await asyncio.to_thread(chat, messages, tools))
        meta = reply.pop("_meta", None)  # keep our bookkeeping out of the conversation
        if meta:
            run.meta.append(meta)
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        if not calls:
            run.answer = clean_answer(reply.get("content") or "")
            return run
        for call in calls:
            function = call.get("function", {})
            name = str(function.get("name", ""))
            run.tools_called.append(name)
            arguments = _arguments(function.get("arguments"))
            run.calls.append({"name": name, "arguments": arguments})
            try:
                output = await call_tool(name, arguments)
            except Exception as exc:  # let the model see the failure and recover
                output = f"Error: {exc}"
            messages.append(
                {"role": "tool", "tool_name": name, "content": output[:MAX_TOOL_OUTPUT]}
            )
    run.stop_reason = "max_steps"
    return run


def tool_definitions(mcp_tools: Any) -> list[Message]:
    """Convert MCP tool descriptions to the function format Ollama expects."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                # inputSchema in mcp 1.x, input_schema in 2.x.
                "parameters": getattr(tool, "inputSchema", None) or tool.input_schema,
            },
        }
        for tool in mcp_tools
    ]


def summarize(results: list[dict[str, Any]]) -> str:
    lines = [f"{'question':<22} {'result':<6} {'tools':<5} {'steps':>5} {'secs':>6}"]
    for r in results:
        verdict = "PASS" if r["passed"] else "FAIL"
        tool = "ok" if r["tool_ok"] else "miss"
        lines.append(f"{r['id']:<22} {verdict:<6} {tool:<5} {r['steps']:>5} {r['seconds']:>6.1f}")
    passed = sum(1 for r in results if r["passed"])
    lines.append(f"\n{passed}/{len(results)} passed")
    return "\n".join(lines)


async def evaluate(
    questions: list[Question], chat: ModelFn, max_steps: int, system_prompt: str = SYSTEM_PROMPT
) -> list[dict[str, Any]]:
    # Imported here so the grading code and tests work without the mcp package installed.
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(
        command=sys.executable, args=["-m", "app.mcp_server"], env=dict(os.environ)
    )
    results: list[dict[str, Any]] = []
    async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = tool_definitions((await session.list_tools()).tools)

        async def call_tool(name: str, arguments: dict[str, Any]) -> str:
            result = await session.call_tool(name, arguments)
            text = "\n".join(c.text for c in result.content if hasattr(c, "text"))
            # The attribute is isError in mcp 1.x and is_error in 2.x.
            failed = getattr(result, "isError", getattr(result, "is_error", False))
            return f"Error: {text}" if failed else text

        for question in questions:
            started = time.monotonic()
            run = await run_agent(question.prompt, chat, call_tool, tools, max_steps, system_prompt)
            g = grade(question, run.answer, run.tools_called)
            results.append(
                {
                    "id": question.id,
                    "prompt": question.prompt,
                    "passed": g.passed,
                    "answer_ok": g.answer_ok,
                    "tool_ok": g.tool_ok,
                    "tools_called": run.tools_called,
                    "calls": run.calls,
                    "steps": run.steps,
                    "stop_reason": run.stop_reason,
                    "seconds": round(time.monotonic() - started, 1),
                    "answer": run.answer,
                    "meta": run.meta,
                }
            )
            print(f"{question.id}: {'PASS' if g.passed else 'FAIL'}", flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen3:4b")
    parser.add_argument("--host", default="http://localhost:11434")
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument("--num-ctx", type=int, default=8192, help="context window in tokens")
    parser.add_argument("--label", help="added to the results file name (default: a timestamp)")
    parser.add_argument(
        "--allow-thinking", action="store_true", help="do not send Qwen3's /no_think switch"
    )
    parser.add_argument("--only", nargs="*", help="run just these question ids")
    parser.add_argument("--out", type=Path, help="where to write the JSON results")
    args = parser.parse_args()

    questions = build_eval_set()
    if args.only:
        questions = [q for q in questions if q.id in args.only]
    label = args.label or datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or Path("evals/results") / f"{args.model.replace(':', '-')}-{label}.json"

    system_prompt = SYSTEM_PROMPT
    if "qwen3" in args.model and not args.allow_thinking:
        system_prompt += NO_THINK_SWITCH

    chat = ollama_chat(args.model, args.host, num_ctx=args.num_ctx)
    results = asyncio.run(evaluate(questions, chat, args.max_steps, system_prompt))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"model": args.model, "num_ctx": args.num_ctx, "results": results}, indent=2)
    )
    print("\n" + summarize(results))
    print(f"\nFull answers saved to {out}")


if __name__ == "__main__":
    main()
