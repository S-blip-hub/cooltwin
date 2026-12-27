"""Ask CoolTwin a question.

    python -m assistant.ask "Which fix should I buy first with 3000 rupees a room?"
    python -m assistant.ask --passages "Can the ceiling panel drip?"      # retrieval only, no language model

Steps: retrieve passages -> refuse if the documents do not cover the question -> let the model answer from the
passages, calling the simulator when it needs numbers -> check every citation and every number in the answer.
"""
from __future__ import annotations
import argparse, json, re
from dataclasses import dataclass, field

from . import tools
from .corpus import Passage
from .llm import ChatModel, LLMError
from .retrieve import Retriever

MIN_CONFIDENCE = 0.28  # chosen on the development questions only, see evaluate.py
REFUSAL = "The CoolTwin documents do not cover that."
SYSTEM = """You answer questions about CoolTwin, a project that cools hostel rooms without air-conditioning.
Rules:
1. Use only the numbered passages and tool results. If they do not contain the answer, reply exactly: """ + REFUSAL + """
2. Put the passage number after each fact, like [2]. Write [sim] after a fact that came from a tool.
3. For "which fix", budget, cost-comparison or what-if questions, call a tool. Never estimate a number yourself.
4. Say when a figure is simulated or an estimate if the passage says so.
5. Answer in at most five sentences of plain English."""


@dataclass
class Answer:
    text: str
    passages: list[Passage]
    tool_calls: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _numbers(text: str) -> set[float]:
    text = re.sub(r"\[(?:sim|\d[\d,\s]*)\]", " ", text)  # citation marks are not figures
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    return {float(n) for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", text)}


def check(text: str, passages: list[Passage], results: list[dict], question: str = "") -> list[str]:
    """Flag citations that point nowhere and numbers that appear in neither the sources nor the question."""
    out = []
    cited = {int(n) for g in re.findall(r"\[([\d,\s]+)\]", text) for n in re.findall(r"\d+", g)}
    bad = sorted(n for n in cited if not 1 <= n <= len(passages))
    if bad:
        out.append(f"cites passages that were not supplied: {bad}")
    if not cited and "[sim]" not in text:
        out.append("no source cited")
    if "[sim]" in text and not results:
        out.append("claims a simulation that was not run")
    known = _numbers(" ".join(p.text for p in passages) + " " + json.dumps(results) + " " + question)
    loose = sorted(n for n in _numbers(text) if not any(abs(n - k) <= 0.005 * max(abs(k), 1) for k in known))
    if loose:
        out.append(f"numbers not found in the sources: {loose}")
    return out


def ask(question: str, model=None, retriever: Retriever | None = None, k: int = 8, max_rounds: int = 4) -> Answer:
    r = retriever or Retriever()
    if r.confidence(question) < MIN_CONFIDENCE:
        return Answer(REFUSAL, [])
    passages = [p for p, _ in r.search(question, k)]
    if model is None:
        return Answer("\n\n".join(f"[{i}] {p.cite}\n{p.text}" for i, p in enumerate(passages, 1)), passages)
    context = "\n\n".join(f"[{i}] ({p.cite})\n{p.text}" for i, p in enumerate(passages, 1))
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Passages:\n{context}\n\nQuestion: {question}"}]
    calls: list[dict] = []
    for turn in range(max_rounds):
        reply = model.chat(messages, tools.SCHEMAS if turn < max_rounds - 1 else None)
        if not reply.get("tool_calls"):
            break
        messages.append(reply)
        for c in reply["tool_calls"]:
            f = c["function"]
            result = tools.call(f["name"], f.get("arguments") or "{}")
            calls.append({"tool": f["name"], "arguments": f.get("arguments"), "result": result})
            messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": json.dumps(result)})
    text = re.sub(r"<think>.*?</think>", "", reply.get("content") or "", flags=re.S).strip()
    if not text:
        return Answer("The model gave no answer.", passages, calls, ["empty answer"])
    if text.startswith(REFUSAL):
        return Answer(REFUSAL, passages, calls)
    return Answer(text, passages, calls, check(text, passages, [c["result"] for c in calls], question))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Ask CoolTwin a question")
    ap.add_argument("question"); ap.add_argument("--passages", action="store_true", help="show passages only, no model")
    a = ap.parse_args(argv)
    model = None if a.passages else ChatModel.from_env()
    if model is None and not a.passages:
        print("No language model is set (LLM_BASE_URL and LLM_MODEL), so here are the best passages.\n")
    try:
        ans = ask(a.question, model)
    except LLMError as e:
        raise SystemExit(str(e))
    print(ans.text)
    if model is not None and ans.passages:
        print("\nSources"); [print(f"  [{i}] {p.cite}") for i, p in enumerate(ans.passages, 1)]
        for c in ans.tool_calls:
            print(f"  [sim] {c['tool']}({c['arguments']})")
    for w in ans.warnings:
        print(f"  Check: {w}")


if __name__ == "__main__":
    main()
