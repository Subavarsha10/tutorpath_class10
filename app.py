import html
import json
import re

import pandas as pd
import streamlit as st

from src.analytics.analytics_engine import (
    get_student_analytics,
    get_student_records,
    get_students_needing_support,
    get_teacher_analytics,
)
from src.agents.diagnostic_agent import diagnose_misconception
from src.agents.socratic_agent import TUTOR_MODES, get_tutor_reply
from src.config import PROJECT_ROOT, get_secret
from src.engine.adaptive_engine import get_learning_status
from src.engine.textbook_search import get_retrieval_status
from src.engine.practice_engine import QUESTION_TYPES
from src.engine.practice_session import (
    get_mastery_topic,
    start_practice_session,
    submit_practice_response,
)

# --------------------------------------------------
# PAGE SETUP
# --------------------------------------------------

st.set_page_config(
    page_title="TutorPath | AI Maths Tutor",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

CSS = """
<style>
#MainMenu, footer {visibility: hidden;}
.block-container {padding-top: 1.6rem; max-width: 1150px;}

.tp-hero {
    background: linear-gradient(120deg, #4338CA 0%, #7C3AED 100%);
    color: #fff; border-radius: 20px; padding: 26px 30px; margin-bottom: 18px;
    box-shadow: 0 10px 30px rgba(79,70,229,.25);
}
.tp-hero h1 {color:#fff; margin:0; font-size:2rem; padding:0;}
.tp-hero p {margin:6px 0 14px 0; opacity:.92; font-size:1.02rem;}
.tp-chip {
    display:inline-block; background:rgba(255,255,255,.18); color:#fff;
    border-radius:999px; padding:4px 14px; margin-right:8px; font-size:.85rem;
}
.tp-card {
    background:#fff; border:1px solid #E3E6F3; border-radius:16px;
    padding:16px 18px; box-shadow:0 2px 10px rgba(31,35,64,.04);
}
.tp-stat-label {color:#6B7194; font-size:.8rem; text-transform:uppercase; letter-spacing:.04em;}
.tp-stat-value {color:#1F2340; font-size:1.75rem; font-weight:700; line-height:1.2;}
.tp-stat-sub {color:#6B7194; font-size:.82rem;}
.tp-question {
    background:#fff; border:1px solid #E3E6F3; border-left:6px solid #4F46E5;
    border-radius:14px; padding:18px 20px; margin:10px 0 12px 0;
    font-size:1.08rem; color:#1F2340;
}
.tp-badge {
    display:inline-block; border-radius:999px; padding:2px 12px;
    font-size:.78rem; font-weight:600;
}
.tp-b-Foundational {background:#DCFCE7; color:#166534;}
.tp-b-Intermediate {background:#FEF3C7; color:#92400E;}
.tp-b-Advanced {background:#FCE7F3; color:#9D174D;}
.tp-ok {background:#ECFDF5; border:1px solid #A7F3D0; border-radius:14px; padding:14px 18px;}
.tp-bad {background:#FEF2F2; border:1px solid #FECACA; border-radius:14px; padding:14px 18px;}
.tp-score {font-size:2.6rem; font-weight:800; color:#4F46E5;}
div[data-testid="stSidebar"] {border-right:1px solid #E3E6F3;}
button[kind="primary"] {border-radius:12px;}
</style>
"""

st.markdown(CSS, unsafe_allow_html=True)

# --------------------------------------------------
# DATA
# --------------------------------------------------

CURRICULUM_PATH = PROJECT_ROOT / "data" / "mathematics" / "curriculum.json"

with CURRICULUM_PATH.open("r", encoding="utf-8") as file:
    grades = json.load(file)["grades"]


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug[:30] or "guest"


def stat_card(label, value, sub=""):
    return (
        '<div class="tp-card">'
        f'<div class="tp-stat-label">{html.escape(str(label))}</div>'
        f'<div class="tp-stat-value">{html.escape(str(value))}</div>'
        f'<div class="tp-stat-sub">{html.escape(str(sub))}</div>'
        "</div>"
    )


def badge(level):
    level = level if level in ("Foundational", "Intermediate", "Advanced") else "Intermediate"
    return f'<span class="tp-badge tp-b-{level}">{level}</span>'


# --------------------------------------------------
# SESSION STATE
# --------------------------------------------------

defaults = {
    "messages": [],
    "practice_session": None,
    "question_index": 0,
    "answered": False,
    "results": [],
    "pending_prompt": None,
    "teacher_ok": False,
    "last_student": None,
}

for key, value in defaults.items():
    st.session_state.setdefault(key, value)


def reset_practice():
    st.session_state.practice_session = None
    st.session_state.question_index = 0
    st.session_state.answered = False
    st.session_state.results = []


# --------------------------------------------------
# SIDEBAR
# --------------------------------------------------

with st.sidebar:

    st.markdown("## 🎓 TutorPath")
    st.caption("Class 10 Mathematics · Karnataka State Board")

    nickname = st.text_input(
        "Your name or nickname",
        value="Guest",
        max_chars=30,
        help="Your progress is saved under this name. Use a nickname, not your full name.",
    )

    selected_grade = "10"

    chapter_options = grades[selected_grade]["topics"]

    selected_topic = st.selectbox(
        "Mathematics chapter",
        options=chapter_options,
        format_func=lambda name: f"{chapter_options.index(name) + 1}. {name}",
    )

    st.divider()

    if not get_secret("GROQ_API_KEY"):
        st.error("AI is not set up yet. Add GROQ_API_KEY in Secrets.")
    else:
        st.success("AI tutor connected")

    retrieval = get_retrieval_status()

    if retrieval["mode"] == "textbook":
        st.info("📚 Class 10 textbook connected")
    else:
        st.warning(
            "📚 Textbook data not found. The tutor will use general "
            "knowledge only."
        )

        if retrieval["detail"]:
            with st.expander("Technical details"):
                st.code(retrieval["detail"])

student_id = slugify(nickname)

if st.session_state.last_student != student_id:
    reset_practice()
    st.session_state.messages = []
    st.session_state.last_student = student_id

mastery_topic = get_mastery_topic(selected_grade, selected_topic)

practice = st.session_state.practice_session

if practice and (
    practice["grade"] != selected_grade
    or practice["topic"] != selected_topic
):
    reset_practice()

# --------------------------------------------------
# HEADER
# --------------------------------------------------

st.markdown(
    f"""
    <div class="tp-hero">
      <h1>Hello, {html.escape(nickname.strip() or "Guest")} 👋</h1>
      <p>Learn mathematics through guided hints, not shortcuts.</p>
      <span class="tp-chip">Class {selected_grade}</span>
      <span class="tp-chip">{html.escape(selected_topic)}</span>
    </div>
    """,
    unsafe_allow_html=True,
)

status = get_learning_status(student_id, mastery_topic)
accuracy = (
    round(status["correct_answers"] / status["attempts"] * 100)
    if status["attempts"] else 0
)

c1, c2, c3, c4 = st.columns(4)

c1.markdown(
    stat_card("Mastery", f"{status['mastery_score']}/100", "this chapter"),
    unsafe_allow_html=True,
)
c2.markdown(
    stat_card("Your level", status["difficulty"], "next practice difficulty"),
    unsafe_allow_html=True,
)
c3.markdown(
    stat_card("Attempts", status["attempts"], "questions answered"),
    unsafe_allow_html=True,
)
c4.markdown(
    stat_card("Accuracy", f"{accuracy}%", f"{status['correct_answers']} correct"),
    unsafe_allow_html=True,
)

st.progress(status["mastery_score"] / 100)

tutor_tab, practice_tab, progress_tab, teacher_tab = st.tabs(
    ["🤖 Ask the Tutor", "🎯 Practice", "📈 My Progress", "🧑‍🏫 Teacher View"]
)

# ==================================================
# TAB 1: TUTOR
# ==================================================

def show_references(references):
    if references:
        with st.expander("📖 Textbook references", expanded=True):
            for line in references:
                st.markdown(f"- {line}")


with tutor_tab:

    top_left, top_right = st.columns([5, 1])

    mode_key = top_left.radio(
        "How should the tutor help?",
        options=list(TUTOR_MODES.keys()),
        format_func=lambda key: TUTOR_MODES[key],
        horizontal=True,
        key="tutor_mode",
        help=(
            "Explain the concept: full explanation with an example. "
            "Solve step by step: a complete worked solution. "
            "Guide me with hints: you try, the tutor guides."
        ),
    )

    if top_right.button("Clear chat", width="stretch"):
        st.session_state.messages = []
        st.rerun()

    with st.expander("✍️ Add my working (optional)"):
        student_work = st.text_area(
            "Paste the steps you tried so the tutor can spot mistakes",
            key="tutor_work",
            height=90,
            placeholder="Example: 2(x + 3) = 2x + 3",
        )

    if not st.session_state.messages:

        st.markdown("**Try one of these:**")

        starters = [
            f"Explain the main ideas of {selected_topic} with an example.",
            f"What mistakes do students often make in {selected_topic}?",
            f"Show me a typical exam question from {selected_topic} and solve it.",
        ]

        cols = st.columns(len(starters))

        for col, text in zip(cols, starters):
            if col.button(text, key=f"starter_{text[:24]}", width="stretch"):
                st.session_state.pending_prompt = text
                st.rerun()

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            show_references(message.get("references"))

    prompt = st.chat_input("Ask a mathematics question...")

    if st.session_state.pending_prompt:
        prompt = st.session_state.pending_prompt
        st.session_state.pending_prompt = None

    if prompt:

        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.messages
        ]

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Preparing a clear explanation..."):
                reply = get_tutor_reply(
                    question=prompt,
                    student_work=student_work,
                    grade=selected_grade,
                    history=history,
                    topic=selected_topic,
                    mode=mode_key,
                )

            st.markdown(reply["answer"])
            show_references(reply["references"])

        st.session_state.messages.append({"role": "user", "content": prompt})
        st.session_state.messages.append({
            "role": "assistant",
            "content": reply["answer"],
            "references": reply["references"],
        })

