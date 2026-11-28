# TutorPath: Class 10 Mathematics

An AI maths tutor for Karnataka State Board Class 10 (English medium). It guides students with Socratic hints instead of giving answers, creates practice questions from the textbook, checks answers by mathematical equivalence, tracks mastery for each of the 14 chapters, and shows progress dashboards for students and teachers.

## Run on your computer

    python -m venv venv
    venv\Scripts\activate            (Windows)    or    source venv/bin/activate
    pip install -r requirements.txt
    copy .env.example .env           then put your GROQ_API_KEY inside .env
    streamlit run app.py

## Deploy on Streamlit Community Cloud

1. Push this folder to GitHub (do not upload .env).
2. Create the app on share.streamlit.io with app.py as the main file.
3. Open App settings, then Secrets, and paste:

       GROQ_API_KEY = "your key"
       TEACHER_PASSCODE = "choose a passcode"     (optional)

4. Deploy. There is nothing else to download.

## Practice question types

Choose the type before starting a session:

- Multiple choice: four options, one correct.
- Fill in the blanks: one or two blanks per question.
- Step-by-step solving: the problem is split into 3 to 5 guided steps with a short answer for each; the final step decides if the question counts, and the results show partial credit for the steps.
- Mixed: a blend of all three types.

All answers are checked by mathematical equivalence (for example 1/2 and 0.5, x = 5 and 5), and every session is adaptive to the student's mastery in that chapter.

## Tutor modes

- Explain the concept: a structured explanation (short answer, idea, worked example, common mistakes, a question to try).
- Solve step by step: a complete worked solution with a check.
- Guide me with hints: the tutor explains the idea and gives the next hint without the final answer.

Every reply ends with textbook references (chapter, section, printed page, and the Example or Exercise numbers) taken from the passages that were actually retrieved, so the AI cannot invent them. Formulas are shown with proper maths formatting.

## How the textbook is used

The two textbook PDFs were converted once into data/class10/chunks.json (390 passages, tagged by chapter, section, page and type: concept, worked example, exercise). The app searches this file with keyword ranking. The tutor retrieves passages from the chapter the student selected, and every practice session samples different passages from that chapter, so questions stay in the textbook's style but vary each time. The answer-key pages are stored separately and never shown to students.

To rebuild the file from the PDFs:

    pip install -r requirements-dev.txt
    python scripts/build_index.py Part1.pdf Part2.pdf

## Tests

    python -m pytest tests          (25 tests, no API key needed)
    python -m src.evaluation.test_tutorpath

## Things to know

- The PDFs are copyrighted school textbooks marked "not to be republished", and chunks.json contains their text. Keep your GitHub repository private (Streamlit Cloud can deploy private repositories).
- Some mathematical symbols (not-equal signs, square roots, fraction bars) were lost when the text was extracted from the PDFs. The AI is told this and uses its own correct mathematics, but passages should not be displayed to students as they are.
- Progress is stored in SQLite and is erased whenever Streamlit Cloud restarts the app. Use a hosted database if you need permanent records.
- A nickname is not a password; anyone can type the same nickname.
- Never put your API key in code or in GitHub. If a key is ever shared publicly, delete it in the Groq console and create a new one.
