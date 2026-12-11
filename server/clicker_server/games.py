"""Finding and loading games from the `games/` folder.

A game is a folder with `manifest.json` and `game.py` (see games/test_clicker/game.py).
Games run with all rights of the server (decision B10): only install games you trust.
"""

from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass, replace
from pathlib import Path
from types import ModuleType

DEFAULT_GAMES_DIR = Path(__file__).resolve().parents[2] / "games"
PAGE_KINDS = {"intro", "explain", "info", "action", "result"}


def public_page(page: dict) -> dict:
    """A page as screens may see it: keys that start with an underscore (such as the correct
    answer of a question) are private to the game and never leave the server."""
    return {k: v for k, v in page.items() if not k.startswith("_")}


@dataclass
class Game:
    id: str
    manifest: dict
    module: ModuleType
    content: dict | None = None     # what this run plays, such as a quiz; games get it as ctx["content"]

    def with_content(self, content: dict | None) -> Game:
        return replace(self, content=content)

    @property
    def name(self) -> str:
        if self.content and self.content.get("title"):
            return self.content["title"]
        return self.manifest["name"]

    @property
    def listed(self) -> bool:
        """False for games that only start with content, such as the quiz (one card per quiz)."""
        return bool(self.manifest.get("listed", True))

    def _ctx(self, ctx: dict) -> dict:
        return ctx if self.content is None else {**ctx, "content": self.content}

    @property
    def digits(self) -> int:
        return int(self.manifest.get("digits", 1))

    def pages(self, ctx: dict) -> list[dict]:
        pages = self.module.pages(self._ctx(ctx))
        if not pages or any(p.get("kind") not in PAGE_KINDS for p in pages):
            raise ValueError(f"game {self.id}: pages() must return pages of kind {sorted(PAGE_KINDS)}")
        return pages

    def feedback(self, page: dict, choices: dict, ctx: dict) -> dict:
        """What the page draws. Called for action pages, and for info pages that have an
        `about` (the index of an action page whose choices they look back on)."""
        fn = getattr(self.module, "feedback", None)
        if fn is not None:
            return fn(page, choices, self._ctx(ctx))
        bars: dict[str, int] = {}
        for choice in choices.values():
            bars[choice["digits"]] = bars.get(choice["digits"], 0) + 1
        return {"bars": dict(sorted(bars.items(), key=lambda kv: int(kv[0])))}

    def score(self, page: dict, choices: dict, ctx: dict) -> dict[str, int]:
        """Points per participant id for one action page. Games without score() give none."""
        fn = getattr(self.module, "score", None)
        return dict(fn(page, choices, self._ctx(ctx))) if fn is not None else {}

    @property
    def has_score(self) -> bool:
        return hasattr(self.module, "score")

    def is_valid_choice(self, digits: str) -> bool:
        """A choice is valid when it has at most `digits` digits and, if the game lists its
        choices, is one of them."""
        if len(digits) > self.digits:
            return False
        allowed = self.manifest.get("valid_choices")
        return allowed is None or digits in {str(a) for a in allowed}


class GameRegistry:
    def __init__(self, directory: str | Path | None = DEFAULT_GAMES_DIR):
        self.games: dict[str, Game] = {}
        if directory is not None and Path(directory).is_dir():
            for sub in sorted(Path(directory).iterdir()):
                if (sub / "manifest.json").exists() and (sub / "game.py").exists():
                    game = self._load(sub)
                    self.games[game.id] = game

    @staticmethod
    def _load(folder: Path) -> Game:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        spec = importlib.util.spec_from_file_location(f"social_game_{folder.name}", folder / "game.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return Game(manifest["id"], manifest, module)

    def get(self, game_id: str) -> Game:
        try:
            return self.games[game_id]
        except KeyError:
            raise KeyError(f"unknown game {game_id!r}") from None

    def listing(self) -> list[dict]:
        keys = ("id", "name", "description", "min_players", "max_players", "duration_min", "difficulty", "digits")
        return [{k: g.manifest.get(k) for k in keys} for g in self.games.values() if g.listed]