# ==================================================
# TAB 2: PRACTICE
# ==================================================

TYPE_LABEL = {
    "mcq": "Multiple choice",
    "fill": "Fill in the blanks",
    "steps": "Step-by-step",
    "short": "Short answer",
}

TYPE_HELP = {
    "mcq": "Choose the correct option.",
    "fill": "Fill in each blank. Examples: 12, 5/6, x = 4, 2x + 6.",
    "steps": "Solve it one step at a time. Type a short result for each step.",
    "short": "Type your final answer. Examples: 12, 5/6, x = 4, 2x + 6.",
}


def render_answer_form(current, index):
    """Show the right inputs for the question type. Returns (submitted, response)."""

    qtype = current.get("type", "short")

    with st.form(key=f"answer_form_{index}"):

        st.caption(TYPE_HELP[qtype])

        if qtype == "mcq":

            labels = [
                f"{'ABCD'[i]}) {text}"
                for i, text in enumerate(current["options"])
            ]

            choice = st.radio(
                "Choose your answer",
                options=labels,
                index=None,
                key=f"mcq_{index}",
            )

            response = choice[0] if choice else ""

        elif qtype == "fill":

            response = [
                st.text_input(
                    f"Blank {i + 1}" if len(current["answers"]) > 1 else "Your answer",
                    key=f"fill_{index}_{i}",
                )
                for i in range(len(current["answers"]))
            ]

        elif qtype == "steps":

            response = [
                st.text_input(
                    f"Step {i + 1}: {step['instruction']}",
                    key=f"step_{index}_{i}",
                )
                for i, step in enumerate(current["steps"])
            ]

        else:

            response = st.text_input(
                "Your answer",
                key=f"short_{index}",
                placeholder="Examples: 12, 5/6, x = 4, 2x + 6",
            )

        submitted = st.form_submit_button("Submit answer", type="primary")

    return submitted, response


