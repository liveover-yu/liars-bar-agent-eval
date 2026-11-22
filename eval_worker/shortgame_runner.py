"""Replay a committed short game and evaluate one budgeted player action."""

import json

from .decisions import SuiteMismatch, invoke_model
from .shortgame import ShortGame


class ReplayMismatch(ValueError):
    """The installed rules did not reproduce the committed trajectory."""


def restore_game(config, seed, rows):
    game = ShortGame(seed, config["seat"], config["strategy"], config["stepLimit"])
    for index, row in enumerate(rows, 1):
        if row["step"] != index or row["prompt"] != game.prompt():
            raise ReplayMismatch(f"observation or step number differs at step {index}")
        try:
            transition = game.apply(row["action"])
        except ValueError as exc:
            raise ReplayMismatch(f"committed action is no longer legal at step {index}") from exc
        for key in ("stateHash", "events", "terminal", "reason"):
            if transition[key] != row.get(key):
                raise ReplayMismatch(f"{key} differs at step {index}")
    return game


def request_decision(game, config, seed, *, client_factory=None):
    """Request one decision. The graph has already reserved this attempt."""
    prompt = game.prompt()
    result = {
        "step": game.step + 1, "prompt": prompt, "action": None,
        "stateHash": None, "events": [], "terminal": False, "reason": None,
        "outcome": "SUCCESS", "retryable": False, "errorType": None, "errorMessage": None,
    }
    if config["mode"] == "mock":
        result.update(
            content=json.dumps(game.mock_action(), ensure_ascii=False),
            modelVersion="mock-shortgame-v1", promptTokens=0, completionTokens=0,
        )
    elif config["mode"] == "llm":
        response = invoke_model(prompt, config, seed, client_factory=client_factory)
        result.update(response)
    else:
        raise SuiteMismatch("unknown short-game evaluation mode")
    return result


def apply_decision(game, response):
    """Stage the action locally. Only a control-plane acknowledgement makes it durable."""
    try:
        action = json.loads(response["content"])
        if not isinstance(action, dict):
            raise ValueError("expected a JSON object")
    except (ValueError, TypeError):
        return dict(response, outcome="ERROR", retryable=True, errorType="FORMAT",
                    errorMessage="expected a JSON action object")
    try:
        transition = game.apply(action)
    except ValueError as exc:
        return dict(response, outcome="ERROR", retryable=True, errorType="ILLEGAL_ACTION",
                    errorMessage=str(exc)[:1000])
    return dict(response, action=action, **transition)
