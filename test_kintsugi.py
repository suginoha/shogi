import unittest

from app import BUILTIN_ENGINES, BUILTIN_MODES, update
from rules import BLACK, STANDARD, WHITE, Game, Move, square_index

KINTSUGI = BUILTIN_MODES["kintsugi"][1]
SILVER_ADVANCE = [
    "3g3f", "8c8d", "3i3h", "8d8e", "3h3g", "9c9d",
    "3g4f", "5c5d", "4f4e", "7c7d", "4e5d", "6c6d",
]


class KintsugiTest(unittest.TestCase):
    def test_only_kintsugi_silver_has_two_promotion_choices(self):
        sfen = "8k/9/9/4S4/9/9/9/9/4K4 b - 1"
        for rules, expected in (
            (STANDARD, {"5d5c", "5d5c+"}),
            (KINTSUGI, {"5d5c", "5d5c+", "5d5c+H"}),
        ):
            position = rules.from_sfen(sfen)
            moves = {move.usi() for move in rules.legal_moves(position) if move.target == square_index("5c")}
            self.assertEqual(expected, moves)
        self.assertEqual("5d5c+H", Move.from_usi("5d5c+H").usi())

    def test_horizontal_silver_goes_one_forward_and_stops_at_a_blocker(self):
        game = Game(KINTSUGI, KINTSUGI.from_sfen("8k/9/2P6/4S4/9/9/9/9/4K4 b - 1"))
        game.play("5d5c+H")
        game.play("1a1b")
        attacks = set(KINTSUGI.attacks_from(game.position, square_index("5c")))
        self.assertEqual({square_index(s) for s in ("5b", "6c", "7c", "4c", "3c", "2c", "1c")}, attacks)
        self.assertTrue(KINTSUGI.is_legal(game.position, Move.from_usi("5c1c")))
        self.assertFalse(KINTSUGI.is_legal(game.position, Move.from_usi("5c7c")))

    def test_horizontal_silver_returns_to_silver_when_captured(self):
        game = Game(KINTSUGI, KINTSUGI.from_sfen("4r3k/9/9/4S4/9/9/9/9/4K4 b - 1"))
        game.play("5d5c+H")
        game.play("5a5c")
        self.assertEqual(1, game.position.hands[WHITE][KINTSUGI.hand_index["S"]])
        self.assertNotIn("+H", KINTSUGI.hand_index)

    def test_replay_rebuilds_each_distinct_promotion_from_the_record(self):
        history = SILVER_ADVANCE + ["5d4c+H"]
        frame = update({"action": "replay", "history": history}, None, KINTSUGI)["frames"][-1]
        self.assertEqual("+H", frame["board"][square_index("4c")]["kind"])
        branch = update({"action": "move", "history": SILVER_ADVANCE, "move": "5d4c+"}, None, KINTSUGI)
        self.assertEqual("+S", branch["board"][square_index("4c")]["kind"])
        self.assertEqual("5d4c+", branch["record"][-1]["usi"])

    def test_ai_finds_a_mate_by_promoting_to_horizontal_silver(self):
        game = Game(KINTSUGI, KINTSUGI.from_sfen("9/7nl/8k/4S2nl/9/9/9/9/4K4 b - 1"))
        move, metrics = BUILTIN_ENGINES[KINTSUGI].search(game, "quick")
        self.assertTrue(move.endswith("+H"))
        self.assertGreater(metrics["nodes"], 0)
        game.play(move)
        self.assertEqual("mate", game.result.reason)
        self.assertEqual(BLACK, game.result.winner)

    def test_ai_uses_the_silver_opening_book(self):
        history = ["2g2f", "8c8d", "2f2e", "4a3b", "3i3h"]
        result = update({"action": "ai", "history": history, "preset": "quick"}, None, KINTSUGI)
        self.assertEqual("金継ぎAI", result["engineLabel"])
        self.assertEqual({"book": "二筋の棒銀"}, result["metrics"])
        self.assertEqual("8d8e", result["record"][-1]["usi"])


if __name__ == "__main__":
    unittest.main()