def response_is_empty(qtype, response):
    if qtype == "mcq" or qtype == "short":
        return not str(response).strip()

    return not all(str(item).strip() for item in response)


with practice_tab:

    practice = st.session_state.practice_session

    if practice is None:

        st.markdown("### Start a practice session")
        st.write(
            f"Questions are made for **Class {selected_grade} · {selected_topic}** "
            f"at **{status['difficulty']}** level, based on your mastery."
        )

        type_key = st.radio(
            "Question type",
            options=list(QUESTION_TYPES.keys()),
            format_func=lambda key: QUESTION_TYPES[key],
            horizontal=True,
            index=3,
            help=(
                "Mixed gives you a blend of multiple choice, fill in the "
                "blanks and step-by-step questions."
            ),
        )

        question_count = st.select_slider(
            "Number of questions", options=[5, 10, 15, 20], value=5
        )

        if st.button("Start practice", type="primary"):

            try:
                with st.spinner("Preparing your questions..."):
                    st.session_state.practice_session = start_practice_session(
                        student_id=student_id,
                        topic=selected_topic,
                        grade=selected_grade,
                        number=question_count,
                        question_type=type_key,
                    )

                st.session_state.question_index = 0
                st.session_state.answered = False
                st.session_state.results = []
                st.rerun()

            except Exception as error:
                st.error(f"Could not start practice: {error}")

    else:

        questions = practice["questions"]
        index = st.session_state.question_index
        total = len(questions)

        if index < total:

            current = questions[index]
            qtype = current.get("type", "short")

            head_left, head_right = st.columns([3, 2])
            head_left.markdown(f"### Question {index + 1} of {total}")
            head_right.markdown(
                f'<div style="text-align:right">'
                f'<span class="tp-badge" style="background:#E0E7FF;color:#3730A3">'
                f'{TYPE_LABEL[qtype]}</span> {badge(current["difficulty"])}</div>',
                unsafe_allow_html=True,
            )

            st.progress(index / total)

            st.markdown(
                f'<div class="tp-question">{html.escape(current["question"])}</div>',
                unsafe_allow_html=True,
            )

            if not practice["grounded"]:
                st.caption(
                    "Based on the standard syllabus (textbook text not found)."
                )

            if not st.session_state.answered:

                with st.expander("💡 Need a hint?"):
                    st.write(current["hint"])

                submitted, response = render_answer_form(current, index)

                if submitted:

                    if response_is_empty(qtype, response):
                        st.warning(
                            "Please choose an answer first."
                            if qtype == "mcq"
                            else "Please fill in every box first."
                        )

                    else:
                        result = submit_practice_response(
                            student_id=student_id,
                            topic=practice["mastery_topic"],
                            question=current,
                            response=response,
                        )

                        st.session_state.results.append(result)
                        st.session_state.answered = True
                        st.rerun()

                if st.button("Quit session"):
                    reset_practice()
                    st.rerun()

            else:

                result = st.session_state.results[-1]
                box = "tp-ok" if result["is_correct"] else "tp-bad"
                icon = "✅" if result["is_correct"] else "❌"

                st.markdown(
                    f'<div class="{box}"><b>{icon} {html.escape(result["feedback"])}</b></div>',
                    unsafe_allow_html=True,
                )

                for part in result["parts"]:
                    mark = "✅" if part["correct"] else "❌"
                    shown = part["student"] if str(part["student"]).strip() else "(blank)"

                    if part["correct"]:
                        st.markdown(f"{mark} **{part['label']}**: {shown}")
                    else:
                        st.markdown(
                            f"{mark} **{part['label']}**: you wrote `{shown}` "
                            f"· correct answer `{part['expected']}`"
                        )

                if not result["is_correct"] and result["question_type"] in ("fill", "short", "steps"):
                    try:
                        diagnosis = diagnose_misconception(
                            question=result["question"],
                            student_work=result["student_answer"],
                            expected_answer=result["expected_answer"],
                        )

                        if (
                            diagnosis["detected"]
                            and diagnosis["misconception"]
                            != "Unclassified algebraic error"
                        ):
                            st.warning(
                                f"**Possible misconception: {diagnosis['misconception']}**  \n"
                                f"{diagnosis['explanation']}  \n"
                                f"*Think about:* {diagnosis['hint']}"
                            )
                    except Exception:
                        pass

                st.markdown("**Explanation**")
                st.info(result["explanation"])

                st.caption(
                    f"Mastery is now {result['mastery_score']}/100 "
                    f"({result['correct_answers']} correct out of "
                    f"{result['attempts']} attempts in this chapter)."
                )

                last = index + 1 >= total
                label = "See my results" if last else "Next question →"

                if st.button(label, type="primary"):
                    st.session_state.question_index += 1
                    st.session_state.answered = False
                    st.rerun()

        else:

            results = st.session_state.results
            correct = sum(1 for r in results if r["is_correct"])
            percent = round(correct / total * 100) if total else 0

            st.markdown("### Session complete 🎉")

            s1, s2 = st.columns([1, 2])

            s1.markdown(
                f'<div class="tp-card"><div class="tp-stat-label">Score</div>'
                f'<div class="tp-score">{correct}/{total}</div>'
                f'<div class="tp-stat-sub">{percent}% correct</div></div>',
                unsafe_allow_html=True,
            )

            if percent >= 80:
                s2.success("Excellent work! You are ready for harder questions.")
            elif percent >= 50:
                s2.info("Good effort. Review the explanations for the ones you missed.")
            else:
                s2.warning(
                    "Keep going. Ask the tutor about the concepts you found hard, "
                    "then try another session."
                )

            review = pd.DataFrame([
                {
                    "Type": TYPE_LABEL[r["question_type"]],
                    "Question": r["question"],
                    "Your answer": r["student_answer"],
                    "Correct answer": r["expected_answer"],
                    "Result": "✅" if r["is_correct"] else "❌",
                }
                for r in results
            ])

            st.dataframe(review, width="stretch", hide_index=True)

            by_type = {}

            for r in results:
                label = TYPE_LABEL[r["question_type"]]
                got, out_of = by_type.get(label, (0, 0))
                by_type[label] = (got + r["is_correct"], out_of + 1)

            if len(by_type) > 1:
                st.markdown(
                    "**By question type:** "
                    + " · ".join(f"{k} {v[0]}/{v[1]}" for k, v in by_type.items())
                )

            if st.button("Start another session", type="primary"):
                reset_practice()
                st.rerun()

