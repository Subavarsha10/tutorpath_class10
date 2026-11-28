import json
import random
import re

from src.config import SUPPORTED_GRADES
from src.engine.textbook_search import sample_chapter_context
from src.llm import chat_completion

SUPPORTED_DIFFICULTIES = ["Foundational", "Intermediate", "Advanced"]

QUESTION_TYPES = {
    "mcq": "Multiple choice",
    "fill": "Fill in the blanks",
    "steps": "Step-by-step solving",
    "mixed": "Mixed (all types)",
}

# Types that are actually generated ("short" is a plain typed answer,
# kept as a fallback and for older code).
BASE_TYPES = ["mcq", "fill", "steps"]

DIFFICULTY_GUIDANCE = {
    "Foundational": (
        "Focus on basic definitions, direct calculations and "
        "simple applications."
    ),
    "Intermediate": (
        "Use multi-step problems and applications of the chapter concepts."
    ),
    "Advanced": (
        "Use challenging, multi-step and reasoning-based problems "
        "appropriate for the selected class."
    ),
}

TYPE_INSTRUCTIONS = {
    "short": """
Every question must have ONE short final answer that a student can type
(a number, an expression, an equation solution or one word).
Item format:
{"question": "...", "answer": "...", "hint": "...", "explanation": "..."}
""",
    "mcq": """
Write multiple choice questions with exactly 4 options.
- Exactly one option is correct. The other three must be plausible
  wrong answers based on common student mistakes.
- Do NOT put "A)", "B)" or numbering inside the option text.
- "answer" is the letter A, B, C or D of the correct option.
- Spread the correct letter across A, B, C and D.
Item format:
{"question": "...", "options": ["...", "...", "...", "..."],
 "answer": "B", "hint": "...", "explanation": "..."}
""",
    "fill": """
Write fill in the blanks questions.
- Mark each blank with exactly five underscores: _____
- Use one or two blanks per question.
- Each blank has a short answer (a number, an expression or one or two
  words). List the answers in the order the blanks appear.
Item format:
{"question": "The discriminant of 2x^2 - 4x + 3 = 0 is _____ .",
 "answers": ["-8"], "hint": "...", "explanation": "..."}
""",
    "steps": """
Write problems that the student solves in guided steps.
- Give 3 to 5 steps in order. Each step has an "instruction" (what to
  find or write) and a short checkable "answer" (a number, an expression
  or a short list such as "a = 2, b = -4").
- The LAST step must give the final answer to the problem.
- Do not make any step need a sentence as its answer.
Item format:
{"question": "Solve 2x^2 - 7x + 3 = 0 using the quadratic formula.",
 "steps": [
   {"instruction": "Write the values of a, b and c", "answer": "a = 2, b = -7, c = 3"},
   {"instruction": "Find the discriminant b^2 - 4ac", "answer": "25"},
   {"instruction": "Write the two roots", "answer": "x = 3, x = 1/2"}],
 "hint": "...", "explanation": "..."}
""",
}


def get_difficulty(mastery_score):
    from src.engine.adaptive_engine import get_recommended_difficulty

    return get_recommended_difficulty(mastery_score)


def retrieve_practice_context(grade, topic):
    results = sample_chapter_context(topic, count=6)

    context = []

    for result in results:
        metadata = result.get("metadata", {})
        text = result.get("text", "")

        if text:
            context.append(
                f"Source: {metadata.get('source', 'Textbook')}\n"
                f"Page: {metadata.get('page_number', 'Unknown')}\n"
                f"{text}"
            )

    return "\n\n".join(context)


# --------------------------------------------------
# PARSING AND VALIDATION
# --------------------------------------------------

def _extract_json(content):
    """Parse JSON even if the model adds fences or extra text."""

    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content)

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    starts = [i for i in (content.find("{"), content.find("[")) if i != -1]

    if not starts:
        raise ValueError("No JSON found in the AI response.")

    start = min(starts)
    end = max(content.rfind("}"), content.rfind("]")) + 1

    return json.loads(content[start:end])


