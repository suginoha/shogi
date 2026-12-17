"""本将棋の局面、合法手と終局判定。エンジンと画面に依存しない。"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from types import MappingProxyType

from pieces import DIAGONAL, ORTHOGONAL, Piece, STANDARD_PIECES

BLACK, WHITE = 0, 1
BOARD_SIZE = 9
SQUARES = 81
START_SFEN = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
MOVE_FORMAT = re.compile(r"(?:[1-9][a-i][1-9][a-i](?:\+[A-Z]?)?|[A-Z]\*[1-9][a-i](?:@[URDL])?)")
SFEN_SQUARE = r"(?:\+?[A-Z](?:@[URDL])?|\+?[a-z](?:@[urdl])?|[1-9])"
ROTATIONS = {"U": (1, 0), "R": (0, 1), "D": (-1, 0), "L": (0, -1)}
FACING_ARROWS = dict(zip(ROTATIONS, "↑→↓←"))
SIDE_FORWARD = ("U", "D")


def _neighbors(square):
    row, column = divmod(square, BOARD_SIZE)
    return tuple(
        (row + dy) * BOARD_SIZE + column + dx
        for dx, dy in ORTHOGONAL + DIAGONAL
        if 0 <= row + dy < BOARD_SIZE and 0 <= column + dx < BOARD_SIZE
    )


KING_NEIGHBORS = tuple(_neighbors(square) for square in range(SQUARES))


def square_name(square):
    row, column = divmod(square, BOARD_SIZE)
    return f"{9 - column}{chr(97 + row)}"


def square_index(name):
    return (ord(name[1]) - 97) * BOARD_SIZE + 9 - int(name[0])


@dataclass(frozen=True)
class Move:
    target: int
    source: int | None = None
    drop: str | None = None
    # True は通常の成り。"+H" のような記号は別の成り先を表す。
    promote: bool | str = False
    orientation: str | None = None

    @classmethod
    def from_usi(cls, value):
        if not isinstance(value, str) or not MOVE_FORMAT.fullmatch(value):
            raise ValueError("指し手の書式が正しくありません。")
        target = square_index(value[2:4])
        if value[1] == "*":
            return cls(target, drop=value[0], orientation=value[5:] or None)
        suffix = value[4:]
        return cls(target, source=square_index(value[:2]), promote=suffix if len(suffix) == 2 else suffix == "+")

    def usi(self):
        if self.drop:
            orientation = f"@{self.orientation}" if self.orientation else ""
            return f"{self.drop}*{square_name(self.target)}{orientation}"
        suffix = self.promote if isinstance(self.promote, str) else ("+" if self.promote else "")
        return square_name(self.source) + square_name(self.target) + suffix

    def promotion_kind(self, piece):
        return piece.promotes_to if self.promote is True else self.promote


@dataclass(frozen=True)
class Position:
    board: tuple[str, ...]
    hands: tuple[tuple[int, ...], tuple[int, ...]]
    turn: int


def piece_side(symbol):
    return BLACK if symbol.isupper() else WHITE


def piece_kind(symbol):
    return symbol.split("@", 1)[0].upper()


def piece_orientation(symbol):
    return symbol.partition("@")[2].upper() or None


def owned(kind, side):
    return kind if side == BLACK else kind.lower()


class Rules:
    def __init__(self, pieces=STANDARD_PIECES, start_sfen=START_SFEN, zone_depth=3, forest=(), fog=False):
        self.pieces = MappingProxyType(dict(pieces))
        self.zone_depth = zone_depth
        self.fog = fog
        self.forest = frozenset(forest)
        self.boosted_ranks = frozenset(rank for piece in pieces.values() for rank, _, _ in piece.rank_slides)
        self.demote = {target: kind for kind, piece in pieces.items() for target in piece.promotion_targets}
        self.hand_kinds = tuple(kind for kind, piece in pieces.items() if kind not in self.demote and not piece.royal)
        self.hand_index = {kind: index for index, kind in enumerate(self.hand_kinds)}
        royals = [kind for kind, piece in pieces.items() if piece.royal]
        if len(royals) != 1:
            raise ValueError("玉に相当する駒は1種類にしてください。")
        self.royal = royals[0]
        if pieces[self.royal].oriented_on_drop:
            raise ValueError("玉に持ち駒から打つときの向きは設定できません。")
        self.geometry = {}
        self.king_steps = {}
        for kind, piece in pieces.items():
            extra = Piece(piece.name, steps=piece.king_adjacent_steps)
            for side in (BLACK, WHITE):
                for heading in ROTATIONS if piece.oriented_on_drop else (None,):
                    symbol = self.symbol(kind, side, heading)
                    facing = heading or SIDE_FORWARD[side]
                    self.geometry[symbol] = tuple(self._rays(piece, facing, square) for square in range(SQUARES))
                    if extra.steps:
                        self.king_steps[symbol] = tuple(
                            tuple(ray[0] for ray in self._rays(extra, facing, square))
                            for square in range(SQUARES)
                        )
        self.incoming = self._incoming_attacks()
        self.start = self.from_sfen(start_sfen)

    def symbol(self, kind, side, orientation=None):
        if self.pieces[kind].oriented_on_drop:
            kind = f"{kind}@{orientation or SIDE_FORWARD[side]}"
        return owned(kind, side)

    def _incoming_attacks(self):
        """逆向きにたどれるように、利きの起点と途中の升を整理する。"""
        incoming = [[defaultdict(lambda: defaultdict(list)) for _ in range(SQUARES)] for _ in range(2)]
        for symbol, origins in self.geometry.items():
            side = piece_side(symbol)
            for source, rays in enumerate(origins):
                for ray in rays:
                    for distance, target in enumerate(ray):
                        incoming[side][target][source][symbol].append(ray[:distance])
        return tuple(tuple(tuple(origins.items()) for origins in side) for side in incoming)

    def _rays(self, piece, facing, square):
        row, column = divmod(square, BOARD_SIZE)
        cos, sin = ROTATIONS[facing]
        directions = dict.fromkeys(piece.steps, 1)
        directions.update(dict.fromkeys(piece.slides, BOARD_SIZE - 1))
        for rank, direction, limit in piece.rank_slides:
            if rank == row + 1:
                directions[direction] = max(directions.get(direction, 0), limit)
        rays = []
        for (dx, dy), distance in directions.items():
            if (dx, dy) == (0, 0):
                raise ValueError("移動方向に (0, 0) は使えません。")
            step_x, step_y = dx * cos - dy * sin, dx * sin + dy * cos
            ray = []
            for length in range(1, distance + 1):
                x, y = column + step_x * length, row + step_y * length
                if not (0 <= x < BOARD_SIZE and 0 <= y < BOARD_SIZE):
                    break
                target = y * BOARD_SIZE + x
                ray.append(target)
                if target in self.forest:
                    break
            if ray:
                rays.append(tuple(ray))
        return tuple(rays)

    def from_sfen(self, sfen):
        layout, turn, hands, _ = sfen.split()
        board = []
        rows = layout.split("/")
        if len(rows) != BOARD_SIZE or turn not in ("b", "w"):
            raise ValueError("SFENの盤面または手番が正しくありません。")
        for row in rows:
            squares = []
            for symbol in re.findall(SFEN_SQUARE, row):
                if symbol.isdigit():
                    squares.extend([""] * int(symbol))
                elif symbol in self.geometry:
                    squares.append(symbol)
                else:
                    raise ValueError(f"未定義の駒 {symbol}")
            if len(squares) != BOARD_SIZE or not re.fullmatch(SFEN_SQUARE + "+", row):
                raise ValueError("SFENの段が正しくありません。")
            board.extend(squares)
        counts = [[0] * len(self.hand_kinds) for _ in range(2)]
        if hands != "-":
            if not re.fullmatch(r"(?:[1-9][0-9]*[A-Za-z]|[A-Za-z])+", hands):
                raise ValueError("SFENの持ち駒が正しくありません。")
            for count, symbol in re.findall(r"(\d*)([A-Za-z])", hands):
                if symbol.upper() not in self.hand_index:
                    raise ValueError(f"持ち駒にできない駒 {symbol}")
                counts[piece_side(symbol)][self.hand_index[symbol.upper()]] += int(count or "1")
        if any(board.count(owned(self.royal, side)) != 1 for side in (BLACK, WHITE)):
            raise ValueError("双方の玉を1枚ずつ配置してください。")
        return Position(tuple(board), (tuple(counts[0]), tuple(counts[1])), int(turn == "w"))

    def in_zone(self, square, side):
        row = square // BOARD_SIZE
        return (row if side == BLACK else 8 - row) < self.zone_depth

    def attacks_from(self, position, source):
        symbol = position.board[source]
        if not symbol:
            return
        for ray in self.geometry[symbol][source]:
            for target in ray:
                yield target
                if position.board[target]:
                    break
        yield from self.extra_king_steps(position, source, symbol)

    def visible_squares(self, position, side):
        visible = set()
        for square, symbol in enumerate(position.board):
            if symbol and piece_side(symbol) == side:
                visible.add(square)
                visible.update(self.attacks_from(position, square))
        return visible

    def king_square(self, position, side):
        return position.board.index(owned(self.royal, side))

    def extra_king_steps(self, position, source, symbol):
        steps = self.king_steps.get(symbol)
        if not steps:
            return ()
        try:
            king = self.king_square(position, piece_side(symbol))
        except ValueError:
            return ()
        if source in KING_NEIGHBORS[king]:
            return steps[source]
        return ()

    def king_supporters(self, position, side):
        if not self.king_steps:
            return
        try:
            king = self.king_square(position, side)
        except ValueError:
            return
        for source in KING_NEIGHBORS[king]:
            symbol = position.board[source]
            steps = self.king_steps.get(symbol)
            if steps and piece_side(symbol) == side:
                yield source, steps[source]

    def is_attacked(self, position, target, by_side):
        board = position.board
        for source, routes in self.incoming[by_side][target]:
            for path in routes.get(board[source], ()):
                if not any(board[square] for square in path):
                    return True
        return bool(self.king_steps) and any(
            target in steps for _, steps in self.king_supporters(position, by_side)
        )

    def in_check(self, position, side):
        return not self.fog and self.is_attacked(position, self.king_square(position, side), 1 - side)

    def piece_moves(self, position, source):
        symbol = position.board[source]
        if not symbol or piece_side(symbol) != position.turn:
            return
        kind = piece_kind(symbol)
        piece = self.pieces[kind]
        side = position.turn
        for target in dict.fromkeys(self.attacks_from(position, source)):
            occupant = position.board[target]
            if occupant and (piece_side(occupant) == side or (not self.fog and piece_kind(occupant) == self.royal)):
                continue
            if self.geometry[symbol][target] or self.extra_king_steps(position, target, symbol):
                yield Move(target, source=source)
            if piece.promotes_to and (self.in_zone(source, side) or self.in_zone(target, side)):
                yield Move(target, source=source, promote=True)
                for promotion in piece.alternate_promotions:
                    yield Move(target, source=source, promote=promotion)

    def drop_moves(self, position, kind, visible=None):
        if kind not in self.hand_index or not position.hands[position.turn][self.hand_index[kind]]:
            return
        occupied_files = set()
        side = position.turn
        piece = self.pieces[kind]
        if piece.unique_in_file:
            occupied_files = {
                index % BOARD_SIZE for index, symbol in enumerate(position.board)
                if symbol and piece_side(symbol) == side and piece_kind(symbol) == kind
            }
        orientations = ROTATIONS if piece.oriented_on_drop else (None,)
        forms = tuple((heading, self.symbol(kind, side, heading)) for heading in orientations)
        if self.fog and visible is None:
            visible = self.visible_squares(position, side)
        for target, symbol in enumerate(position.board):
            if not symbol and target % BOARD_SIZE not in occupied_files and (visible is None or target in visible):
                for heading, form in forms:
                    if self.geometry[form][target] or self.extra_king_steps(position, target, form):
                        yield Move(target, drop=kind, orientation=heading)

    def after(self, position, move):
        """検証済みの指し手を適用する。"""
        side = position.turn
        board = list(position.board)
        hands = list(position.hands)
        if move.drop:
            hand = list(hands[side])
            hand[self.hand_index[move.drop]] -= 1
            hands[side] = tuple(hand)
            symbol = self.symbol(move.drop, side, move.orientation)
        else:
            taken = piece_kind(board[move.target])
            if taken and taken != self.royal:
                hand = list(hands[side])
                hand[self.hand_index[self.demote.get(taken, taken)]] += 1
                hands[side] = tuple(hand)
            symbol = board[move.source]
            board[move.source] = ""
            if move.promote:
                kind = move.promotion_kind(self.pieces[piece_kind(symbol)])
                symbol = self.symbol(kind, side, piece_orientation(symbol))
        board[move.target] = symbol
        return Position(tuple(board), tuple(hands), 1 - side)

    def legal_child(self, position, move):
        """駒の動きと着手先を検証した候補に、王手と打ち歩詰めの判定を行う。"""
        next_position = self.after(position, move)
        if self.fog:
            return next_position
        if self.in_check(next_position, position.turn):
            return None
        if move.drop and self.pieces[move.drop].no_mating_drop:
            enemy_king = self.king_square(next_position, next_position.turn)
            if enemy_king in self.attacks_from(next_position, move.target):
                if next(self.legal_moves(next_position), None) is None:
                    return None
        return next_position

    def is_legal(self, position, move):
        candidates = self.drop_moves(position, move.drop) if move.drop else self.piece_moves(position, move.source)
        return move in candidates and self.legal_child(position, move) is not None

    def candidates(self, position, include_drops=True):
        for source, symbol in enumerate(position.board):
            if symbol and piece_side(symbol) == position.turn:
                yield from self.piece_moves(position, source)
        if include_drops:
            visible = self.visible_squares(position, position.turn) if self.fog and any(position.hands[position.turn]) else None
            for kind in self.hand_kinds:
                yield from self.drop_moves(position, kind, visible)

    def legal_moves(self, position):
        for move in self.candidates(position):
            if self.legal_child(position, move) is not None:
                yield move

    def declaration(self, position):
        if self.fog:
            return None
        side = position.turn
        if not self.in_zone(self.king_square(position, side), side) or self.in_check(position, side):
            return None
        camp_kinds = [
            piece_kind(symbol)
            for square, symbol in enumerate(position.board)
            if symbol and piece_side(symbol) == side and self.in_zone(square, side)
        ]
        camp = [self.pieces[self.demote.get(kind, kind)] for kind in camp_kinds if kind != self.royal]
        points = sum(piece.points for piece in camp) + sum(
            self.pieces[kind].points * count for kind, count in zip(self.hand_kinds, position.hands[side])
        )
        if len(camp) >= 10 and points >= 24:
            return Result("declaration", side if points >= 31 else None)
        return None


@dataclass(frozen=True)
class Result:
    reason: str
    winner: int | None = None


def repetition_result(checks, start):
    cycle = checks[start:]
    mover = cycle[-1][0]
    checker = next((side for side in (mover, 1 - mover) if all(
        checked for player, checked in cycle if player == side
    )), None)
    return Result("perpetual_check", 1 - checker) if checker is not None else Result("repetition")


STANDARD = Rules()


def _directions(value, limit, label):
    if not isinstance(value, list) or any(
        not isinstance(vector, list) or len(vector) != 2
        or not all(type(component) is int and abs(component) <= limit for component in vector)
        or vector == [0, 0] for vector in value
    ):
        raise ValueError(f"{label} に有効な移動方向を指定してください。")
    return tuple(map(tuple, value))


def _rank_slides(value, kind):
    error = f"{kind} の rank_slides には rank、length、directions を指定してください。"
    if not isinstance(value, list):
        raise ValueError(error)
    moves = []
    for item in value:
        if not isinstance(item, dict) or item.keys() != {"rank", "length", "directions"}:
            raise ValueError(error)
        rank, length = item["rank"], item["length"]
        if (
            type(rank) is not int or not 1 <= rank <= BOARD_SIZE
            or type(length) is not int or not 1 <= length < BOARD_SIZE
        ):
            raise ValueError(error)
        directions = _directions(item["directions"], 1, f"{kind} の rank_slides")
        moves.extend((rank, direction, length) for direction in directions)
    return tuple(moves)


def load_rules(path):
    """標準の駒定義に、ローカルのJSON設定を重ねる。"""
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.keys() - {"pieces", "start_sfen", "zone_depth", "forest", "fog"}:
        raise ValueError("ルール設定には pieces、start_sfen、zone_depth、forest、fog を指定できます。")
    pieces = dict(STANDARD_PIECES)
    overrides = config.get("pieces", {})
    if not isinstance(overrides, dict):
        raise ValueError("pieces は駒の記号をキーとするオブジェクトにしてください。")
    for kind, values in overrides.items():
        if not re.fullmatch(r"\+?[A-Z]", kind) or not isinstance(values, dict):
            raise ValueError("駒の記号には英大文字1字か、+付きの英大文字1字を使ってください。")
        fields = dict(values)
        for field, limit in (("steps", BOARD_SIZE - 1), ("slides", 1), ("king_adjacent_steps", 1)):
            if field in fields:
                fields[field] = _directions(fields[field], limit, f"{kind} の {field}")
        if "rank_slides" in fields:
            fields["rank_slides"] = _rank_slides(fields["rank_slides"], kind)
        if "alternate_promotions" in fields:
            alternatives = fields["alternate_promotions"]
            if not isinstance(alternatives, list) or any(
                not isinstance(target, str) or not re.fullmatch(r"\+[A-Z]", target) for target in alternatives
            ):
                raise ValueError(f"{kind} の alternate_promotions には + 付きの駒の記号を指定してください。")
            fields["alternate_promotions"] = tuple(alternatives)
        piece = replace(pieces.get(kind, Piece(kind)), **fields)
        if not isinstance(piece.name, str) or not piece.name.strip() or type(piece.points) is not int or piece.points < 0:
            raise ValueError(f"{kind} の駒名または点数が正しくありません。")
        if piece.promotes_to is not None and piece.promotes_to != "+" + kind:
            raise ValueError(f"{kind} の成り駒の記号は +{kind} にしてください。")
        if piece.alternate_promotions and not piece.promotes_to:
            raise ValueError(f"{kind} の別の成り先を追加するには通常の成り先を指定してください。")
        flags = (piece.unique_in_file, piece.no_mating_drop, piece.royal, piece.oriented_on_drop)
        if any(type(flag) is not bool for flag in flags):
            raise ValueError(f"{kind} のルールの適用可否には true または false を指定してください。")
        pieces[kind] = piece
    targets = set()
    for kind, piece in pieces.items():
        for target in piece.promotion_targets:
            if kind.startswith("+") or piece.royal or target not in pieces or pieces[target].royal or target in targets:
                raise ValueError(f"{kind} に有効で重複しない成り駒を指定してください。")
            targets.add(target)
    for kind in pieces.keys() - targets:
        if kind.startswith("+"):
            raise ValueError(f"{kind} に対応する成る前の駒を指定してください。")
    zone_depth = config.get("zone_depth", 3)
    start_sfen = config.get("start_sfen", START_SFEN)
    if type(zone_depth) is not int or not 0 <= zone_depth < BOARD_SIZE or not isinstance(start_sfen, str):
        raise ValueError("zone_depth には0から8、start_sfen にはSFEN文字列を指定してください。")
    forest = config.get("forest", [])
    if not isinstance(forest, list) or any(
        not isinstance(square, str) or not re.fullmatch(r"[1-9][a-i]", square) for square in forest
    ):
        raise ValueError("forest は 5e のような升目の配列にしてください。")
    fog = config.get("fog", False)
    if type(fog) is not bool:
        raise ValueError("fog は true または false を指定してください。")
    return Rules(pieces, start_sfen, zone_depth, map(square_index, forest), fog)


class Game:
    def __init__(self, rules=STANDARD, position=None):
        self.rules = rules
        self.position = rules.start if position is None else position
        self.start = self.position
        self.moves = []
        # 灯火で過去の手番の視界を復元するため、着手前の局面を順番に保持する。
        self.past_positions = []
        self.record = []
        self.checks = []
        self.occurrences = defaultdict(list, {self.position: [0]})
        self.result = None

    def play(self, value):
        if self.result:
            raise ValueError("対局は終了しています。")
        move = Move.from_usi(value)
        if not self.rules.is_legal(self.position, move):
            raise ValueError(f"指せない手です（{value}）。")
        mover = self.position.turn
        kind = move.drop or piece_kind(self.position.board[move.source])
        rank = "一二三四五六七八九"[move.target // BOARD_SIZE]
        file = "９８７６５４３２１"[move.target % BOARD_SIZE]
        label = file + rank + self.rules.pieces[kind].name
        if move.promote:
            label += "成"
            if isinstance(move.promote, str):
                label += f"（{self.rules.pieces[move.promote].name}）"
        elif move.drop:
            label += "打"
            if move.orientation:
                label += FACING_ARROWS[move.orientation]
        elif Move(move.target, move.source, promote=True) in self.rules.piece_moves(self.position, move.source):
            label += "不成"
        self.record.append({"usi": value, "label": label})
        captured = piece_kind(self.position.board[move.target])
        if self.rules.fog:
            self.past_positions.append(self.position)
        self.position = self.rules.after(self.position, move)
        self.moves.append(value)
        if captured == self.rules.royal:
            self.result = Result("king_capture", mover)
            return
        check = self.rules.in_check(self.position, self.position.turn)
        self.checks.append((mover, check))
        occurrences = self.occurrences[self.position]
        occurrences.append(len(self.moves))

        if next(self.rules.legal_moves(self.position), None) is None:
            self.result = Result("mate" if check else "no_legal_move", mover)
        elif len(occurrences) == 4:
            self.result = repetition_result(self.checks, occurrences[0])
        elif len(self.moves) >= 500 and not check:
            self.result = Result("move_limit")

    def declaration(self):
        return self.rules.declaration(self.position) if len(self.moves) < 500 and not self.result else None

    def declare(self):
        result = self.declaration()
        if not result:
            raise ValueError("現在の局面では入玉宣言できません。")
        self.result = result