# ==================================================
# TAB 3: MY PROGRESS
# ==================================================

with progress_tab:

    student_data = get_student_analytics(student_id)
    records = get_student_records(student_id)

    if not records:
        st.info("No practice yet. Complete a practice session to see your progress here.")

    else:

        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Average mastery", f"{student_data['mastery_score']}/100")
        p2.metric("Total attempts", student_data["total_attempts"])
        p3.metric("Correct answers", student_data["correct_answers"])
        p4.metric("Accuracy", f"{student_data['accuracy']}%")

        frame = pd.DataFrame(records).rename(columns={
            "topic": "Chapter",
            "mastery_score": "Mastery",
            "attempts": "Attempts",
            "correct_answers": "Correct",
        })

        st.markdown("#### Mastery by chapter")
        st.bar_chart(frame.set_index("Chapter")["Mastery"], height=320)

        weakest = frame.sort_values("Mastery").iloc[0]

        if weakest["Mastery"] < 40:
            st.warning(f"Focus area: **{weakest['Chapter']}** (mastery {weakest['Mastery']}/100).")
        else:
            st.success("You are doing well across your chapters. Try a harder level!")

        st.dataframe(
            frame[["Chapter", "Mastery", "Attempts", "Correct"]],
            width="stretch",
            hide_index=True,
        )

