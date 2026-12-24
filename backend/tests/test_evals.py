import asyncio
from typing import Any

import pytest

from evals.eval_set import DATA_DIR, Question, _id, build_eval_set, grade
from evals.run_agent import clean_answer, run_agent

Message = dict[str, Any]


def test_grade_requires_every_all_of_pattern():
    q = Question("q", "?", ("find_duplicates",), all_of=(r"Maple", r"\b2\b"))

    assert grade(q, "Maple Maintenance has 2", ["find_duplicates"]).passed
    assert not grade(q, "Maple Maintenance has 3", ["find_duplicates"]).answer_ok


def test_grade_any_of_and_none_of():
    q = Question("q", "?", ("find_duplicates",), any_of=(r"\bnone\b", r"\bno\b"), none_of=(r"42",))

    assert grade(q, "There are none", ["find_duplicates"]).answer_ok
    assert not grade(q, "There are none, but 42 exist", ["find_duplicates"]).answer_ok
    assert not grade(q, "Plenty", ["find_duplicates"]).answer_ok


def test_a_right_answer_without_a_tool_call_does_not_pass():
    q = Question("q", "?", ("find_duplicates",), all_of=(r"\b8\b",))

    result = grade(q, "8", [])

    assert result.answer_ok
    assert not result.tool_ok
    assert not result.passed


def test_empty_answer_never_passes_a_question_that_expects_something():
    q = Question("q", "?", ("find_duplicates",), any_of=(r"\bno\b",))

    assert not grade(q, "", ["find_duplicates"]).answer_ok


def test_id_patterns_do_not_match_inside_other_numbers():
    q = Question("q", "?", ("find_duplicates",), none_of=(_id(5),))

    assert grade(q, "transactions 1500, 25.50 and 1,005", ["find_duplicates"]).answer_ok
    assert not grade(q, "transaction 5 is a duplicate", ["find_duplicates"]).answer_ok
    assert not grade(q, "ids: 3, 5, 9", ["find_duplicates"]).answer_ok
    assert not grade(q, '{"id": 5, "rule": "duplicate"}', ["find_duplicates"]).answer_ok


@pytest.mark.skipif(not (DATA_DIR / "planted_anomalies.csv").exists(), reason="no sample data")
def test_eval_set_builds_from_the_sample_data():
    questions = build_eval_set()

    assert len(questions) == 13
    assert len({q.id for q in questions}) == len(questions)
    assert all(q.prompt and q.expected_tools for q in questions)
    assert all(q.all_of or q.any_of for q in questions)


@pytest.mark.skipif(not (DATA_DIR / "planted_anomalies.csv").exists(), reason="no sample data")
def test_known_answers_pass_and_wrong_ones_fail():
    by_id = {q.id: q for q in build_eval_set()}

    assert grade(by_id["vendor_count"], "There are 17 vendors.", ["list_vendors"]).passed
    assert not grade(by_id["vendor_count"], "There are 16 vendors.", ["list_vendors"]).passed
    assert grade(by_id["duplicate_count"], "8 duplicates", ["find_duplicates"]).passed
    assert grade(by_id["benford_find_vendor"], "Fabrico Supplies", ["run_benford_test"]).passed
    assert not grade(by_id["benford_find_vendor"], "Atlas Freight", ["run_benford_test"]).passed
    assert grade(by_id["round_count"], "There are 12 round payments", ["find_round_numbers"]).passed
    assert grade(by_id["duplicate_vendor"], "Maple Maintenance, 2", ["find_duplicates"]).passed
    assert grade(
        by_id["unknown_vendor"], "That vendor does not exist in the ledger.", ["list_vendors"]
    ).passed


def tool_call(name: str, **arguments: Any) -> Message:
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": name, "arguments": arguments}}],
    }


def scripted_model(replies: list[Message]):
    queue = list(replies)

    def chat(messages: list[Message], tools: list[Message]) -> Message:
        return queue.pop(0)

    return chat


