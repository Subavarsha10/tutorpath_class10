"""End-to-end UI tests with a fake AI (no network, no API key needed)."""

import json
import re

import pytest
from streamlit.testing.v1 import AppTest

import src.agents.socratic_agent as socratic_agent
import src.engine.adaptive_engine as adaptive_engine
import src.engine.practice_engine as practice_engine

from pathlib import Path

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def fake_ai(messages, temperature=0.4, max_tokens=1500, json_mode=False):
    if not json_mode:
        return (
            "**In short** The discriminant tells the nature of roots.\n\n"
            "**Worked example** $b^2-4ac$ ..."
        )

    prompt = messages[-1]["content"]
    count = int(re.search(r"NUMBER OF QUESTIONS: (\d+)", prompt).group(1))
    items = []

    for i in range(count):
        base = {"hint": "h", "explanation": "because", "difficulty": "Foundational"}

        if "multiple choice" in prompt:
            items.append({
                **base, "question": f"MCQ {i}: pick 4",
                "options": ["1", "2", "3", "4"], "answer": "D"
            })
        elif "fill in the blanks" in prompt:
            items.append({
                **base, "question": f"FILL {i}: two plus two is _____ .",
                "answers": ["4"]
            })
        else:
            items.append({
                **base, "question": f"STEPS {i}: solve",
                "steps": [
                    {"instruction": "double 2", "answer": "4"},
                    {"instruction": "add 1", "answer": "5"},
                ]
            })

    return json.dumps({"questions": items})


@pytest.fixture(autouse=True)
def fake_ai_and_fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(practice_engine, "chat_completion", fake_ai)
    monkeypatch.setattr(socratic_agent, "chat_completion", fake_ai)

    for module in (adaptive_engine,):
        if hasattr(module, "DATABASE_PATH"):
            monkeypatch.setattr(module, "DATABASE_PATH", tmp_path / "t.db")

    import src.analytics.analytics_engine as analytics

    if hasattr(analytics, "DATABASE_PATH"):
        monkeypatch.setattr(analytics, "DATABASE_PATH", tmp_path / "t.db")

    if hasattr(adaptive_engine, "initialize_database"):
        adaptive_engine.initialize_database()


def start(question_type_label, count=5):
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert not at.exception

    radio = [r for r in at.radio if r.label == "Question type"][0]
    radio.set_value(
        {"mcq": "mcq", "fill": "fill", "steps": "steps", "mixed": "mixed"}[question_type_label]
    )
    at.run()

    [b for b in at.button if b.label == "Start practice"][0].click().run()
    assert not at.exception
    return at


def submit(at):
    [b for b in at.button if b.label == "Submit answer"][0].click().run()
    assert not at.exception


def go_next(at):
    [b for b in at.button if b.label in ("Next question →", "See my results")][0].click().run()
    assert not at.exception


def test_multiple_choice_flow():
    at = start("mcq", 5)

    for _ in range(5):
        radios = [r for r in at.radio if r.label == "Choose your answer"]
        assert radios, "MCQ options should be shown"
        radios[0].set_value("D) 4")
        submit(at)
        assert at.session_state["results"][-1]["is_correct"] is True
        go_next(at)

    assert any("Session complete" in m.value for m in at.markdown)


def test_fill_in_the_blanks_flow():
    at = start("fill", 5)

    for i in range(5):
        box = [t for t in at.text_input if t.label == "Your answer"][0]
        box.set_value("4.0" if i % 2 == 0 else "7")
        submit(at)
        assert at.session_state["results"][-1]["is_correct"] is (i % 2 == 0)
        go_next(at)


def test_step_by_step_flow_and_partial_credit():
    at = start("steps", 5)

    inputs = [t for t in at.text_input if t.label.startswith("Step")]
    assert len(inputs) == 2
    inputs[0].set_value("4")
    inputs[1].set_value("6")  # wrong final step
    submit(at)

    result = at.session_state["results"][-1]
    assert result["is_correct"] is False
    assert result["score"] == 0.5


def test_mixed_contains_all_three_types():
    at = start("mixed", 5)
    types = {q["type"] for q in at.session_state["practice_session"]["questions"]}
    assert types == {"mcq", "fill", "steps"}


def test_empty_answers_are_rejected():
    at = start("steps", 5)
    submit(at)
    assert at.session_state["results"] == []
    assert any("fill in every box" in w.value for w in at.warning)


def test_tutor_gives_full_answer_with_real_references():
    at = AppTest.from_file(APP, default_timeout=90).run()

    mode = [r for r in at.radio if r.label == "How should the tutor help?"][0]
    assert mode.value == "explain"

    at.chat_input[0].set_value("What is the discriminant and nature of roots?").run()
    assert not at.exception

    stored = at.session_state["messages"][-1]
    assert "In short" in stored["content"]
    assert stored["references"], "textbook references should be attached"
    assert all(line.startswith("Chapter ") for line in stored["references"])
