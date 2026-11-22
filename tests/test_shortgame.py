import json
import unittest

from eval_worker.shortgame import ShortGame
from practice.offline_table.game_engine import GameError, SEATS


def observation(game):
    return json.loads(game.prompt().split("\n", 1)[1])


class ShortGameTest(unittest.TestCase):
    def test_paired_strategies_only_change_available_history(self):
        a = ShortGame(4, "P3", "state", 4)
        b = ShortGame(4, "P3", "history", 4)
        while not a.reason:
            visible = observation(b)
            self.assertTrue(visible.pop("public_history"))
            self.assertEqual(observation(a), visible)
            action = a.mock_action()
            self.assertEqual(action, b.mock_action())
            self.assertEqual(a.apply(action), b.apply(action))

    def test_opponent_unrevealed_cards_and_hidden_state_are_never_in_the_prompt(self):
        for strategy in ("state", "history"):
            game = ShortGame(42, "P2", strategy, 8)
            view = observation(game)
            self.assertEqual(view["phase"], "challenge")
            self.assertEqual(set(view["last_play"]), {"player", "count"})
            for seat in view["seats"]:
                self.assertEqual(set(seat), {"id", "alive", "card_count"})
            # Deliberately replace hidden values; even a future serializer regression will be visible.
            game._engine.players[0].hand[:] = ["private_card"] * len(game._engine.players[0].hand)
            game._engine.last_play["cards"] = ["private_play"]
            game._engine.players[0].bullet_position = "private_chamber"
            self.assertNotIn("private_", game.prompt())
            for entry in view.get("public_history", []):
                if entry["type"] == "play":
                    self.assertEqual(set(entry), {"type", "seat", "count"})

    def test_invalid_action_is_atomic_and_does_not_count_as_a_step(self):
        game = ShortGame(3, "P1", "state", 2)
        before = game._state_hash()
        for action in (None, [], {"play": []}, {"play": ["X"]}, {"play": "Q"},
                       {"challenge": True}, {"play": ["A"], "challenge": False}):
            with self.subTest(action=action), self.assertRaises(GameError):
                game.apply(action)
            self.assertEqual(game.step, 0)
            self.assertEqual(game._state_hash(), before)
        game.apply(game.mock_action())
        self.assertEqual(game.step, 1)

    def test_forced_challenge_rejects_passing_without_consuming_budgeted_step(self):
        game = ShortGame(0, "P4", "history", 32)
        while not game.reason and not observation(game)["forced_challenge"]:
            game.apply(game.mock_action())
        self.assertIsNone(game.reason)
        before = game._state_hash()
        with self.assertRaises(GameError):
            game.apply({"challenge": False})
        self.assertEqual(game._state_hash(), before)
        self.assertIsInstance(game.apply({"challenge": True})["events"], list)

    def test_replay_state_and_future_observations_across_seats(self):
        reasons = set()
        for seed in range(8):
            for seat in SEATS:
                limit = 1 if seed == 0 else 32
                game = ShortGame(seed, seat, "history", limit)
                trace = []
                while not game.reason:
                    action = game.mock_action()
                    trace.append((game.prompt(), action, game.apply(action)))
                self.assertTrue(trace)
                self.assertLessEqual(len(trace), limit)
                reasons.add(game.reason)
                self.assertTrue(trace[-1][2]["terminal"])
                recovered = ShortGame(seed, seat, "history", limit)
                for prompt, action, transition in trace:
                    self.assertEqual(recovered.prompt(), prompt)
                    self.assertEqual(recovered.apply(action), transition)
                with self.assertRaises(GameError):
                    recovered.apply(trace[-1][1])
        self.assertEqual(reasons, {"step_limit", "eliminated", "winner"})

    def test_digest_covers_hidden_state_and_future_rng(self):
        game = ShortGame(42, "P1", "state", 1)
        before = game._state_hash()
        game._engine.rng.random()
        after_rng = game._state_hash()
        self.assertNotEqual(before, after_rng)
        game._engine.players[1].bullet_position ^= 1
        self.assertNotEqual(after_rng, game._state_hash())
