from src.agents.diagnostic_agent import diagnose_misconception
from src.config import SUPPORTED_GRADES
from src.engine.textbook_search import format_references, search_textbook
from src.llm import LLMUnavailable, chat_completion

# --------------------------------------------------
# TUTOR MODES
# --------------------------------------------------

TUTOR_MODES = {
    "explain": "Explain the concept",
    "solve": "Solve step by step",
    "hint": "Guide me with hints",
}

BASE_PROMPT = """
You are TutorPath, a warm, patient and clear mathematics teacher for
Class 10 students following the Karnataka State Board (English medium)
mathematics textbook.

GENERAL RULES:
- Write for a Class 10 student: simple words, short sentences.
- Be accurate. Never invent rules, formulas or textbook references.
  Only mention an Example, Exercise or Theorem number if it appears in
  the TEXTBOOK EXCERPTS you are given.
- Prefer the textbook's method and notation.
- Write all mathematics with LaTeX between dollar signs, for example
  $b^2 - 4ac$ or $x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}$.
  Use $$ ... $$ for important standalone formulas. Do not use \\( \\) or
  \\[ \\].
- Use Markdown: short headings in bold, numbered steps, and bullet points
  where they help.
- Check every calculation twice before writing it.
- Use the student's working and the misconception analysis only as clues.
  Be kind about mistakes and say exactly where the working went wrong.
- Do not write a "References" section yourself; the app adds the real
  textbook references after your answer.
"""

MODE_PROMPTS = {
    "explain": """
MODE: EXPLAIN THE CONCEPT.
Give a complete, well organised explanation. Use this structure with
these exact bold headings (skip one only if it truly does not apply):

**In short** - two or three sentences answering the question directly.

**Understanding the idea** - explain the concept in simple words, why it
works, and the key formula or rule (with the meaning of every symbol).

**Worked example** - one complete example solved step by step with
numbered steps and a final answer. Adapt a textbook example from the
excerpts when one fits, and say which one.

**Common mistakes** - two or three mistakes students often make and how
to avoid them.

**Try it yourself** - one similar question for the student, WITHOUT the
answer, and a short invitation to share their working.

Aim for roughly 250 to 450 words. Never reply with a single line.
""",
    "solve": """
MODE: SOLVE STEP BY STEP.
Solve the student's problem completely.

**What we are asked** - restate the problem and what is given.

**Plan** - the idea or formula we will use and why.

**Solution** - numbered steps; show every calculation and give a short
reason for each step.

**Answer** - the final answer in a clear line, with units if any.

**Quick check** - verify the answer (substitute back or estimate).

**Remember** - the one idea to take away, and one similar problem for the
student to try WITHOUT the answer.
""",
    "hint": """
MODE: GUIDE WITH HINTS.
Do not give the final answer yet. Instead:

**Where you are** - say what the student has understood or done right.

**Key idea** - explain the concept needed in 3 to 5 sentences, with a
tiny example on different numbers.

**Hint** - give the next one or two steps as a guiding question, not the
whole solution.

**Your turn** - ask the student to try that step and reply with their
working. Tell them you will give more help if they are stuck.
""",
}

# Kept for older code that imports SYSTEM_PROMPT.
SYSTEM_PROMPT = BASE_PROMPT + MODE_PROMPTS["explain"]


# --------------------------------------------------
# RETRIEVAL
# --------------------------------------------------

def retrieve_textbook_passages(question, student_work, topic=None, top_k=4):
    query = f"{question} {student_work}".strip()

    return search_textbook(query=query, chapter=topic, top_k=top_k)


def build_context(results):
    parts = []

    for result in results:
        meta = result["metadata"]

        parts.append(
            f"[{meta['source']}, page {meta['page_number']}]\n{result['text']}"
        )

    return "\n\n".join(parts)


def retrieve_grade_knowledge(question, student_work, grade, topic=None):
    """Older helper that returns the excerpts as one text block."""

    return build_context(
        retrieve_textbook_passages(question, student_work, topic)
    )


# --------------------------------------------------
# MAIN FUNCTIONS
# --------------------------------------------------

def get_tutor_reply(
    question,
    student_work="",
    grade="10",
    history=None,
    topic=None,
    mode="explain"
):
    """Return {"answer": text, "references": [lines]}."""

    question = (question or "").strip()
    student_work = (student_work or "").strip()
    grade = str(grade)

    if mode not in TUTOR_MODES:
        mode = "explain"

    if not question:
        return {
            "answer": "Please enter a mathematics question.",
            "references": []
        }

    if grade not in SUPPORTED_GRADES:
        return {
            "answer": "TutorPath currently supports Class 10 mathematics only.",
            "references": []
        }

    # STEP 1: textbook passages

    try:
        results = retrieve_textbook_passages(question, student_work, topic)
    except Exception as error:
        print("Knowledge retrieval error:", error)
        results = []

    context = build_context(results) or (
        "No textbook excerpt was found for this question. Use reliable "
        "mathematical knowledge at Class 10 level and do not give "
        "textbook references."
    )

    # STEP 2: possible misconception

    diagnosis_context = "No misconception detected."

    if student_work:
        try:
            diagnosis = diagnose_misconception(
                question=question,
                student_work=student_work
            )

            if diagnosis["detected"]:
                diagnosis_context = (
                    f"Possible misconception: {diagnosis['misconception']}\n"
                    f"Concept: {diagnosis['concept']}\n"
                    f"Explanation: {diagnosis['explanation']}\n"
                    f"Suggested hint: {diagnosis['hint']}\n"
                    f"Confidence: {diagnosis['confidence']}"
                )
        except Exception as error:
            print("Diagnosis error:", error)

    # STEP 3: ask the model

    chapter_line = f"CHAPTER SELECTED: {topic}\n\n" if topic else ""

    user_message = f"""
{chapter_line}TEXTBOOK EXCERPTS (extracted from a PDF, so some symbols such
as not-equal signs, square roots and fractions may be missing or garbled;
use your own correct mathematics and never repeat garbled symbols):

{context}


STUDENT QUESTION:

{question}


STUDENT'S WORKING:

{student_work if student_work else "Not provided"}


MISCONCEPTION ANALYSIS (a clue only):

{diagnosis_context}
"""

    messages = [{
        "role": "system",
        "content": BASE_PROMPT + MODE_PROMPTS[mode]
    }]

    for turn in (history or [])[-6:]:
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages.append({
                "role": turn["role"],
                "content": turn["content"][:2500]
            })

    messages.append({"role": "user", "content": user_message})

    try:
        answer = chat_completion(
            messages=messages,
            temperature=0.3,
            max_tokens=3000
        )
    except LLMUnavailable as error:
        print("Tutor generation error:", error)
        return {
            "answer": f"I'm having trouble answering right now. {error}",
            "references": []
        }

    return {
        "answer": answer,
        "references": format_references(results)
    }


def get_socratic_response(
    question,
    student_work="",
    grade="10",
    history=None,
    topic=None,
    mode="explain"
):
    """Answer text with the textbook references appended."""

    reply = get_tutor_reply(
        question=question,
        student_work=student_work,
        grade=grade,
        history=history,
        topic=topic,
        mode=mode
    )

    if not reply["references"]:
        return reply["answer"]

    lines = "\n".join(f"- {line}" for line in reply["references"])

    return f"{reply['answer']}\n\n**Textbook references**\n{lines}"


if __name__ == "__main__":

    print("\nTUTORPATH AI TUTOR")
    print("=" * 45)

    question = input("Enter mathematics question: ").strip()
    topic = input("Chapter (optional): ").strip() or None

    print()
    print(get_socratic_response(question, topic=topic))
