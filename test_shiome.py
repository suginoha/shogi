import unittest

from app import BUILTIN_ENGINES, BUILTIN_MODES, update
from rules import BLACK, WHITE, Game, Move, square_index

TIDE = BUILTIN_MODES["shiome"][1]


class ShiomeTest(unittest.TestCase):
    def test_boat_gains_horizontal_range_only_while_on_the_tide(self):
        game = Game(TIDE)
        self.assertEqual("F", game.position.board[square_index("5g")])
        self.assertEqual("f", game.position.board[square_index("5c")])
        for usi in ("5g5f", "8c8d"):
            game.play(usi)
        self.assertFalse(TIDE.is_legal(game.position, Move.from_usi("5f3f")))
        for usi in ("5f5e", "8d8e"):
            game.play(usi)
        self.assertTrue(TIDE.is_legal(game.position, Move.from_usi("5e3e")))
        self.assertFalse(TIDE.is_legal(game.position, Move.from_usi("5e5c")))
        game.play("5e3e")
        game.play("4a3b")
        game.play("3e3f")
        game.play("8e8f")
        self.assertFalse(TIDE.is_legal(game.position, Move.from_usi("3f5f")))

    def test_boat_captures_but_cannot_pass_a_blocker(self):
        game = Game(TIDE, TIDE.from_sfen("8k/9/9/9/2f1FPp2/9/9/9/4K4 b - 1"))
        attacks = set(TIDE.attacks_from(game.position, square_index("5e")))
        self.assertIn(square_index("4e"), attacks)
        self.assertNotIn(square_index("3e"), attacks)
        game.play("5e7e")
        self.assertEqual(1, game.position.hands[BLACK][TIDE.hand_index["F"]])
        game.play("1a1b")
        game.play("F*5e")
        self.assertEqual("F", game.position.board[square_index("5e")])
        self.assertIn(square_index("7e"), TIDE.attacks_from(game.position, square_index("5e")))
        self.assertNotIn(square_index("3e"), TIDE.attacks_from(game.position, square_index("5e")))

    def test_two_square_attack_gives_check_for_either_side(self):
        white_attack = TIDE.from_sfen("8k/9/9/9/4f1K2/9/9/9/9 b - 1")
        blocked = TIDE.from_sfen("8k/9/9/9/4fPK2/9/9/9/9 b - 1")
        black_attack = TIDE.from_sfen("9/9/9/9/2k1F4/9/9/9/4K4 w - 1")
        self.assertTrue(TIDE.in_check(white_attack, BLACK))
        self.assertFalse(TIDE.in_check(blocked, BLACK))
        self.assertTrue(TIDE.in_check(black_attack, WHITE))

    def test_book_has_a_two_square_boat_move_for_the_ai(self):
        history = ["2g2f", "5c5d", "2f2e", "5d5e", "4i3h"]
        response = update({"action": "ai", "history": history, "preset": "quick"}, None, TIDE)
        self.assertEqual("潮目AI", response["engineLabel"])
        self.assertEqual({"book": "後手の渡し"}, response["metrics"])
        self.assertEqual("5e7e", response["record"][-1]["usi"])
        self.assertEqual([5], response["boostedRanks"])

    def test_search_can_capture_using_the_current(self):
        game = Game(TIDE, TIDE.from_sfen("8k/9/9/9/4F1r2/9/9/9/4K4 b - 1"))
        move, metrics = BUILTIN_ENGINES[TIDE].search(game, "quick")
        self.assertEqual("5e3e", move)
        self.assertGreater(metrics["nodes"], 0)


if __name__ == "__main__":
    unittest.main()
