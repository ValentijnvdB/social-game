"""Quiz: multiple choice questions, one point for each right answer.

The quizzes are made on the website and stored by the server; a run gets its quiz as
ctx["content"]:

  {"title": "...", "default_seconds": 20 | null, "questions": [
      {"text": "...", "options": ["...", "..."], "answer": 2, "seconds": 30 | null, "image": "<id>" | null}]}

`answer` is the number (1-6) of the right option. `seconds` is the time limit of a question; when
it is null the quiz's `default_seconds` counts, and 0 (or no limit anywhere) means no time limit.
`image` is the id of a picture, shown at /api/images/<id>.

Each question becomes two pages: an action page (the question) and an info page that reveals the
answer and how everyone chose. The right answer is stored under a key that starts with an
underscore, so the server never sends it to a screen before the reveal.
"""


def _seconds(question, quiz):
    seconds = question.get("seconds")
    if seconds is None:
        seconds = quiz.get("default_seconds")
    return seconds or None                           # 0 = no time limit


def pages(ctx):
    data = ctx["content"]
    out = [
        {"kind": "intro", "title": data.get("title") or "Quiz"},
        {"kind": "explain", "title": "Zo werkt het",
         "text": "Je krijgt steeds een vraag met antwoorden. Druk op het cijfer van jouw antwoord. "
                 "Je mag je keuze veranderen zolang de vraag open is: het laatste cijfer telt."},
    ]
    for n, q in enumerate(data["questions"], start=1):
        options = q["options"]
        answer = int(q["answer"])
        image = q.get("image")
        question_index = len(out)
        out.append({
            "kind": "action", "title": f"Vraag {n}", "instruction": q["text"], "options": options,
            "duration_sec": _seconds(q, data), "image": image, "_answer": answer,
        })
        out.append({
            "kind": "info", "title": f"Antwoord op vraag {n}", "about": question_index, "options": options,
            "text": f"Het goede antwoord is {answer}: {options[answer - 1]}",
            "answer": answer, "image": image,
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
