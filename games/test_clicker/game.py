"""Test je clicker: the first example game and the template for new games.

A game is a pure description (decision B11): it keeps no state. The server calls these
functions with plain data and recomputes everything from the database, so a restart or a
late button event never loses anything.

Interface used by the server:

  pages(ctx) -> list of page dicts. A page has a `kind`: intro, explain, info, action or result.
      An action page may have `instruction` and `duration_sec` (None = no time limit).
  feedback(page, choices, ctx) -> dict (optional)
      `choices` maps participant id to {"digits": "12", "ts_us": ...}: the last valid number of
      each participant in the running action. The returned dict is drawn by the standard
      game page: {"bars": {"1": 3, ...}} is a bar per number, {"standings": [...]} a ranking.
      Without this function the server draws one bar per chosen number.

`ctx` has `participants` (id and name of everyone playing) and `digits` (the maximum number of
digits of a choice, from manifest.json).
"""


def pages(ctx):
    return [
        {"kind": "intro", "title": "Test je clicker"},
        {
            "kind": "explain",
            "title": "Zo werkt het",
            "text": (
                "Druk op een cijfer van 1 tot 6 en je ziet je naam en je getal op het scherm. "
                "Wil je een getal van twee cijfers? Druk twee cijfers snel achter elkaar en houd "
                "het laatste cijfer even ingedrukt."
            ),
        },
        {"kind": "action", "title": "Probeer je clicker", "instruction": "Druk op een cijfer op je clicker", "duration_sec": None},
        {"kind": "result", "title": "Klaar"},
    ]


def feedback(page, choices, ctx):
    bars = {}
    for choice in choices.values():
        bars[choice["digits"]] = bars.get(choice["digits"], 0) + 1
    return {"bars": dict(sorted(bars.items(), key=lambda kv: int(kv[0])))}
