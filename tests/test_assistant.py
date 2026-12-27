import json
import pytest

pytest.importorskip("wordllama")
from assistant import tools
from assistant.ask import REFUSAL, ask, check
from assistant.corpus import Passage, load_passages
from assistant.evaluate import evaluate, load
from assistant.retrieve import Retriever


@pytest.fixture(scope="module")
def r():
    return Retriever()


class ScriptedModel:
    """Stands in for the language model so the pipeline is tested without a network or a key."""
    model = "scripted"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages, tools=None):
        self.seen.append((list(messages), tools))
        return self.replies.pop(0)


def call(name, **args):
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_passages_are_citable():
    ps = load_passages()
    assert len({p.id for p in ps}) == len(ps)
    assert all(p.page for p in ps if p.source == "Guide")


def test_every_question_has_evidence_and_hybrid_beats_keywords(r):
    for split in ("dev", "test"):
        e = evaluate(r, split)["retrieval"]
        assert e["hybrid"]["mrr"] > e["bm25"]["mrr"]
        assert e["hybrid"]["mrr"] > e["dense"]["mrr"]


def test_simulator_tool_reproduces_the_published_table():
    study = {x["option"]: x for x in json.loads((tools.ROOT / "outputs/study.json").read_text())["twin_table"]}
    got = tools.rank_fixes()
    assert got["room_today"]["peak_C"] == 43.0
    for f in got["fixes"]:
        assert f["overheating_removed_pct"] == pytest.approx(study[f["name"]]["overheat_dh_cut_pct"], abs=0.06)


def test_tool_respects_budget_and_rejects_bad_input():
    assert all(f["cost_inr"] <= 3000 for f in tools.rank_fixes(budget_inr=3000)["fixes"])
    assert "between" in tools.call("rank_fixes", '{"ach_day": 99}')["error"]
    assert "error" in tools.call("delete_everything", "{}")
    assert "error" in tools.call("rank_fixes", "not json")


def test_off_topic_question_never_reaches_the_model(r):
    m = ScriptedModel()
    assert ask("Who won the cricket world cup?", m, r).text == REFUSAL
    assert m.seen == []


def test_tool_call_round_trip(r):
    m = ScriptedModel(call("rank_fixes", budget_inr=3000),
                      {"role": "assistant", "content": "Start with the cool roof coating at ₹1,800 a room; it removes 21.6 % of the overheating [sim]."})
    a = ask("Which fix should I buy first with 3000 rupees a room?", m, r)
    assert a.tool_calls[0]["result"]["fixes"][0]["name"] == "cool_roof"
    assert a.warnings == []
    assert m.seen[1][0][-1]["role"] == "tool"


def test_checks_catch_invented_numbers_and_citations():
    p = [Passage("G1", "Guide", "Results", 7, "The peak was 43.0 °C and Pro costs ₹16,400.")]
    assert check("The peak was 43 °C [1] and Pro costs ₹16,400 [1].", p, []) == []
    assert any("numbers" in w for w in check("The peak was 51 °C [1].", p, []))
    assert any("not supplied" in w for w in check("The peak was 43 °C [4].", p, []))
    assert any("not run" in w for w in check("It removes 43 % [sim].", p, []))
    assert "no source cited" in check("The peak was 43 °C.", p, [])


def test_works_without_a_model(r):
    a = ask("Will water drip from the clay panel onto my bed?", None, r)
    assert "drip" in a.text and a.passages
