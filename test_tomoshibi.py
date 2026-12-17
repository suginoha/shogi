import unittest

from app import BUILTIN_ENGINES, BUILTIN_MODES, LanternMatches
from lantern_ai import observe
from rules import BLACK, WHITE, Game, Move, square_index

LANTERN = BUILTIN_MODES["tomoshibi"][1]
AI = BUILTIN_ENGINES[LANTERN]


class TomoshibiTest(unittest.TestCase):
    def play_at(self, sfen):
        return Game(LANTERN, LANTERN.from_sfen(sfen))

    def play_opening(self, moves):
        game = Game(LANTERN)
        for move in moves.split():
            game.play(move)
        return game

    def test_unseen_opening_replies_give_the_same_view(self):
        first = self.play_opening("7g7f 8c8d")
        second = self.play_opening("7g7f 5c5d")
        self.assertNotEqual(first.position, second.position)
        self.assertEqual(observe(first, BLACK), observe(second, BLACK))

    def test_ai_avoids_trading_a_bishop_for_a_guarded_pawn(self):
        game = self.play_opening("7g7f 8c8d")
        best, _ = AI.search(observe(game, BLACK), "quick")
        # ３三の歩を取ると、視界の外の桂か角に取り返される。
        self.assertNotIn(best, ("8h3c", "8h3c+"))

    def test_ai_guards_the_king_after_losing_its_last_moved_piece(self):
        game = self.play_opening("5g5f 5c5d 7g7f 3c3d 5f5e 8b5b 5e5d 5b5d")
        view = observe(game, BLACK)
        self.assertNotIn(square_index("5d"), view.visible)
        best, _ = AI.search(view, "quick")
        game.play(best)
        king = LANTERN.king_square(game.position, BLACK)
        self.assertFalse(any(move.target == king for move in LANTERN.legal_moves(game.position)))

    def test_ai_blocks_a_hidden_diagonal_after_its_knight_disappears(self):
        game = self.play_opening("5g5f 3c3d 7i6h 2b7g+ 8h7g 2a3c 7g3c+")
        view = observe(game, WHITE)
        self.assertEqual(square_index("3c"), view.lost_square)
        self.assertNotIn(view.lost_square, view.visible)
        game.play(AI.search(view, "quick")[0])
        self.assertFalse(LANTERN.is_legal(game.position, Move.from_usi("3c5a")))

    def test_king_avoids_taking_a_silver_with_a_blind_spot_behind_it(self):
        game = self.play_at("9/4k4/3pSp3/4G4/9/9/9/9/4K4 w - 1")
        view = observe(game, WHITE)
        self.assertNotIn(square_index("5d"), view.visible)
        game.play(AI.search(view, "quick")[0])
        king = LANTERN.king_square(game.position, WHITE)
        self.assertFalse(any(move.target == king for move in LANTERN.legal_moves(game.position)))

    def test_ai_input_excludes_unseen_pieces_and_the_enemy_hand(self):
        first = self.play_at("8k/9/8R/9/9/9/9/9/4K4 b r 1")
        second = self.play_at("r7k/9/8R/9/9/9/9/9/4K4 b 2b 1")
        view = observe(first, BLACK)
        self.assertEqual(view, observe(second, BLACK))
        self.assertNotIn(square_index("9a"), view.visible)
        self.assertIn(square_index("1a"), view.visible)
        self.assertEqual("k", view.position.board[square_index("1a")])
        self.assertFalse(any(view.position.hands[WHITE]))
        self.assertEqual(AI.search(view, "quick")[0], AI.search(observe(second, BLACK), "quick")[0])

    def test_king_capture_ends_the_game_without_adding_a_king_to_the_hand(self):
        game = self.play_at("8k/9/8R/9/9/9/9/9/4K4 b - 1")
        best, _ = AI.search(observe(game, BLACK), "quick")
        game.play(best)
        self.assertEqual("king_capture", game.result.reason)
        self.assertEqual(BLACK, game.result.winner)
        self.assertFalse(any(game.position.hands[BLACK]))

    def test_only_a_visible_empty_square_accepts_drops(self):
        game = self.play_at("r7k/9/9/9/9/9/4R4/9/4K4 b P 1")
        for move in ("P*9a", "P*8a"):
            self.assertFalse(LANTERN.is_legal(game.position, Move.from_usi(move)))
        self.assertTrue(LANTERN.is_legal(game.position, Move.from_usi("P*5f")))
        self.assertEqual(
            set(LANTERN.legal_moves(game.position)),
            set(LANTERN.legal_moves(observe(game, BLACK).position)),
        )

    def test_finished_replay_reveals_all_and_resuming_restores_the_players_view(self):
        matches = LanternMatches()
        initial = matches.update({"action": "new", "human": BLACK}, LANTERN, AI)
        session = initial["session"]

        def request(action, revision, **extra):
            return matches.update({"action": action, "session": session, "revision": revision, **extra}, LANTERN, AI)

        self.assertIsNone(initial["board"][square_index("8b")])
        self.assertIsNone(initial["hands"][WHITE])
        self.assertNotIn(square_index("8b"), initial["visible"])
        after_move = request("move", 0, move="7g7f")
        self.assertFalse(after_move["moves"])
        with self.assertRaises(ValueError):
            request("replay", 1)
        # A retried request for an old revision must not add a second move.
        self.assertEqual(after_move["record"], request("move", 0, move="2g2f")["record"])
        after_ai = request("ai", 1, preset="quick")
        self.assertEqual({"usi": None, "label": "非公開"}, after_ai["record"][-1])
        self.assertIsNone(after_ai["metrics"])
        finished = request("resign", 2)
        self.assertEqual("resign", finished["result"]["reason"])
        self.assertIsNone(finished["visible"])
        self.assertEqual("R", finished["board"][square_index("8b")]["kind"])
        self.assertIsNotNone(finished["hands"][WHITE])
        self.assertIsNotNone(finished["record"][-1]["usi"])
        self.assertFalse(finished["moves"])
        self.assertEqual(finished, request("position", 3))
        frames = request("replay", 3)["frames"]
        self.assertEqual(3, len(frames))
        self.assertEqual("R", frames[0]["board"][square_index("8b")]["kind"])
        self.assertIsNone(frames[0]["visible"])
        self.assertEqual(finished["board"], frames[-1]["board"])
        self.assertEqual(finished["hands"], frames[-1]["hands"])
        resumed = request("resume", 3, ply=1)
        self.assertIsNone(resumed["result"])
        self.assertEqual(WHITE, resumed["turn"])
        self.assertEqual(
            observe(self.play_opening("7g7f"), WHITE),
            observe(matches.matches[session].game, WHITE),
        )
        for key in ("board", "hands", "visible", "record", "moves"):
            self.assertEqual(after_move[key], resumed[key])
        with self.assertRaises(ValueError):
            request("replay", 3)
        resumed_ai = request("ai", 4, preset="quick")
        self.assertEqual({"usi": None, "label": "非公開"}, resumed_ai["record"][-1])

    def test_white_view_and_book_do_not_receive_an_exact_black_move(self):
        matches = LanternMatches()
        initial = matches.update({"action": "new", "human": WHITE}, LANTERN, AI)
        self.assertIsNone(initial["board"][square_index("2h")])
        self.assertFalse(initial["moves"])
        answer = matches.update({
            "action": "ai", "session": initial["session"], "revision": 0, "preset": "quick",
        }, LANTERN, AI)
        self.assertEqual(WHITE, answer["turn"])
        self.assertEqual([{"usi": None, "label": "非公開"}], answer["record"])
        self.assertTrue(answer["moves"])


if __name__ == "__main__":
    unittest.main()
