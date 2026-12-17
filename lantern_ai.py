"""灯火のAI。自分の視界から作った局面だけを受け取る。"""

import json
import random
import time
from collections import Counter
from dataclasses import dataclass

from ai_settings import EngineError, PRESETS
from rules import BLACK, BOARD_SIZE, KING_NEIGHBORS, Move, Position, piece_kind, piece_side
from variant_ai import MATERIAL

KING_WIN = 30_000


@dataclass(frozen=True)
class LanternView:
    position: Position
    visible: frozenset[int]
    own_moves: tuple[str, ...]
    sightings: tuple[tuple[int, str], ...] = ()
    lost_square: int | None = None


def observe(game, side):
    position = game.position
    visible = frozenset(game.rules.visible_squares(position, side))
    board = tuple(symbol if square in visible else "" for square, symbol in enumerate(position.board))
    hands = tuple(hand if player == side else (0,) * len(hand) for player, hand in enumerate(position.hands))
    first = int(game.start.turn != side)
    # 自分の手番で見た升だけを記憶する。再開時は残った手順から作り直す。
    sightings = {}
    for ply in range(max(0, len(game.moves) - 16), len(game.moves)):
        past = game.past_positions[ply]
        if past.turn != side:
            continue
        for square in game.rules.visible_squares(past, side):
            symbol = past.board[square]
            sightings[square] = symbol if symbol and piece_side(symbol) != side else ""
        sightings[Move.from_usi(game.moves[ply]).target] = ""
    lost = None
    if game.past_positions and game.past_positions[-1].turn != side:
        # 取った相手の駒種は不明でも、自分のどの駒が消えたかは分かる。
        for square, symbol in enumerate(game.past_positions[-1].board):
            if symbol and piece_side(symbol) == side and board[square] != symbol:
                lost = square
                break
    return LanternView(
        Position(board, hands, side), visible, tuple(game.moves[first::2]), tuple(sightings.items()), lost,
    )


def _value(symbol):
    return MATERIAL.get(piece_kind(symbol), 315) if symbol else 0


class _TimeUp(Exception):
    pass


