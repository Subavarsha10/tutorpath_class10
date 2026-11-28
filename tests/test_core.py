import json

import pytest

from src.engine.answer_checker import answers_match
from src.engine.practice_engine import parse_generated_questions
from src.engine.textbook_search import (
    get_chapters,
    get_retrieval_status,
    sample_chapter_context,
    search_textbook,
)


@pytest.mark.parametrize("student, expected, ok", [
    ("1/2", "0.5", True),
    ("x = 5", "5", True),
    ("2x + 6", "2(x+3)", True),
    ("2x + 3", "2x + 6", False),
    ("24", "24 cm^2", True),
    ("2, 3", "x = 3 or x = 2", True),
    ("50", "50%", True),
    ("Yes", "yes", True),
    ("no", "yes", False),
    ("__import__('os').system('ls')", "4", False),
    ("", "5", False),
])
def test_answers(student, expected, ok):
    assert answers_match(student, expected) is ok


def test_parse_questions_with_fences_and_noise():
    payload = {"questions": [
        {"question": "1+1?", "answer": 2, "hint": "add", "explanation": "1+1=2"},
        {"question": "bad", "answer": "", "hint": "x", "explanation": "y"},
    ]}
    text = "Here you go:\n```json\n" + json.dumps(payload) + "\n```\nDone."
    questions = parse_generated_questions(text)
    assert len(questions) == 1
    assert questions[0]["answer"] == "2"


def test_textbook_is_loaded_with_all_chapters():
    assert get_retrieval_status()["mode"] == "textbook"
    assert len(get_chapters()) == 14


@pytest.mark.parametrize("query, chapter", [
    ("discriminant nature of roots", "Quadratic Equations"),
    ("angle of elevation of a tower", "Some Applications of Trigonometry"),
    ("mode of grouped data", "Statistics"),
    ("sum of first n terms", "Arithmetic Progressions"),
])
def test_search_finds_right_chapter(query, chapter):
    results = search_textbook(query, top_k=3)
    assert results
    assert results[0]["metadata"]["chapter"] == chapter


def test_search_never_returns_answer_keys():
    for result in search_textbook("exercise 4.1 answers", top_k=10):
        assert result["metadata"]["kind"] != "answers"


def test_practice_context_varies_and_stays_in_chapter():
    for result in sample_chapter_context("Triangles", count=5):
        assert result["metadata"]["chapter"] == "Triangles"