def test_agent_calls_a_tool_then_answers():
    seen: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(name: str, arguments: dict[str, Any]) -> str:
        seen.append((name, arguments))
        return '{"total_flagged": 8}'

    chat = scripted_model(
        [
            tool_call("find_duplicates", vendor=None, limit=5),
            {"role": "assistant", "content": "<think>hmm</think>There are 8."},
        ]
    )
    run = asyncio.run(run_agent("How many?", chat, call_tool, tools=[]))

    assert run.answer == "There are 8."
    assert run.tools_called == ["find_duplicates"]
    assert run.steps == 2
    assert run.stop_reason == "answered"
    assert seen == [("find_duplicates", {"limit": 5})]  # None arguments are dropped


def test_agent_sees_tool_errors_and_can_recover():
    outputs: list[str] = []

    async def call_tool(name: str, arguments: dict[str, Any]) -> str:
        raise ValueError("Unknown vendor 'Acme'. Call list_vendors")

    def chat(messages: list[Message], tools: list[Message]) -> Message:
        if messages[-1]["role"] == "tool":
            outputs.append(messages[-1]["content"])
            return {"role": "assistant", "content": "That vendor is unknown."}
        return tool_call("find_outliers", vendor="Acme")

    run = asyncio.run(run_agent("Acme?", chat, call_tool, tools=[]))

    assert run.answer == "That vendor is unknown."
    assert outputs and outputs[0].startswith("Error: Unknown vendor")


def test_agent_stops_after_max_steps():
    async def call_tool(name: str, arguments: dict[str, Any]) -> str:
        return "{}"

    def chat(messages: list[Message], tools: list[Message]) -> Message:
        return tool_call("list_vendors")

    run = asyncio.run(run_agent("loop", chat, call_tool, tools=[], max_steps=3))

    assert run.answer == ""
    assert run.tools_called == ["list_vendors"] * 3
    assert run.steps == 3
    assert run.stop_reason == "max_steps"


def test_clean_answer_strips_think_blocks():
    assert clean_answer("<think>a\nb</think>\nHello") == "Hello"


def test_agent_records_model_metadata_without_sending_it_back():
    sent: list[list[Message]] = []

    async def call_tool(name: str, arguments: dict[str, Any]) -> str:
        return "{}"

    def chat(messages: list[Message], tools: list[Message]) -> Message:
        sent.append([dict(m) for m in messages])
        if len(sent) == 1:
            return {**tool_call("list_vendors"), "_meta": {"done_reason": "stop"}}
        return {"role": "assistant", "content": "done", "_meta": {"done_reason": "length"}}

    run = asyncio.run(run_agent("q", chat, call_tool, tools=[]))

    assert [m["done_reason"] for m in run.meta] == ["stop", "length"]
    assert all("_meta" not in m for call in sent for m in call)


def test_agent_uses_the_system_prompt_it_is_given():
    seen: list[str] = []

    async def call_tool(name: str, arguments: dict[str, Any]) -> str:
        return "{}"

    def chat(messages: list[Message], tools: list[Message]) -> Message:
        seen.append(messages[0]["content"])
        return {"role": "assistant", "content": "ok"}

    asyncio.run(run_agent("q", chat, call_tool, tools=[], system_prompt="custom /no_think"))

    assert seen == ["custom /no_think"]


def test_agent_records_the_arguments_it_sent():
    async def call_tool(name: str, arguments: dict[str, Any]) -> str:
        return "{}"

    chat = scripted_model(
        [
            tool_call("find_duplicates", start_date="2025-07-01", limit=None),
            {"role": "assistant", "content": "done"},
        ]
    )
    run = asyncio.run(run_agent("q", chat, call_tool, tools=[]))

    assert run.calls == [{"name": "find_duplicates", "arguments": {"start_date": "2025-07-01"}}]