class LanternEngine:
    label = "灯火AI"
    available = True

    def __init__(self, rules, openings_path=None):
        self.rules = rules
        self.openings = json.loads(openings_path.read_text(encoding="utf-8")) if openings_path else []
        self.stock = Counter(self._base(symbol) for symbol in rules.start.board if symbol)

    def _base(self, symbol):
        kind = piece_kind(symbol)
        return self.rules.demote.get(kind, kind)

    def _estimate(self, view):
        """初期配置と過去の視界から、隠れた守り駒の候補を置く。着手生成には使わない。"""
        position = view.position
        side = position.turn
        board = list(position.board)
        remaining = self.stock.copy()
        remaining.subtract(self._base(symbol) for symbol in board if symbol)
        remaining.subtract(dict(zip(self.rules.hand_kinds, position.hands[side])))
        # 同じ駒を初期位置と目撃した升に二重に置かないよう、目撃情報を優先する。
        guesses = dict(view.sightings)
        visited = {Move.from_usi(usi).target for usi in view.own_moves}
        for square, symbol in enumerate(self.rules.start.board):
            if symbol and piece_side(symbol) != side and square not in visited:
                guesses.setdefault(square, symbol)
        for square, symbol in guesses.items():
            if square in view.visible or not symbol:
                continue
            kind = self._base(symbol)
            if remaining[kind] > 0:
                board[square] = symbol
                remaining[kind] -= 1
        return Position(tuple(board), position.hands, side)

    def _exposed(self, child, lost):
        """消えた自駒の升から、玉まで飛車・角・桂などの利きが通り得るか。"""
        king = self.rules.king_square(child, 1 - child.turn)
        for source, routes in self.rules.incoming[child.turn][king]:
            if source == lost:
                return any(
                    not any(child.board[square] for square in path)
                    for paths in routes.values() for path in paths
                )
        return False

    def _positional_bonus(self, view, move, child, estimate):
        side = view.position.turn
        enemy = 1 - side
        forecast = self.rules.after(estimate, move)
        target = move.target
        symbol = child.board[target]
        kind = piece_kind(symbol)
        advance = 8 - target // BOARD_SIZE if side == BLACK else target // BOARD_SIZE
        defended = self.rules.is_attacked(child, target, side)
        exposed = self.rules.is_attacked(forecast, target, enemy)
        vision = self.rules.visible_squares(forecast, side)
        bonus = 4 * (len(vision) - len(view.visible))
        # 見えている相手との交換は探索で読む。死角からの取り返しだけを別に見積もる。
        if exposed and not self.rules.is_attacked(child, target, enemy):
            cost = _value(symbol) + _value(self._base(symbol))
            bonus -= cost * (3 if defended else 6) // 10
        elif not defended and advance >= 5:
            bonus -= _value(symbol) // 5
        if defended and advance >= 4:
            bonus += 12 * (advance - 3)
        king = self.rules.king_square(child, side)
        bonus += 8 * sum(
            bool(child.board[square]) and piece_side(child.board[square]) == side
            for square in KING_NEIGHBORS[king]
        )
        enemy_king = self.rules.symbol(self.rules.royal, enemy)
        if enemy_king in forecast.board:
            aim = forecast.board.index(enemy_king)
            if aim in vision:
                bonus += 100 if exposed else 1100
            bonus += 14 * len(vision.intersection(KING_NEIGHBORS[aim]))
        if kind == self.rules.royal:
            # 相手の駒打ちは相手の利きがある升に限られる。玉で取るときは死角に注意する。
            blind = sum(square not in view.visible for square in KING_NEIGHBORS[target])
            bonus -= 120 * blind
            if blind and view.position.board[target]:
                bonus -= 1000
            if exposed:
                bonus -= 600
        if not view.position.board[target] and not move.promote:
            if move.usi() in view.own_moves[-6:]:
                bonus -= 150
            if view.own_moves and move.source is not None:
                last = Move.from_usi(view.own_moves[-1])
                if last.target == move.source and last.source == target:
                    bonus -= 100
        return bonus

    def _capture_value(self, position, move):
        symbol = position.board[move.target]
        return KING_WIN if symbol and piece_kind(symbol) == self.rules.royal else _value(symbol)

    def _evaluate(self, position):
        points = [0, 0]
        for square, symbol in enumerate(position.board):
            if not symbol:
                continue
            side = piece_side(symbol)
            row, column = divmod(square, BOARD_SIZE)
            advance = BOARD_SIZE - 1 - row if side == BLACK else row
            if piece_kind(symbol) == self.rules.royal:
                points[side] += 5 * abs(4 - column) - 15 * advance
            else:
                points[side] += _value(symbol) + 6 * advance + 2 * (4 - abs(4 - column))
        for side, hand in enumerate(position.hands):
            points[side] += sum(_value(kind) * count for kind, count in zip(self.rules.hand_kinds, hand))
        return points[position.turn] - points[1 - position.turn]

    def _score(self, position, depth, alpha, beta, deadline, stats, exchanges=2):
        stats["nodes"] += 1
        if time.monotonic() >= deadline:
            raise _TimeUp
        enemy_king = self.rules.symbol(self.rules.royal, 1 - position.turn)
        if enemy_king in position.board and self.rules.is_attacked(
            position, position.board.index(enemy_king), position.turn,
        ):
            return KING_WIN
        best = -KING_WIN - 1
        if depth == 0:
            # 読みの末端で駒を取った直後は、取り返しまで確かめる。
            best = self._evaluate(position)
            if best >= beta or exchanges == 0:
                return best
            alpha = max(alpha, best)
        moves = self.rules.candidates(position, include_drops=depth > 0)
        if depth == 0:
            moves = (move for move in moves if position.board[move.target])
        for move in sorted(moves, key=lambda move: self._capture_value(position, move), reverse=True):
            child = self.rules.after(position, move)
            score = -self._score(
                child, max(0, depth - 1), -beta, -alpha, deadline, stats, exchanges if depth else exchanges - 1,
            )
            best = max(best, score)
            alpha = max(alpha, best)
            if alpha >= beta:
                break
        return self._evaluate(position) if best < -KING_WIN else best

    def _book_moves(self, view, legal):
        side = "black" if view.position.turn == BLACK else "white"
        ply = len(view.own_moves)
        for opening in self.openings:
            plan = opening[side]
            if ply < len(plan) and tuple(plan[:ply]) == view.own_moves:
                move = Move.from_usi(plan[ply])
                if move in legal:
                    yield move

    def search(self, view, preset):
        start = time.monotonic()
        deadline = start + PRESETS[preset] / 1000
        position = view.position
        side = position.turn
        candidates = list(self.rules.legal_moves(position))
        if not candidates:
            raise EngineError("見えている局面から着手を選べませんでした。")
        stats = {"depth": 0, "nodes": 0}
        for move in candidates:
            if self._capture_value(position, move) == KING_WIN:
                return move.usi(), {"depth": 1, "nodes": 1}

        estimate = self._estimate(view)
        lost = view.lost_square if view.lost_square not in view.visible else None
        roots = []
        for move in candidates:
            child = self.rules.after(position, move)
            king = self.rules.king_square(child, side)
            if self.rules.is_attacked(child, king, child.turn):
                continue
            bonus = self._positional_bonus(view, move, child, estimate)
            if lost is not None and self._exposed(child, lost):
                bonus -= 4000
            roots.append((move, child, bonus))
        if not roots:
            return max(candidates, key=lambda move: self._capture_value(position, move)).usi(), stats
        values = {move: bonus - self._evaluate(child) for move, child, bonus in roots}
        capture_available = any(position.board[move.target] for move in candidates)
        if not capture_available and lost is None:
            options = list(self._book_moves(view, values))
            if options:
                book = random.choice(options)
                return book.usi(), {}

        best = max(values, key=values.get)
        if not capture_available:
            # 相手駒が一枚も見えない局面は、可視盤上に相手の応手が存在しない。
            return best.usi(), {"depth": 1, "nodes": len(roots)}
        for depth in range(1, 7):
            latest = {}
            best_score = -KING_WIN - 1
            try:
                for move, child, bonus in sorted(roots, key=lambda item: values[item[0]], reverse=True):
                    score = bonus - self._score(child, depth - 1, -KING_WIN - 1, bonus - best_score, deadline, stats)
                    latest[move] = score
                    best_score = max(best_score, score)
            except _TimeUp:
                break
            values = latest
            best = max(values, key=values.get)
            stats["depth"] = depth
            if abs(best_score) >= KING_WIN:
                break
        stats["time"] = round(1000 * (time.monotonic() - start))
        return best.usi(), stats
