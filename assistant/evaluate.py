"""Measure retrieval and refusal on a labelled question set.

A passage counts as relevant when it contains the evidence for the answer. Settings (chunk size, BM25 constants,
fusion constant, refusal threshold) are chosen on the 'dev' half only; the 'test' half is for reporting.

    python -m assistant.evaluate            # retrieval + refusal, no language model needed
    python -m assistant.evaluate --llm      # also asks the configured model and checks its answers
"""
from __future__ import annotations
import argparse, json, re
from pathlib import Path
import numpy as np
from .ask import MIN_CONFIDENCE, REFUSAL, ask
from .llm import ChatModel
from .retrieve import Retriever

HERE = Path(__file__).parent / "eval"


def load(split: str | None = None) -> list[dict]:
    qs = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    return [q for q in qs if split in (None, q["split"])]


def ranks(r: Retriever, qs: list[dict], mode: str) -> list[int]:
    """Position of the first relevant passage for every answerable question."""
    out = []
    for q in qs:
        rel = [i for i, p in enumerate(r.passages) if re.search(q["evidence"], p.text)]
        if not rel:
            raise ValueError(f"no passage contains the evidence for: {q['question']}")
        order = np.argsort(-getattr(r, mode)(q["question"])).tolist()
        out.append(min(order.index(i) for i in rel) + 1)
    return out


def summary(rk: list[int]) -> dict:
    a = np.array(rk)
    return {**{f"hit@{k}": round(float((a <= k).mean()), 3) for k in (1, 3, 5, 8)}, "mrr": round(float((1 / a).mean()), 3)}


def evaluate(r: Retriever, split: str) -> dict:
    qs = load(split); yes = [q for q in qs if q["evidence"]]; no = [q for q in qs if not q["evidence"]]
    return {"answerable": len(yes), "unanswerable": len(no),
            "retrieval": {m: summary(ranks(r, yes, m)) for m in ("bm25", "dense", "hybrid")},
            "refusal": {"threshold": MIN_CONFIDENCE,
                        "refused_when_unanswerable": round(float(np.mean([r.confidence(q["question"]) < MIN_CONFIDENCE for q in no])), 3),
                        "answered_when_answerable": round(float(np.mean([r.confidence(q["question"]) >= MIN_CONFIDENCE for q in yes])), 3)}}


def evaluate_llm(r: Retriever, model, split: str = "test") -> dict:
    """Automatic checks only: does the answer hold the evidence, and does it pass the citation and number checks?"""
    rows = []
    for q in load(split) + load("tools"):
        a = ask(q["question"], model, r)
        refused = a.text.startswith(REFUSAL)
        rows.append({"question": q["question"], "answer": a.text, "warnings": a.warnings, "tools": [c["tool"] for c in a.tool_calls],
                     "ok": refused if not q["evidence"] else (not refused and bool(re.search(q["evidence"], a.text)))})
    kinds = [q["split"] if q["split"] == "tools" else "answerable" if q["evidence"] else "off_topic" for q in load(split) + load("tools")]
    share = lambda k, key: round(float(np.mean([key(x) for x, t in zip(rows, kinds) if t == k])), 3)
    return {"model": model.model, "questions": len(rows), "answer_contains_evidence": share("answerable", lambda x: x["ok"]),
            "off_topic_refused": share("off_topic", lambda x: x["ok"]), "simulator_questions_correct": share("tools", lambda x: x["ok"]),
            "simulator_called_when_needed": share("tools", lambda x: bool(x["tools"])),
            "passed_citation_and_number_checks": round(float(np.mean([not x["warnings"] for x in rows])), 3), "answers": rows}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--llm", action="store_true"); a = ap.parse_args(argv)
    r = Retriever()
    res = {"passages": len(r.passages), **{s: evaluate(r, s) for s in ("dev", "test")}}
    (HERE / "retrieval_results.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))
    if a.llm:
        model = ChatModel.from_env() or ap.error("set LLM_BASE_URL and LLM_MODEL first")
        out = evaluate_llm(r, model); (HERE / "llm").mkdir(exist_ok=True)
        (HERE / "llm" / (re.sub(r"[/:]", "_", model.model) + ".json")).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        print({k: v for k, v in out.items() if k != "answers"})


if __name__ == "__main__":
    main()