def _text(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)

    return value.strip() if isinstance(value, str) and value.strip() else ""


def _clean_option(option):
    option = _text(option)

    return re.sub(r"^\(?[A-Da-d][\).:]\s+", "", option)


def _validate_item(item, qtype):
    """Return a clean question dict, or None if the item is unusable."""

    if not isinstance(item, dict):
        return None

    base = {
        "type": qtype,
        "question": _text(item.get("question")),
        "hint": _text(item.get("hint")),
        "explanation": _text(item.get("explanation")),
        "difficulty": item.get("difficulty", "Intermediate"),
    }

    if not (base["question"] and base["hint"] and base["explanation"]):
        return None

    if qtype == "mcq":

        options = [_clean_option(o) for o in item.get("options", [])]

        if len(options) != 4 or not all(options):
            return None

        if len({o.lower() for o in options}) != 4:
            return None

        answer = _text(item.get("answer"))
        letter = ""

        match = re.fullmatch(r"\(?([A-Da-d])[\).:]?", answer)

        if match:
            letter = match.group(1).upper()
        else:
            # The model gave the option text instead of the letter.
            found = [
                i for i, o in enumerate(options)
                if o.lower() == answer.lower()
            ]

            if len(found) == 1:
                letter = "ABCD"[found[0]]

        if not letter:
            return None

        base.update({
            "options": options,
            "answer": letter,
            "correct_text": options["ABCD".index(letter)],
        })

        return base

    if qtype == "fill":

        answers = item.get("answers")

        if answers is None:
            answers = [item.get("answer")]

        answers = [_text(a) for a in answers] if isinstance(answers, list) else []

        blanks = len(re.findall(r"_{3,}", base["question"]))

        if not answers or not all(answers) or blanks != len(answers):
            return None

        base.update({"answers": answers, "answer": " ; ".join(answers)})

        return base

    if qtype == "steps":

        raw_steps = item.get("steps")

        if not isinstance(raw_steps, list) or not 2 <= len(raw_steps) <= 6:
            return None

        steps = []

        for step in raw_steps:
            if not isinstance(step, dict):
                return None

            instruction = _text(step.get("instruction"))
            answer = _text(step.get("answer"))

            if not instruction or not answer:
                return None

            steps.append({"instruction": instruction, "answer": answer})

        base.update({"steps": steps, "answer": steps[-1]["answer"]})

        return base

    # short answer
    answer = _text(item.get("answer"))

    if not answer:
        return None

    base["answer"] = answer

    return base


def parse_generated_questions(content, qtype="short"):
    data = _extract_json(content)

    if isinstance(data, dict):
        items = data.get("questions", [])
    elif isinstance(data, list):
        items = data
    else:
        items = []

    questions = []

    for item in items:
        question = _validate_item(item, qtype)

        if question:
            questions.append(question)

    return questions


# --------------------------------------------------
# GENERATION
# --------------------------------------------------

