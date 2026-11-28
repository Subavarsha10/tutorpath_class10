"""Grades a student's response for every practice question type."""

from src.engine.answer_checker import answers_match


def _part(label, student, expected, correct):
    return {
        "label": label,
        "student": student,
        "expected": expected,
        "correct": bool(correct),
    }


def grade_response(question, response):
    """Return a dict describing how the response went.

    response is:
      mcq    -> the chosen letter ("A" to "D") or ""
      fill   -> list of strings, one per blank
      steps  -> list of strings, one per step
      short  -> one string
    """

    qtype = question.get("type", "short")

    if qtype == "mcq":

        letter = (response or "").strip().upper()
        options = question["options"]
        expected_letter = question["answer"]

        student_text = (
            f"{letter}) {options['ABCD'.index(letter)]}"
            if letter in "ABCD" and letter else "(no choice)"
        )
        expected_text = (
            f"{expected_letter}) {options['ABCD'.index(expected_letter)]}"
        )

        correct = letter == expected_letter

        parts = [_part("Choice", student_text, expected_text, correct)]

        return {
            "type": qtype,
            "is_correct": correct,
            "student_answer": student_text,
            "expected_answer": expected_text,
            "parts": parts,
            "score": 1.0 if correct else 0.0,
        }

    if qtype == "fill":

        answers = question["answers"]
        given = list(response or [])
        given += [""] * (len(answers) - len(given))

        parts = [
            _part(
                f"Blank {i + 1}",
                given[i],
                answers[i],
                answers_match(given[i], answers[i])
            )
            for i in range(len(answers))
        ]

        correct_count = sum(p["correct"] for p in parts)

        return {
            "type": qtype,
            "is_correct": correct_count == len(parts),
            "student_answer": " ; ".join(given),
            "expected_answer": " ; ".join(answers),
            "parts": parts,
            "score": correct_count / len(parts),
        }

    if qtype == "steps":

        steps = question["steps"]
        given = list(response or [])
        given += [""] * (len(steps) - len(given))

        parts = [
            _part(
                f"Step {i + 1}: {steps[i]['instruction']}",
                given[i],
                steps[i]["answer"],
                answers_match(given[i], steps[i]["answer"])
            )
            for i in range(len(steps))
        ]

        correct_count = sum(p["correct"] for p in parts)

        return {
            "type": qtype,
            # The final answer decides if the question counts as correct;
            # the score shows partial credit for the steps.
            "is_correct": parts[-1]["correct"],
            "student_answer": " | ".join(g for g in given if g),
            "expected_answer": steps[-1]["answer"],
            "parts": parts,
            "score": correct_count / len(parts),
        }

    answer = str(response or "")
    correct = answers_match(answer, question["answer"])

    return {
        "type": "short",
        "is_correct": correct,
        "student_answer": answer,
        "expected_answer": question["answer"],
        "parts": [_part("Answer", answer, question["answer"], correct)],
        "score": 1.0 if correct else 0.0,
    }