# ==================================================
# TAB 4: TEACHER VIEW
# ==================================================

with teacher_tab:

    passcode = get_secret("TEACHER_PASSCODE")

    teacher_data = get_teacher_analytics()

    t1, t2, t3, t4 = st.columns(4)
    t1.metric("Students", teacher_data["total_students"])
    t2.metric("Total attempts", teacher_data["total_attempts"])
    t3.metric("Average mastery", f"{teacher_data['average_mastery']}/100")
    t4.metric("Average accuracy", f"{teacher_data['average_accuracy']}%")

    if not passcode:

        st.info(
            "Student-level details are hidden. Set TEACHER_PASSCODE in "
            "Streamlit Secrets (or .env) to unlock them for teachers."
        )

    elif not st.session_state.teacher_ok:

        entered = st.text_input("Teacher passcode", type="password")

        if entered:
            if entered == passcode:
                st.session_state.teacher_ok = True
                st.rerun()
            else:
                st.error("Incorrect passcode.")

    if st.session_state.teacher_ok:

        if teacher_data["students"]:

            frame = pd.DataFrame(teacher_data["students"])

            st.markdown("#### Student records")
            st.dataframe(frame, width="stretch", hide_index=True)

            chart = frame.copy()
            chart["Student · chapter"] = chart["student_id"] + " · " + chart["topic"]

            st.markdown("#### Mastery comparison")
            st.bar_chart(chart.set_index("Student · chapter")["mastery_score"], height=340)

        else:
            st.info("No student records yet.")

        support = get_students_needing_support()

        st.markdown("#### Students needing support")

        if support:
            st.warning(f"{len(support)} records have mastery below 40.")
            st.dataframe(pd.DataFrame(support), width="stretch", hide_index=True)
        else:
            st.success("No student currently needs foundational support.")

st.caption("TutorPath · Class 10 Mathematics · Karnataka State Board")
