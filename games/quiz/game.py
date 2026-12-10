"""Quiz: multiple choice questions, one point for each right answer.

The questions are in questions.json next to this file:

  {"title": "...", "questions": [
      {"text": "...", "options": ["...", "..."], "answer": 2, "seconds": 30}]}

`answer` is the number (1-6) of the right option, `seconds` is optional (no time limit when left
out). Each question becomes two pages: an action page (the question) and an info page that
reveals the answer and how everyone chose. The right answer is stored under a key that starts
with an underscore, so the server never sends it to a screen before the reveal.
"""

import json
from pathlib import Path

_FILE = Path(__file__).with_name("questions.json")


def _load():
    return json.loads(_FILE.read_text(encoding="utf-8"))


def pages(ctx):
    data = _load()
    out = [
        {"kind": "intro", "title": data.get("title", "Quiz")},
        {"kind": "explain", "title": "Zo werkt het",
         "text": "Je krijgt steeds een vraag met antwoorden. Druk op het cijfer van jouw antwoord. "
                 "Je mag je keuze veranderen zolang de vraag open is: het laatste cijfer telt."},
    ]
    for n, q in enumerate(data["questions"], start=1):
        options = q["options"]
        question_index = len(out)
        out.append({
            "kind": "action", "title": f"Vraag {n}", "instruction": q["text"], "options": options,
            "duration_sec": q.get("seconds"), "_answer": int(q["answer"]),
        })
        out.append({
            "kind": "info", "title": f"Antwoord op vraag {n}", "about": question_index, "options": options,
            "text": f"Het goede antwoord is {q['answer']}: {options[int(q['answer']) - 1]}",
            "answer": int(q["answer"]),
        })
    out.append({"kind": "result", "title": "Einduitslag"})
    return out


def _answer(page):
    """The right answer of a question page, or of the info page that looks back on it."""
    return page.get("_answer", page.get("answer"))


def feedback(page, choices, ctx):
    if page["kind"] == "action":
        return {}                                     # nothing is shown before the reveal
    bars = {str(i + 1): 0 for i in range(len(page["options"]))}
    for choice in choices.values():
        if choice["digits"] in bars:
            bars[choice["digits"]] += 1
    return {"bars": bars, "highlight": str(page["answer"])}


def score(page, choices, ctx):
    right = _answer(page)
    return {pid: 1 if c["digits"] == str(right) else 0 for pid, c in choices.items()}
