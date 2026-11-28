"""Build the Class 10 textbook search index from the two textbook PDFs.

Usage (from the project folder):
    python scripts/build_index.py path/to/Part1.pdf path/to/Part2.pdf

It writes data/class10/chunks.json, which the app searches at run time.
Needs:  pip install pymupdf
"""

import json
import re
import sys
from pathlib import Path

import pymupdf

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "class10" / "chunks.json"

# PDF page ranges (1-based, inclusive) found in the 2026-27 Karnataka Class X books.
# (part, chapter number, chapter name, first page, last page, kind)
CHAPTERS = [
    (1, 1, "Real Numbers", 13, 21),
    (1, 2, "Polynomials", 22, 35),
    (1, 3, "Pair of Linear Equations in Two Variables", 36, 49),
    (1, 4, "Quadratic Equations", 50, 59),
    (1, 5, "Arithmetic Progressions", 60, 83),
    (1, 6, "Triangles", 84, 109),
    (1, 7, "Coordinate Geometry", 110, 123),
    (2, 8, "Introduction to Trigonometry", 5, 24),
    (2, 9, "Some Applications of Trigonometry", 25, 35),
    (2, 10, "Circles", 36, 45),
    (2, 11, "Areas Related to Circles", 46, 52),
    (2, 12, "Surface Areas and Volumes", 53, 62),
    (2, 13, "Statistics", 63, 93),
    (2, 14, "Probability", 94, 109),
]

# Answers and hints sections (kept as a separate kind so they are never
# shown to the student as teaching text).
ANSWERS = {1: (145, 152), 2: (122, 126)}

CHUNK_SIZE = 900
OVERLAP = 150

SECTION = re.compile(r"^(\d{1,2}\.\d{1,2})\s+([A-Z][^\n]{3,70})$")
UNWANTED = re.compile(
    r"^(NOT TO BE REPUBLISHED|@KTBS|MATHEMATICS|\d{1,3}|ED|SH|BL|EP S|"
    r"R TB|U|BE @K|N|O|T|TO|I)$"
)


def page_text(page):
    """Horizontal text only. The rotated 'TO BE REPUBLISHED' watermark is dropped."""

    lines = []

    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):

            dx, dy = line.get("dir", (1, 0))

            if abs(dy) > 0.2:
                continue

            text = "".join(span["text"] for span in line["spans"]).strip()

            if text and not UNWANTED.match(text):
                lines.append(text)

    return "\n".join(lines)


def detect_printed_number(page):
    """Page number printed at the top of a textbook page (None if unclear)."""

    lines = []

    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            if abs(line.get("dir", (1, 0))[1]) > 0.2:
                continue
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                lines.append(text)

    top = lines[:4]

    for i, text in enumerate(top):
        if text.isdigit() and i + 1 < len(top) and top[i + 1] == "MATHEMATICS":
            return int(text)

        if text.isupper() and len(text) > 5 and i + 1 < len(top) \
                and top[i + 1].isdigit():
            return int(top[i + 1])

    return None


def printed_page_map(doc, first, last):
    """pdf page -> printed page.

    Uses the number printed on each page when it agrees with the chapter's
    usual offset, and the offset itself otherwise (opening pages print a
    different, combined-book number).
    """

    detected = {}

    for p in range(first, last + 1):
        number = detect_printed_number(doc[p - 1])

        if number is not None:
            detected[p] = number

    if not detected:
        return {p: p for p in range(first, last + 1)}

    offsets = [p - n for p, n in detected.items()]
    offset = max(set(offsets), key=offsets.count)

    result = {}
    previous = None

    for p in range(first, last + 1):
        implied = p - offset

        if p in detected and abs(detected[p] - implied) <= 1:
            value = detected[p]
        elif previous is not None:
            value = previous + 1
        else:
            value = implied

        result[p] = value
        previous = value

    return result


def classify(text):
    head = text[:200].upper()

    if "EXERCISE" in head:
        return "exercise"

    if re.search(r"\bExample\s+\d+", text):
        return "example"

    return "concept"


def chunk_pages(pages):
    """pages = [(page_number, text)] -> list of chunk dicts."""

    chunks = []
    buffer = ""
    buffer_pages = []
    section = ""

    def flush():
        nonlocal buffer, buffer_pages

        body = re.sub(r"[ \t]+", " ", buffer).strip()

        if len(body) > 120:
            chunks.append({
                "section": section,
                "page": buffer_pages[0] if buffer_pages else None,
                "kind": classify(body),
                "text": body,
            })

        buffer = buffer[-OVERLAP:] if len(buffer) > OVERLAP else ""
        buffer_pages = buffer_pages[-1:] if buffer_pages else []

    for page_number, text in pages:
        for line in text.splitlines():

            match = SECTION.match(line.strip())

            if match:
                flush()
                buffer = ""
                section = f"{match.group(1)} {match.group(2)}"

            buffer += line + "\n"

            if page_number not in buffer_pages:
                buffer_pages.append(page_number)

            if len(buffer) >= CHUNK_SIZE:
                flush()

    flush()

    return chunks


def main(part1_path, part2_path):
    docs = {
        1: pymupdf.open(part1_path),
        2: pymupdf.open(part2_path),
    }

    all_chunks = []

    for part, number, name, first, last in CHAPTERS:

        printed = printed_page_map(docs[part], first, last)

        pages = [
            (printed[p], page_text(docs[part][p - 1]))
            for p in range(first, last + 1)
        ]

        for chunk in chunk_pages(pages):
            chunk.update({
                "chapter_number": number,
                "chapter": name,
                "part": part,
            })
            all_chunks.append(chunk)

    # Answers / hints, tagged by part (used only to check generated questions).
    for part, (first, last) in ANSWERS.items():
        text = "\n".join(
            page_text(docs[part][p - 1]) for p in range(first, last + 1)
        )

        all_chunks.append({
            "chapter_number": 0,
            "chapter": "Answers and Hints",
            "part": part,
            "section": "",
            "page": None,
            "kind": "answers",
            "text": text,
        })

    for index, chunk in enumerate(all_chunks):
        chunk["id"] = index

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    OUTPUT.write_text(
        json.dumps(all_chunks, ensure_ascii=False, indent=0),
        encoding="utf-8"
    )

    print(f"Wrote {len(all_chunks)} chunks to {OUTPUT}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)

    main(sys.argv[1], sys.argv[2])
