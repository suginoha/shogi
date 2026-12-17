import unittest

from app import BUILTIN_ENGINES, BUILTIN_MODES, update
from rules import BLACK, Game, Move

RULES = BUILTIN_MODES["hoshiwatari"][1]
AI = BUILTIN_ENGINES[RULES]


class HoshiwatariAITest(unittest.TestCase):
    def test_book_replies_and_develops_a_star(self):
        game = Game(RULES)
        game.play("2g2f")
        move, info = AI.search(game, "quick")
        self.assertEqual(("8c8d", {"book": "飛車越し"}), (move, info))
        game.play(move)
        game.play("2i2g")
        move, info = AI.search(game, "quick")
        self.assertEqual(("8a8c", {"book": "飛車越し"}), (move, info))
        self.assertTrue(RULES.is_legal(game.position, Move.from_usi(move)))

    def test_app_uses_search_when_the_player_deviates_from_the_book(self):
        history = ["9g9f"]
        response = update({"action": "ai", "history": history, "preset": "quick"}, None, RULES)
        self.assertTrue(response["engine"])
        self.assertEqual("星渡りAI", response["engineLabel"])
        self.assertGreater(response["metrics"]["nodes"], 0)
        self.assertEqual(BLACK, response["turn"])
        replay = Game(RULES)
        for entry in response["record"]:
            replay.play(entry["usi"])
        self.assertEqual(2, len(replay.moves))

    def test_search_takes_an_undefended_rook_by_jumping_a_pawn(self):
        game = Game(RULES, RULES.from_sfen("8k/9/9/9/2XPr4/9/9/9/5K3 b - 1"))
        move, _ = AI.search(game, "quick")
        self.assertEqual("7e5e", move)
        game.play(move)
        self.assertEqual(1, game.position.hands[BLACK][RULES.hand_index["R"]])

    def test_search_finds_a_mating_star_drop(self):
        game = Game(RULES, RULES.from_sfen("3lkl3/3pbp3/9/9/9/9/9/9/4K4 b X 1"))
        move, _ = AI.search(game, "quick")
        self.assertTrue(move.startswith("X*"))
        game.play(move)
        self.assertEqual("mate", game.result.reason)
        self.assertEqual(BLACK, game.result.winner)


if __name__ == "__main__":
    unittest.main()
