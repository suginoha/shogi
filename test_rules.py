import json
import tempfile
import unittest
from pathlib import Path

from app import BUILTIN_MODES
from rules import BLACK, WHITE, Game, STANDARD, load_rules, square_index


def game_at(sfen):
    return Game(position=STANDARD.from_sfen(sfen))


def legal(game):
    return {move.usi() for move in game.rules.legal_moves(game.position)}


class RulesTest(unittest.TestCase):
    def test_opening_and_capture(self):
        game = Game()
        self.assertEqual(30, len(legal(game)))
        for move in ("7g7f", "3c3d", "8h2b+"):
            game.play(move)
        self.assertEqual("+B", game.position.board[square_index("2b")])
        self.assertEqual(1, game.position.hands[BLACK][STANDARD.hand_index["B"]])

    def test_mandatory_promotion_and_double_pawn(self):
        game = game_at("8k/4P4/9/9/9/9/9/9/4K4 b PNL 1")
        moves = legal(game)
        self.assertIn("5b5a+", moves)
        self.assertNotIn("5b5a", moves)
        self.assertNotIn("P*5d", moves)
        self.assertNotIn("N*4b", moves)
        self.assertNotIn("L*4a", moves)
        self.assertIn("N*4c", moves)
        self.assertIn("P*4d", moves)

    def test_pawn_drop_mate_versus_ordinary_check(self):
        mating = game_at("3lkl3/9/4G4/9/9/9/9/9/4K4 b P 1")
        escaping = game_at("3lk4/9/4G4/9/9/9/9/9/4K4 b P 1")
        self.assertNotIn("P*5b", legal(mating))
        self.assertIn("P*5b", legal(escaping))

    def test_fourfold_repetition(self):
        game = game_at("4k4/9/9/9/9/9/9/9/4K4 b - 1")
        for move in ("5i5h", "5a5b", "5h5i", "5b5a") * 3:
            game.play(move)
        self.assertEqual("repetition", game.result.reason)
        self.assertIsNone(game.result.winner)

    def test_perpetual_check_is_a_loss_for_checker(self):
        game = game_at("5k3/9/4R4/9/9/9/9/9/4K4 b - 1")
        for move in ("5c4c", "4a5a", "4c5c", "5a4a") * 3:
            game.play(move)
        self.assertEqual("perpetual_check", game.result.reason)
        self.assertEqual(WHITE, game.result.winner)

    def test_entering_king_declaration(self):
        board = "KRRBBGGGG/SS7/9/9/9/9/9/9/4k4"
        winning = game_at(board + " b 5P 1")
        drawing = game_at(board + " b - 1")
        self.assertEqual(BLACK, winning.declaration().winner)
        self.assertIsNone(drawing.declaration().winner)

    def test_extension_shares_attacks_and_legal_moves(self):
        config = {
            "pieces": {"X": {"name": "跳", "steps": [[0, -2]], "slides": [[1, 0]]}},
            "start_sfen": "8k/9/9/9/4XP3/4P4/9/9/4K4 b - 1",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            rules = load_rules(path)
        game = Game(rules)
        attacks = set(rules.attacks_from(game.position, square_index("5e")))
        self.assertEqual({square_index("5c"), square_index("4e")}, attacks)
        self.assertIn("5e5c", legal(game))
        self.assertNotIn("5e4e", legal(game))
        self.assertNotIn("5e3e", legal(game))
        game.play("5e5c")
        self.assertEqual("X", game.position.board[square_index("5c")])

    def test_hoshiwatari_stars_jump_over_opening_pieces_on_both_sides(self):
        rules = BUILTIN_MODES["hoshiwatari"][1]
        game = Game(rules)
        self.assertEqual(2, game.position.board.count("X"))
        self.assertEqual(2, game.position.board.count("x"))
        self.assertEqual("N", STANDARD.start.board[square_index("8i")])
        for move in ("8g8f", "8c8d", "8i8g", "8a8c"):
            game.play(move)
        self.assertEqual("B", game.position.board[square_index("8h")])
        self.assertEqual("r", game.position.board[square_index("8b")])
        self.assertEqual("X", game.position.board[square_index("8g")])
        self.assertEqual("x", game.position.board[square_index("8c")])

    def test_hoshiwatari_star_moves_capture_and_drop(self):
        rules = BUILTIN_MODES["hoshiwatari"][1]
        game = Game(rules, rules.from_sfen("8k/9/9/9/2Xpxp3/9/9/9/4K4 b - 1"))
        self.assertEqual({"7e7c", "7e7g", "7e5e", "7e9e"}, {move for move in legal(game) if move.startswith("7e")})
        game.play("7e5e")
        self.assertEqual(1, game.position.hands[BLACK][rules.hand_index["X"]])
        game.play("1a1b")
        game.play("X*3c")
        self.assertEqual("X", game.position.board[square_index("3c")])
        self.assertEqual(0, game.position.hands[BLACK][rules.hand_index["X"]])

    def test_hoshiwatari_king_cannot_enter_a_star_attack_through_a_pawn(self):
        rules = BUILTIN_MODES["hoshiwatari"][1]
        game = Game(rules, rules.from_sfen("8k/9/9/4x4/4P4/9/4K4/9/9 b - 1"))
        self.assertNotIn("5g5f", legal(game))
        self.assertIn("5g4f", legal(game))


if __name__ == "__main__":
    unittest.main()
