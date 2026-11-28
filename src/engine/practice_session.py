from src.engine.adaptive_engine import get_learning_status, record_attempt
from src.engine.answer_checker import answers_match
from src.engine.practice_grading import grade_response
from src.engine.practice_engine import get_adaptive_questions


def normalize_answer(answer):
    answer = str(answer).strip().lower().replace(" ", "")
    return (
        answer.replace("**", "^").replace("×", "*").replace("−", "-")
    )


def get_mastery_topic(grade, topic):
    return f"Class {grade} | {topic}"


def start_practice_session(
    student_id,
    topic="Real Numbers",
    number=5,
    grade="10",
    question_type="mixed"
):
    grade = str(grade)
    number = max(1, min(int(number), 20))

    mastery_topic = get_mastery_topic(grade, topic)

    status = get_learning_status(student_id, mastery_topic)

    practice = get_adaptive_questions(
        topic=topic,
        grade=grade,
        mastery_score=status["mastery_score"],
        number=number,
        question_type=question_type
    )

    return {
        "student_id": student_id,
        "grade": grade,
        "topic": topic,
        "mastery_topic": mastery_topic,
        "mastery_score": status["mastery_score"],
        "difficulty": practice["difficulty"],
        "question_type": practice["question_type"],
        "questions": practice["questions"],
        "question_count": practice["question_count"],
        "requested_count": practice["requested_count"],
        "grounded": practice["grounded"],
        "levels_used": practice["levels_used"]
    }


def submit_practice_answer(
    student_id,
    topic,
    question,
    student_answer,
    expected_answer,
    explanation=""
):
    is_correct = answers_match(student_answer, expected_answer)

    updated = record_attempt(
        student_id=student_id,
        topic=topic,
        is_correct=is_correct
    )

    if is_correct:
        feedback = "Correct! Well done."
    else:
        feedback = (
            "Not quite right. Read the explanation below and "
            "try to follow each step."
        )

    return {
        "question": question,
        "student_answer": student_answer,
        "is_correct": is_correct,
        "feedback": feedback,
        "explanation": explanation,
        "expected_answer": expected_answer,
        "mastery_score": updated["mastery_score"],
        "attempts": updated["attempts"],
        "correct_answers": updated["correct_answers"]
    }


def submit_practice_response(student_id, topic, question, response):
    """Grade a response of any question type and update mastery once."""

    graded = grade_response(question, response)

    updated = record_attempt(
        student_id=student_id,
        topic=topic,
        is_correct=graded["is_correct"]
    )

    if graded["is_correct"]:
        feedback = "Correct! Well done."
    elif graded["type"] == "steps":
        right = sum(p["correct"] for p in graded["parts"])
        feedback = (
            f"Not quite. You got {right} of {len(graded['parts'])} steps "
            "right. Check where your working changed."
        )
    elif graded["type"] == "fill" and graded["score"] > 0:
        feedback = "Partly right. Check the blanks marked below."
    else:
        feedback = (
            "Not quite right. Read the explanation below and "
            "try to follow each step."
        )

    return {
        "question": question["question"],
        "question_type": graded["type"],
        "student_answer": graded["student_answer"],
        "expected_answer": graded["expected_answer"],
        "is_correct": graded["is_correct"],
        "feedback": feedback,
        "explanation": question.get("explanation", ""),
        "parts": graded["parts"],
        "score": graded["score"],
        "mastery_score": updated["mastery_score"],
        "attempts": updated["attempts"],
        "correct_answers": updated["correct_answers"],
    }
