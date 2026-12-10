"""Finding and loading games from the `games/` folder.

A game is a folder with `manifest.json` and `game.py` (see games/test_clicker/game.py).
Games run with all rights of the server (decision B10): only install games you trust.
"""

from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

DEFAULT_GAMES_DIR = Path(__file__).resolve().parents[2] / "games"
PAGE_KINDS = {"intro", "explain", "info", "action", "result"}


@dataclass
class Game:
    id: str
    manifest: dict
    module: ModuleType

    @property
    def name(self) -> str:
        return self.manifest["name"]

    @property
    def digits(self) -> int:
        return int(self.manifest.get("digits", 1))

    def pages(self, ctx: dict) -> list[dict]:
        pages = self.module.pages(ctx)
        if not pages or any(p.get("kind") not in PAGE_KINDS for p in pages):
            raise ValueError(f"game {self.id}: pages() must return pages of kind {sorted(PAGE_KINDS)}")
        return pages

    def feedback(self, page: dict, choices: dict, ctx: dict) -> dict:
        fn = getattr(self.module, "feedback", None)
        if fn is not None:
            return fn(page, choices, ctx)
        bars: dict[str, int] = {}
        for choice in choices.values():
            bars[choice["digits"]] = bars.get(choice["digits"], 0) + 1
        return {"bars": dict(sorted(bars.items(), key=lambda kv: int(kv[0])))}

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
        return [{k: g.manifest.get(k) for k in keys} for g in self.games.values()]
