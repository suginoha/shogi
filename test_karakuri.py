import unittest
from concurrent.futures import ThreadPoolExecutor

from app import BUILTIN_ENGINES, BUILTIN_MODES, update
from rules import BLACK, WHITE, Game, Move, square_index

GEARS = BUILTIN_MODES["karakuri"][1]
EXCHANGE = ["5g5f", "5c5d", "2h5h", "5a4b", "5f5e", "5d5e", "5h5e", "4b3b"]


class KarakuriTest(unittest.TestCase):
    def test_starting_directions_and_four_drop_choices(self):
        self.assertEqual("C@U", GEARS.start.board[square_index("5g")])
        self.assertEqual("c@d", GEARS.start.board[square_index("5c")])
        game = Game(GEARS, GEARS.from_sfen("8k/9/9/9/9/9/9/9/4K4 b C 1"))
        moves = {move.usi() for move in GEARS.legal_moves(game.position) if move.target == square_index("5e")}
        self.assertEqual({f"C*5e@{heading}" for heading in "URDL"}, moves)
        self.assertFalse(GEARS.is_legal(game.position, Move.from_usi("C*5e")))

    def test_a_gear_keeps_its_facing_when_it_moves_sideways(self):
        game = Game(GEARS, GEARS.from_sfen("8k/9/9/9/9/9/9/9/4K4 b C 1"))
        game.play("C*5e@R")
        game.play("1a1b")
        self.assertEqual({square_index(s) for s in ("4e", "5d", "5f")}, set(GEARS.attacks_from(game.position, square_index("5e"))))
        self.assertFalse(GEARS.is_legal(game.position, Move.from_usi("5e6e")))
        game.play("5e5d")
        self.assertEqual("C@R", game.position.board[square_index("5d")])

    def test_captured_gear_can_be_dropped_with_a_new_heading(self):
        game = Game(GEARS, GEARS.from_sfen("4r3k/9/9/9/4C@U4/9/9/9/5K3 w - 1"))
        game.play("5a5e")
        self.assertEqual(1, game.position.hands[WHITE][GEARS.hand_index["C"]])
        game.play("4i4h")
        game.play("C*4e@L")
        self.assertEqual("c@l", game.position.board[square_index("4e")])
        self.assertEqual({square_index(s) for s in ("5e", "4d", "4f")}, set(GEARS.attacks_from(game.position, square_index("4e"))))

    def test_ai_search_uses_the_mating_facing(self):
        position = GEARS.from_sfen("3lkl3/9/9/5N3/9/9/9/9/4K4 b C 1")
        game = Game(GEARS, position)
        move, info = BUILTIN_ENGINES[GEARS].search(game, "quick")
        self.assertEqual("C*5b@U", move)
        self.assertGreater(info["nodes"], 0)
        game.play(move)
        self.assertEqual("mate", game.result.reason)
        self.assertEqual(BLACK, game.result.winner)

    def test_book_and_replay_keep_the_chosen_facing(self):
        history = EXCHANGE + ["C*4e@L"]
        response = update({"action": "ai", "history": history, "preset": "quick"}, None, GEARS)
        self.assertEqual("からくりAI", response["engineLabel"])
        self.assertEqual({"book": "中央の歯車交換"}, response["metrics"])
        self.assertEqual("C*6d@R", response["record"][-1]["usi"])
        replay = update({"action": "replay", "history": history}, None, GEARS)["frames"]
        self.assertIsNone(replay[-2]["board"][square_index("4e")])
        self.assertEqual("L", replay[-1]["board"][square_index("4e")]["facing"])
        if_turned = update({"action": "move", "history": EXCHANGE, "move": "C*4e@D"}, None, GEARS)
        self.assertEqual("D", if_turned["board"][square_index("4e")]["facing"])
        self.assertNotEqual(replay[-1]["board"], if_turned["board"])

    def test_two_games_can_search_at_the_same_time(self):
        engine = BUILTIN_ENGINES[GEARS]
        games = [Game(GEARS) for _ in range(2)]
        for game, move in zip(games, ("9g9f", "1g1f")):
            game.play(move)
        with ThreadPoolExecutor(max_workers=2) as pool:
            searches = [pool.submit(engine.search, game, "quick") for game in games]
            for game, search in zip(games, searches):
                move, metrics = search.result()
                self.assertGreater(metrics["nodes"], 0)
                game.play(move)


if __name__ == "__main__":
    unittest.main()
