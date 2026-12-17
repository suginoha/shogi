import unittest

from app import BUILTIN_ENGINES, BUILTIN_MODES, update
from rules import BLACK, WHITE, Game, Move, square_index

CASTLE = BUILTIN_MODES["shirasagijo"][1]


class ShirasagijoTest(unittest.TestCase):
    def test_shields_lose_and_regain_diagonals_as_the_kings_move(self):
        game = Game(CASTLE)
        self.assertEqual("D", game.position.board[square_index("6i")])
        self.assertEqual("d", game.position.board[square_index("4a")])
        for move in ("7g7f", "3c3d", "6i7h", "4a3b"):
            game.play(move)
        self.assertNotIn(square_index("6g"), CASTLE.attacks_from(game.position, square_index("7h")))
        self.assertNotIn(square_index("4c"), CASTLE.attacks_from(game.position, square_index("3b")))
        for move in ("5i6i", "5a4a"):
            game.play(move)
        self.assertIn(square_index("6g"), CASTLE.attacks_from(game.position, square_index("7h")))
        self.assertIn(square_index("4c"), CASTLE.attacks_from(game.position, square_index("3b")))

    def test_moving_the_king_next_to_a_shield_can_discover_check(self):
        game = Game(CASTLE, CASTLE.from_sfen("9/9/9/5k3/4D4/2K6/9/9/9 b - 1"))
        self.assertFalse(CASTLE.in_check(game.position, WHITE))
        game.play("7f6f")
        self.assertTrue(CASTLE.in_check(game.position, WHITE))
        game.play("4d4c")
        game.play("6f6g")
        game.play("4c4d")
        covered = CASTLE.from_sfen("9/9/5k3/9/4D4/3K5/9/9/9 w - 1")
        self.assertFalse(CASTLE.is_legal(covered, Move.from_usi("4c4d")))

    def test_shield_drop_next_to_king_activates_the_diagonal(self):
        game = Game(CASTLE, CASTLE.from_sfen("8k/9/9/9/9/3K5/9/9/9 b D 1"))
        game.play("D*5e")
        game.play("1a1b")
        self.assertTrue(CASTLE.is_legal(game.position, Move.from_usi("5e4d")))
        self.assertFalse(CASTLE.is_legal(game.position, Move.from_usi("5e4f")))
        self.assertEqual(0, game.position.hands[BLACK][CASTLE.hand_index["D"]])

    def test_ai_book_uses_a_shield_and_replay_shows_its_state(self):
        history = ["7g7f", "3c3d", "6i7h"]
        response = update({"action": "ai", "history": history, "preset": "quick"}, None, CASTLE)
        self.assertEqual("白鷺城AI", response["engineLabel"])
        self.assertEqual({"book": "角側に盾を寄せる"}, response["metrics"])
        self.assertEqual("4a3b", response["record"][-1]["usi"])
        replay = update({"action": "replay", "history": history + ["4a3b", "5i6i"]}, None, CASTLE)["frames"]
        self.assertEqual({square_index("6i"), square_index("4a")}, set(replay[0]["guarding"]))
        self.assertEqual([], replay[4]["guarding"])
        self.assertEqual([square_index("7h")], replay[5]["guarding"])

    def test_search_captures_a_rook_on_the_added_diagonal(self):
        game = Game(CASTLE, CASTLE.from_sfen("8k/9/9/5r3/4D4/3K5/9/9/9 b - 1"))
        move, metrics = BUILTIN_ENGINES[CASTLE].search(game, "quick")
        self.assertEqual("5e4d", move)
        self.assertGreater(metrics["nodes"], 0)


if __name__ == "__main__":
    unittest.main()
