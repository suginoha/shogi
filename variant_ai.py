"""拡張ルールの着手選択。局面の生成と終局規則は対局側と共用する。"""

import json
import random
import time
from collections import defaultdict

from ai_settings import EngineError, PRESETS
from rules import (
    BLACK, BOARD_SIZE, SIDE_FORWARD, SQUARES, WHITE, Game, Move,
    piece_kind, piece_orientation, piece_side, repetition_result,
)

MATERIAL = {
    "K": 0, "R": 900, "B": 760, "G": 520, "S": 450, "X": 365,
    "N": 315, "L": 285, "P": 100, "F": 280, "D": 455, "C": 265, "+R": 1120, "+B": 1000,
    "+S": 520, "+N": 500, "+L": 500, "+P": 525, "+H": 575,
}
MATE = 30_000
INFINITY = MATE + 1


def _piece_bonus(kind, square, side):
    row, column = divmod(square, BOARD_SIZE)
    advance = 8 - row if side == BLACK else row
    center = 4 - abs(4 - column)
    if kind == "K":
        return 7 * (4 - center) - 9 * advance
    if kind == "X":
        return 8 * center + 6 * (4 - abs(4 - row)) + 4 * advance
    if kind in ("G", "S"):
        return 3 * center + 3 * advance
    return 3 * center + 5 * advance


class _TimeUp(Exception):
    pass


class _Search:
    def __init__(self, game, piece_scores, hand_scores, deadline):
        self.rules = game.rules
        self.root = game.position
        self.occurrences = {position: list(indices) for position, indices in game.occurrences.items()}
        self.checks = list(game.checks)
        self.piece_scores = piece_scores
        self.hand_scores = hand_scores
        self.deadline = deadline
        self.preferred = {}
        self.nodes = 0

    def evaluate(self, position):
        board = sum(self.piece_scores[symbol][square] for square, symbol in enumerate(position.board) if symbol)
        hands = sum(value * (black - white) for value, black, white in zip(self.hand_scores, *position.hands))
        total = board + hands
        if self.rules.king_steps:
            black = sum(len(steps) for _, steps in self.rules.king_supporters(position, BLACK))
            white = sum(len(steps) for _, steps in self.rules.king_supporters(position, WHITE))
            total += 24 * (black - white)
        return total if position.turn == BLACK else -total

    def ordered(self, position, moves):
        preferred = self.preferred.get(position)
        side = position.turn
        king = self.rules.king_square(position, 1 - side)

        def priority(move):
            if move == preferred:
                return 50_000
            board = position.board
            symbol = self.rules.symbol(move.drop, side, move.orientation) if move.drop else board[move.source]
            kind = piece_kind(symbol)
            taken = piece_kind(board[move.target])
            score = 1000 + 8 * MATERIAL[taken] - MATERIAL[kind] if taken else 0
            if move.promote:
                promoted = move.promotion_kind(self.rules.pieces[kind])
                score += 200 + MATERIAL[promoted] - MATERIAL[kind]
            placement = _piece_bonus(kind, move.target, side)
            if move.drop:
                rays = self.rules.geometry[symbol][move.target]
                gives_check = any(king in ray for ray in rays) or king in self.rules.extra_king_steps(
                    position, move.target, symbol,
                )
                return score + placement + (220 if gives_check else -20)
            return score + placement - _piece_bonus(kind, move.source, side)

        return sorted(moves, key=priority, reverse=True)

    def visit(self, position, depth, alpha, beta, ply, tactical_depth):
        self.nodes += 1
        if time.monotonic() >= self.deadline:
            raise _TimeUp
        checked = self.rules.in_check(position, position.turn)
        occurrences = self.occurrences.setdefault(position, [])
        occurrences.append(len(self.checks) + 1)
        self.checks.append((1 - position.turn, checked))
        try:
            return self.score(position, depth, alpha, beta, ply, tactical_depth, checked, occurrences)
        finally:
            self.checks.pop()
            occurrences.pop()
            if not occurrences:
                del self.occurrences[position]

    def score(self, position, depth, alpha, beta, ply, tactical_depth, checked, occurrences):
        repeated = len(occurrences) == 4
        move_limit = len(self.checks) >= 500
        if repeated or (move_limit and not checked):
            if next(self.rules.legal_moves(position), None) is None:
                return -MATE + ply
            winner = repetition_result(self.checks, occurrences[0]).winner if repeated else None
            if winner is None:
                return 0
            return MATE - ply if winner == position.turn else -MATE + ply

        declaration = self.rules.declaration(position) if not (checked or move_limit) else None
        if declaration and declaration.winner is not None:
            return MATE - ply
        best = 0 if declaration else -INFINITY

        if depth == 0:
            if not checked or tactical_depth == 0:
                if next(self.rules.legal_moves(position), None) is None:
                    return -MATE + ply
                best = max(best, self.evaluate(position))
                if tactical_depth == 0:
                    return best
            alpha = max(alpha, best)
            if alpha >= beta:
                return best

        tactical_only = depth == 0 and not checked
        candidates = self.rules.candidates(position, include_drops=not tactical_only)
        if tactical_only:
            candidates = (move for move in candidates if position.board[move.target] or move.promote)
        for move in self.ordered(position, candidates):
            child = self.rules.legal_child(position, move)
            if child is None:
                continue
            next_depth = max(0, depth - 1)
            next_tactical = tactical_depth if depth else tactical_depth - 1
            score = -self.visit(child, next_depth, -beta, -alpha, ply + 1, next_tactical)
            if score > best:
                best = score
                if depth:
                    self.preferred[position] = move
            alpha = max(alpha, best)
            if alpha >= beta:
                break
        return -MATE + ply if best == -INFINITY else best

    def best_move(self, declaration):
        root_moves = {}
        for move in self.rules.candidates(self.root):
            child = self.rules.legal_child(self.root, move)
            if child is not None:
                root_moves[move] = child
        if not root_moves:
            return "win" if declaration else "resign", 0
        best = self.ordered(self.root, root_moves)[0]
        best_score = -INFINITY
        completed = 0
        for depth in range(1, 13):
            self.preferred[self.root] = best
            iteration_score = -INFINITY
            try:
                for move in self.ordered(self.root, root_moves):
                    score = -self.visit(root_moves[move], depth - 1, -INFINITY, -iteration_score, 1, 3)
                    if score > iteration_score:
                        candidate, iteration_score = move, score
            except _TimeUp:
                break
            best, best_score = candidate, iteration_score
            completed = depth
            if best_score >= MATE - depth:
                break
        if declaration and (completed > 0 and best_score < 0):
            return "win", completed
        return best.usi(), completed