def _request_questions(
    grade, topic, difficulty, number, context, qtype, avoid=()
):
    if context:
        material = f"TEXTBOOK MATERIAL:\n{context}"
    else:
        material = (
            "TEXTBOOK MATERIAL: none retrieved. Use the standard "
            f"Karnataka State Board Class {grade} syllabus for this chapter."
        )

    avoid_text = ""

    if avoid:
        avoid_text = (
            "\nDo NOT repeat these questions:\n"
            + "\n".join(f"- {q}" for q in avoid)
            + "\n"
        )

    prompt = f"""
Generate mathematics practice questions for TutorPath.

STUDENT CLASS: {grade}
CURRICULUM: Karnataka State Board
CHAPTER: {topic}
TARGET DIFFICULTY: {difficulty}
NUMBER OF QUESTIONS: {number}

{material}

DIFFICULTY GUIDANCE:
{DIFFICULTY_GUIDANCE[difficulty]}
{avoid_text}
NOTE: the textbook text was extracted from a PDF, so some symbols
(such as not-equal signs, square roots and fractions) may be missing or
garbled. Infer the correct mathematics from context and never copy the
garbled symbols.

INSTRUCTIONS:
1. Generate exactly {number} NEW questions for Class {grade}. Follow the
   style and topics of the textbook material but do not copy its
   examples or exercises word for word; change the numbers and contexts.
2. Keep every question relevant to the chapter "{topic}".
3. Write all mathematics in plain text: 2x^2 + 6, 5/6, x = 4, sqrt(16)
   (no LaTeX, no dollar signs).
4. Give a short hint that does not reveal the answer.
5. Give a clear step-by-step explanation.
6. Verify every answer carefully before returning it.
7. Return valid JSON only: {{"questions": [ ...items... ]}}

QUESTION TYPE:
{TYPE_INSTRUCTIONS[qtype]}
Add "difficulty": "{difficulty}" to every item.
"""

    content = chat_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a careful school mathematics question setter. "
                    "Return valid JSON only."
                )
            },
            {"role": "user", "content": prompt}
        ],
        temperature=0.3,
        max_tokens=min(1500 + number * 700, 9000),
        json_mode=True
    )

    return parse_generated_questions(content, qtype)


def _generate_one_type(grade, topic, difficulty, number, qtype, context):
    questions = []
    seen = set()

    # One retry tops up any questions that were missing or invalid.
    for _ in range(2):

        missing = number - len(questions)

        if missing <= 0:
            break

        try:
            batch = _request_questions(
                grade, topic, difficulty, missing, context, qtype,
                avoid=[q["question"] for q in questions]
            )
        except (ValueError, json.JSONDecodeError):
            continue

        for question in batch:
            key = re.sub(r"\W+", "", question["question"].lower())

            if key not in seen:
                seen.add(key)
                questions.append(question)

    return questions[:number]


def split_counts(number, types):
    """Spread `number` questions over `types` as evenly as possible."""

    counts = {t: number // len(types) for t in types}

    for t in types[: number % len(types)]:
        counts[t] += 1

    return {t: c for t, c in counts.items() if c > 0}


def generate_practice_questions(
    grade, topic, difficulty, number=5, question_type="short"
):
    grade = str(grade)

    if grade not in SUPPORTED_GRADES:
        raise ValueError("TutorPath currently supports Class 10 only.")

    if difficulty not in SUPPORTED_DIFFICULTIES:
        raise ValueError("Invalid practice difficulty.")

    if question_type not in QUESTION_TYPES and question_type != "short":
        raise ValueError("Invalid question type.")

    number = max(1, min(int(number), 20))

    context = retrieve_practice_context(grade, topic)

    if question_type == "mixed":
        plan = split_counts(number, BASE_TYPES)
    else:
        plan = {question_type: number}

    questions = []

    for qtype, count in plan.items():
        questions += _generate_one_type(
            grade, topic, difficulty, count, qtype, context
        )

    if not questions:
        raise ValueError(
            "Could not generate questions right now. Please try again."
        )

    for question in questions:
        if question["difficulty"] not in SUPPORTED_DIFFICULTIES:
            question["difficulty"] = difficulty

    random.shuffle(questions)

    return questions


def get_adaptive_questions(
    topic, mastery_score, number=5, grade="10", question_type="short"
):
    difficulty = get_difficulty(mastery_score)

    questions = generate_practice_questions(
        grade=grade,
        topic=topic,
        difficulty=difficulty,
        number=number,
        question_type=question_type
    )

    try:
        grounded = bool(retrieve_practice_context(str(grade), topic))
    except Exception:
        grounded = False

    return {
        "grade": str(grade),
        "topic": topic,
        "mastery_score": mastery_score,
        "difficulty": difficulty,
        "question_type": question_type,
        "questions": questions,
        "question_count": len(questions),
        "requested_count": int(number),
        "grounded": grounded,
        "levels_used": list(dict.fromkeys(q["difficulty"] for q in questions))
    }
