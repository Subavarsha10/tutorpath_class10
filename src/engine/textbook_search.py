"""Search over the Class 10 Karnataka mathematics textbook.

The textbook text lives in data/class10/chunks.json (built once by
scripts/build_index.py). Search is plain BM25 keyword ranking in pure
Python, so there is nothing to download and nothing heavy to load.
"""

import json
import math
import random
import re
from collections import Counter

from src.config import PROJECT_ROOT

CHUNKS_PATH = PROJECT_ROOT / "data" / "class10" / "chunks.json"

STOPWORDS = {
    "the", "a", "an", "of", "to", "in", "and", "or", "is", "are", "was",
    "for", "on", "with", "as", "by", "at", "be", "this", "that", "it",
    "how", "what", "why", "do", "does", "can", "i", "me", "my", "we",
    "you", "your", "from", "if", "then", "find", "show", "explain",
}

K1 = 1.5
B = 0.75

_index = None
_load_error = ""


def _tokens(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w for w in words if w not in STOPWORDS and len(w) > 1]


def _load():
    global _index, _load_error

    if _index is not None:
        return _index

    try:
        chunks = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
    except Exception as error:
        _load_error = f"{type(error).__name__}: {error}"
        _index = {"chunks": [], "tf": [], "df": Counter(), "avg": 1.0}
        return _index

    tf_list = []
    df = Counter()

    for chunk in chunks:
        counts = Counter(_tokens(chunk["section"] + " " + chunk["text"]))
        tf_list.append(counts)
        df.update(counts.keys())

    lengths = [sum(c.values()) for c in tf_list] or [1]

    _index = {
        "chunks": chunks,
        "tf": tf_list,
        "df": df,
        "avg": sum(lengths) / len(lengths),
    }

    return _index


def get_retrieval_status():
    index = _load()

    if index["chunks"]:
        return {
            "mode": "textbook",
            "label": "Class 10 textbook loaded",
            "detail": f"{len(index['chunks'])} sections indexed",
        }

    return {
        "mode": "missing",
        "label": "Textbook data missing",
        "detail": _load_error or "data/class10/chunks.json is empty.",
    }


def get_chapters():
    """Chapter names in book order."""

    seen = {}

    for chunk in _load()["chunks"]:
        if chunk["chapter_number"] > 0:
            seen[chunk["chapter_number"]] = chunk["chapter"]

    return [seen[number] for number in sorted(seen)]


def _score(index, position, query_terms):
    counts = index["tf"][position]
    length = sum(counts.values()) or 1
    total = len(index["chunks"])
    score = 0.0

    for term in query_terms:
        frequency = counts.get(term, 0)

        if not frequency:
            continue

        df = index["df"].get(term, 0)
        idf = math.log(1 + (total - df + 0.5) / (df + 0.5))

        score += idf * (
            frequency * (K1 + 1)
            / (frequency + K1 * (1 - B + B * length / index["avg"]))
        )

    return score


def _format(chunk, score=None):
    label = f"Class X Mathematics, Part {chunk['part']}, {chunk['chapter']}"

    if chunk["section"]:
        label += f" ({chunk['section']})"

    return {
        "text": chunk["text"],
        "metadata": {
            "source": label,
            "page_number": chunk["page"],
            "chapter": chunk["chapter"],
            "chapter_number": chunk["chapter_number"],
            "section": chunk["section"],
            "part": chunk["part"],
            "kind": chunk["kind"],
        },
        "distance": None if score is None else -score,
    }


def search_textbook(query, chapter=None, top_k=3):
    """Best matching textbook passages. Searches the chapter first."""

    index = _load()
    terms = _tokens(query)

    if not terms or not index["chunks"]:
        return []

    def rank(candidates):
        scored = [
            (_score(index, i, terms), i) for i in candidates
        ]
        scored = [item for item in scored if item[0] > 0]
        scored.sort(reverse=True)
        return scored

    usable = [
        i for i, c in enumerate(index["chunks"]) if c["kind"] != "answers"
    ]

    results = []

    if chapter:
        in_chapter = [
            i for i in usable if index["chunks"][i]["chapter"] == chapter
        ]
        results = rank(in_chapter)[:top_k]

    if len(results) < top_k:
        taken = {i for _, i in results}
        extra = [item for item in rank(usable) if item[1] not in taken]
        results += extra[: top_k - len(results)]

    return [
        _format(index["chunks"][i], score) for score, i in results
    ]


def search_grade_knowledge(query, grade="10", top_k=3, chapter=None):
    """Kept for older callers. Only Class 10 exists in this version."""

    if str(grade) != "10":
        return []

    return search_textbook(query, chapter=chapter, top_k=top_k)


def sample_chapter_context(chapter, count=6):
    """A varied random selection of passages from one chapter.

    Used for practice questions so every session sees different material.
    Worked examples and exercises are favoured because they show the
    style of question the textbook uses.
    """

    index = _load()

    pool = [
        c for c in index["chunks"]
        if c["chapter"] == chapter and c["kind"] != "answers"
    ]

    if not pool:
        return []

    favoured = [c for c in pool if c["kind"] in ("example", "exercise")]
    concepts = [c for c in pool if c["kind"] == "concept"]

    chosen = random.sample(favoured, min(len(favoured), count - 2))
    chosen += random.sample(concepts, min(len(concepts), count - len(chosen)))

    return [_format(c) for c in chosen]


def format_references(results, limit=3):
    """Readable textbook references built from retrieved passages.

    These come from the retrieved text itself (never invented by the AI):
    chapter, section, printed page and any Example / Exercise / Theorem
    numbers that appear in the passage.
    """

    grouped = {}

    for result in results:
        meta = result["metadata"]
        key = (meta["chapter_number"], meta["section"])

        entry = grouped.setdefault(key, {
            "meta": meta, "pages": [], "items": []
        })

        if meta["page_number"] and meta["page_number"] not in entry["pages"]:
            entry["pages"].append(meta["page_number"])

        text = result["text"]

        for label, pattern in (
            ("Example", r"\bExample\s+(\d{1,2})\b"),
            ("Theorem", r"\bTheorem\s+(\d{1,2}\.\d{1,2})\b"),
            ("Exercise", r"\bEXERCISE\s+(\d{1,2}\.\d{1,2})\b"),
        ):
            for number in re.findall(pattern, text):
                item = f"{label} {number}"

                if item not in entry["items"]:
                    entry["items"].append(item)

    references = []

    for (chapter_number, section), entry in list(grouped.items())[:limit]:
        meta = entry["meta"]

        line = f"Chapter {chapter_number}: {meta['chapter']}"

        if section:
            line += f", Section {section}"

        pages = sorted(entry["pages"])
        where = f"Part {meta['part']}"

        if pages:
            where += (
                f", page {pages[0]}" if len(pages) == 1
                else f", pages {pages[0]}-{pages[-1]}"
            )

        line += f" ({where})"

        if entry["items"]:
            items = sorted(
                entry["items"],
                key=lambda t: (
                    t.split()[0],
                    [int(n) for n in t.split()[1].split(".")]
                )
            )
            line += " - " + ", ".join(items[:4])

        references.append(line)

    return references