class VariantEngine:
    available = True

    def __init__(self, rules, label, openings_path):
        self.rules = rules
        self.label = label
        self.book = defaultdict(list)
        for line in json.loads(openings_path.read_text(encoding="utf-8")):
            game = Game(rules)
            for move in line["moves"]:
                prefix = tuple(game.moves)
                game.play(move)
                self.book[prefix].append((move, line["name"]))
        self.piece_scores = {
            symbol: self.scores_for(symbol) for symbol in rules.geometry
        }
        self.hand_scores = tuple(MATERIAL[kind] * 11 // 10 for kind in rules.hand_kinds)

    def scores_for(self, symbol):
        kind, side = piece_kind(symbol), piece_side(symbol)
        sign = 1 if side == BLACK else -1
        return tuple(
            sign * (MATERIAL[kind] + self.placement(symbol, kind, side, square))
            for square in range(SQUARES)
        )

    def placement(self, symbol, kind, side, square):
        bonus = _piece_bonus(kind, square, side)
        piece = self.rules.pieces[kind]
        if piece.rank_slides:
            bonus += 8 * sum(map(len, self.rules.geometry[symbol][square]))
        elif self.rules.forest and piece.slides:
            bonus += 3 * sum(map(len, self.rules.geometry[symbol][square]))
        if piece.oriented_on_drop:
            bonus += 6 * len(self.rules.geometry[symbol][square])
            if piece_orientation(symbol) == SIDE_FORWARD[side]:
                bonus += 4
        return bonus

    def search(self, game, preset):
        if game.rules is not self.rules or game.result:
            raise EngineError(f"この局面では{self.label}を使用できません。")
        start = time.monotonic()
        declaration = game.declaration()
        if declaration and declaration.winner is not None:
            return "win", {}
        if game.start == self.rules.start:
            options = self.book.get(tuple(game.moves), ())
            if options:
                move, name = random.choice(options)
                if self.rules.is_legal(game.position, Move.from_usi(move)):
                    return move, {"book": name}
        deadline = start + PRESETS[preset] / 1000
        search = _Search(game, self.piece_scores, self.hand_scores, deadline)
        move, depth = search.best_move(declaration)
        return move, {"depth": depth, "nodes": search.nodes, "time": round(1000 * (time.monotonic() - start))}
