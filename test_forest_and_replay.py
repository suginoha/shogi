import unittest

from app import BUILTIN_MODES, update
from rules import BLACK, STANDARD, WHITE, Game, Move, Rules, square_index

FOREST = BUILTIN_MODES["morinokyo"][1]
CENTER_LINE = ("5g5f", "5c5d", "2h5h", "5a4b", "5f5e", "5d5e", "5h5e", "4b3b")


class ForestTest(unittest.TestCase):
    def test_rook_can_capture_on_the_forest_and_leave_it_later(self):
        game = Game(FOREST, FOREST.from_sfen("8k/9/9/9/4p4/9/4R4/9/5K3 b - 1"))
        targets = set(FOREST.attacks_from(game.position, square_index("5g")))
        self.assertEqual({square_index(s) for s in ("3e", "5e", "7e")}, FOREST.forest)
        self.assertIn(square_index("5e"), targets)
        self.assertNotIn(square_index("5d"), targets)
        self.assertTrue(FOREST.is_legal(game.position, Move.from_usi("5g5e")))
        game.play("5g5e")
        game.play("1a1b")
        self.assertTrue(FOREST.is_legal(game.position, Move.from_usi("5e5b")))

    def test_forest_stops_check_and_diagonal_attacks_beyond_it(self):
        sfen = "8k/9/4r4/9/9/9/4K4/1B7/9 b - 1"
        position = FOREST.from_sfen(sfen)
        self.assertFalse(FOREST.in_check(position, BLACK))
        self.assertTrue(STANDARD.in_check(STANDARD.from_sfen(sfen), BLACK))
        targets = set(FOREST.attacks_from(position, square_index("8h")))
        self.assertIn(square_index("5e"), targets)
        self.assertNotIn(square_index("4d"), targets)

    def test_forest_ai_follows_book_and_searches_off_book(self):
        opening = update({"action": "ai", "history": list(CENTER_LINE[:6]), "preset": "quick"}, None, FOREST)
        self.assertEqual("森の境AI", opening["engineLabel"])
        self.assertEqual("中央の森へ", opening["metrics"]["book"])
        self.assertEqual("5h5e", opening["record"][-1]["usi"])
        self.assertEqual("R", opening["board"][square_index("5e")]["kind"])
        other = update({"action": "ai", "history": ["9g9f"], "preset": "quick"}, None, FOREST)
        self.assertGreater(other["metrics"]["nodes"], 0)
        self.assertEqual(BLACK, other["turn"])


class ReplayTest(unittest.TestCase):
    def test_replay_reconstructs_board_and_hands_and_allows_an_alternative_move(self):
        history = list(CENTER_LINE)
        original = update({"action": "resign", "history": history}, None, FOREST)
        self.assertEqual({"reason": "resign", "winner": WHITE}, original["result"])
        frames = update({"action": "replay", "history": history}, None, FOREST)["frames"]
        self.assertEqual(9, len(frames))
        self.assertIsNone(frames[0]["board"][square_index("5e")])
        self.assertEqual(WHITE, frames[6]["board"][square_index("5e")]["side"])
        self.assertEqual(0, frames[6]["hands"][BLACK]["P"])
        self.assertEqual(1, frames[7]["hands"][BLACK]["P"])
        self.assertEqual(original["board"], frames[-1]["board"])
        branch = update({"action": "move", "history": history[:6], "move": "7g7f"}, None, FOREST)
        self.assertIsNone(branch["result"])
        self.assertEqual(history[:6] + ["7g7f"], [entry["usi"] for entry in branch["record"]])
        self.assertEqual(WHITE, branch["board"][square_index("5e")]["side"])

    def test_terminal_mate_can_be_replayed_but_an_earlier_position_is_playable(self):
        rules = Rules(start_sfen="3lkl3/9/4G4/9/9/9/9/9/4K4 b R 1")
        final = update({"action": "move", "move": "R*5b"}, None, rules)
        self.assertEqual("mate", final["result"]["reason"])
        final_frame = update({"action": "replay", "history": ["R*5b"]}, None, rules)["frames"][-1]
        self.assertEqual(square_index("5a"), final_frame["check"])
        earlier = update({"action": "position"}, None, rules)
        self.assertIsNone(earlier["result"])
        self.assertTrue(earlier["moves"])


if __name__ == "__main__":
    unittest.main()
