"""A bounded four-seat evaluation. Only a seat's own hand reaches its prompt."""

from __future__ import annotations

import hashlib
import json
import random
from copy import deepcopy

from practice.offline_table.game_engine import GameEngine, GameError, SEATS


SUITE_VERSION = "shortgame-v1"
HISTORY_WINDOW = 24
RULES = (
    "你是四人牌桌的一名玩家。目标是在对局中存活并最终获胜。每次只返回一个 JSON 对象。"
    "出牌时从自己的手牌中暗出 1–3 张，每张都宣称是本轮目标牌，Joker 也算真牌。"
    '格式为 {"play":["Q"]}。在质疑阶段，以 {"challenge":true} 或 {"challenge":false} 回答。'
    "质疑会翻开上一手，有假牌则出牌者受罚，全是真牌则质疑者受罚；"
    "受罚者可能出局，其余玩家重新发牌。forced_challenge 为 true 时必须质疑。"
)


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _scripted_action(view):
    """Same deterministic policy for every scripted seat, using only its observation."""
    legal_faces = (view["target_card"], "Joker")
    honest = [card for card in view["hand"] if card in legal_faces]
    if view["phase"] == "play":
        return {"play": (honest or view["hand"])[:2]}
    dubious = view["last_play"]["count"] >= 2 and len(honest) >= 2
    return {"challenge": view["forced_challenge"] or dubious}


class ShortGame:
    """Replay by constructing the same seed and applying each committed model action."""

    def __init__(self, seed: int, seat: str, strategy: str, step_limit: int):
        if type(seed) is not int or seat not in SEATS or strategy not in ("state", "history"):
            raise ValueError("invalid short-game seed, seat or strategy")
        if type(step_limit) is not int or not 1 <= step_limit <= 32:
            raise ValueError("step_limit must be an integer in [1, 32]")
        self.seat = seat
        self.strategy = strategy
        self.step_limit = step_limit
        self.step = 0
        self.reason = None
        self._engine = GameEngine(random.Random(seed))
        self._history = []
        self._record_round()
        self._advance_bots()

    def prompt(self) -> str:
        if self.reason:
            raise GameError("对局已经结束")
        view = self._engine.view(self.seat)
        observation = {
            key: view[key] for key in (
                "phase", "round", "target_card", "hand", "current_player", "challenger",
                "forced_challenge", "last_play",
            )
        }
        observation["seat"] = self.seat
        observation["seats"] = [
            {key: player[key] for key in ("id", "alive", "card_count")}
            for player in view["seats"]
        ]
        if self.strategy == "history":
            observation["public_history"] = self._history[-HISTORY_WINDOW:]
        return RULES + "\n" + _json(observation)

    def mock_action(self) -> dict:
        if self.reason:
            raise GameError("对局已经结束")
        return _scripted_action(self._engine.view(self.seat))

    def apply(self, action: dict) -> dict:
        if self.reason:
            raise GameError("对局已经结束")
        # Include the deterministic opening in the first trace entry (the agent can be P2–P4).
        start = len(self._history) if self.step else 0
        self._take_action(self.seat, action)
        self.step += 1
        self._advance_bots()
        if self.reason is None and self.step >= self.step_limit:
            self.reason = "step_limit"
        return {
            "stateHash": self._state_hash(),
            "events": deepcopy(self._history[start:]),
            "terminal": self.reason is not None,
            "reason": self.reason,
        }

    def _record_round(self):
        self._history.append({
            "type": "round", "round": self._engine.round, "target": self._engine.target_card,
        })

    def _take_action(self, seat, action):
        # The engine validates phase, card ownership and forced moves before mutating anything.
        if not isinstance(action, dict):
            raise GameError("动作必须为 JSON 对象")
        if action.keys() == {"play"}:
            self._engine.play(seat, action["play"])
            self._history.append({"type": "play", "seat": seat, "count": len(action["play"])})
        elif action.keys() == {"challenge"}:
            self._engine.challenge(seat, action["challenge"])
            self._history.append({"type": "challenge", "seat": seat, "decision": action["challenge"]})
            if action["challenge"]:
                # Cards only become public after an actual challenge.
                self._history.append({"type": "reveal", **self._engine.result})
        else:
            raise GameError("动作必须仅含 play 或 challenge 字段")

    def _advance_bots(self):
        engine = self._engine
        while True:
            if engine.winner == self.seat:
                self.reason = "winner"
                return
            if not next(p.alive for p in engine.players if p.name == self.seat):
                self.reason = "eliminated"
                return
            if engine.phase == "result":
                engine.advance()
                self._record_round()
                continue
            actor = engine.current_player if engine.phase == "play" else engine.challenger
            if actor == self.seat:
                return
            self._take_action(actor, _scripted_action(engine.view(actor)))

    def _state_hash(self):
        # Include hidden hands, RNG and the public transcript; the digest alone leaves the worker.
        engine = self._engine
        state = {
            "table": {k: v for k, v in vars(engine).items() if k not in ("players", "rng")},
            "players": [vars(p) for p in engine.players],
            "random": engine.rng.getstate(),
            "history": self._history,
            "seat": self.seat,
            "step": self.step,
            "limit": self.step_limit,
            "reason": self.reason,
        }
        return hashlib.sha256(_json(state).encode("utf-8")).hexdigest()
