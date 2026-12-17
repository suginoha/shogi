"""創作将棋の対局と棋譜再生。"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock

from ai_settings import EngineError, PRESETS
from lantern_ai import LanternEngine, observe
from rules import BLACK, WHITE, Game, Result, load_rules, piece_kind, piece_orientation, piece_side
from variant_ai import VariantEngine

ROOT = Path(__file__).resolve().parent
BUILTIN_MODES = {
    "hoshiwatari": ("星渡り", load_rules(ROOT / "variants" / "hoshiwatari.json")),
    "morinokyo": ("森の境", load_rules(ROOT / "variants" / "morinokyo.json")),
    "shiome": ("潮目", load_rules(ROOT / "variants" / "shiome.json")),
    "shirasagijo": ("白鷺城", load_rules(ROOT / "variants" / "shirasagijo.json")),
    "kintsugi": ("金継ぎ", load_rules(ROOT / "variants" / "kintsugi.json")),
    "karakuri": ("からくり", load_rules(ROOT / "variants" / "karakuri.json")),
    "tomoshibi": ("灯火", load_rules(ROOT / "variants" / "tomoshibi.json")),
}
BUILTIN_ENGINES = {
    rules: (
        LanternEngine(rules, ROOT / "variants" / f"{key}_openings.json") if rules.fog
        else VariantEngine(rules, f"{label}AI", ROOT / "variants" / f"{key}_openings.json")
    )
    for key, (label, rules) in BUILTIN_MODES.items()
}


def board_state(game, viewer=None):
    position, rules = game.position, game.rules
    check = rules.king_square(position, position.turn) if rules.in_check(position, position.turn) else None
    visible = rules.visible_squares(position, viewer) if viewer is not None else None
    return {
        "board": [
            {"kind": piece_kind(symbol), "side": piece_side(symbol), "facing": piece_orientation(symbol),
             "attacks": sorted(set(rules.attacks_from(position, square))) if viewer in (None, piece_side(symbol)) else []}
            if symbol and (visible is None or square in visible) else None
            for square, symbol in enumerate(position.board)
        ],
        "hands": [
            dict(zip(rules.hand_kinds, hand)) if viewer in (None, side) else None
            for side, hand in enumerate(position.hands)
        ],
        "visible": sorted(visible) if visible is not None else None,
        "guarding": [
            square for side in (0, 1) for square, _ in rules.king_supporters(position, side)
        ],
        "turn": position.turn,
        "check": check,
    }


def snapshot(game, opponent, metrics=None, viewer=None):
    position, rules = game.position, game.rules
    playable = not game.result and viewer in (None, position.turn)
    record = [
        entry if viewer in (None, (game.start.turn + index) % 2) else {"usi": None, "label": "非公開"}
        for index, entry in enumerate(game.record)
    ]
    return {
        **board_state(game, viewer),
        "pieces": {kind: piece.name for kind, piece in rules.pieces.items()},
        "forest": sorted(rules.forest),
        "boostedRanks": sorted(rules.boosted_ranks),
        "moves": [asdict(move) for move in rules.legal_moves(position)] if playable else [],
        "record": record,
        "result": asdict(game.result) if game.result else None,
        "declare": game.declaration() is not None,
        "engine": opponent is not None and opponent.available,
        "engineLabel": opponent.label if opponent is not None else None,
        "custom": True,
        "fog": rules.fog,
        "metrics": metrics,
    }


def update(data, engine, rules):
    if rules.fog:
        raise ValueError("灯火の対局には専用の対局IDが必要です。")
    if not isinstance(data, dict):
        raise ValueError("対局データが正しくありません。")
    history = data.get("history", [])
    if not isinstance(history, list) or len(history) > 2048:
        raise ValueError("棋譜が正しくありません。")
    game = Game(rules)
    action = data.get("action")
    if action == "replay":
        frames = [board_state(game)]
        for value in history:
            game.play(value)
            frames.append(board_state(game))
        return {"frames": frames}
    opponent = BUILTIN_ENGINES.get(rules)
    for value in history:
        game.play(value)
    metrics = None
    if action == "move":
        game.play(data.get("move"))
    elif action == "declare":
        game.declare()
    elif action == "resign" and not game.result:
        game.result = Result("resign", 1 - game.position.turn)
    elif action == "ai" and not game.result:
        preset = data.get("preset")
        if not isinstance(preset, str) or preset not in PRESETS:
            raise ValueError("思考時間が正しくありません。")
        if opponent is None:
            raise EngineError("この対局ルールは二人対局用です。")
        best, metrics = opponent.search(game, preset)
        if best == "resign":
            game.result = Result("resign", 1 - game.position.turn)
        elif best == "win":
            try:
                game.declare()
            except ValueError as error:
                raise EngineError("AIの入玉宣言を検証できませんでした。") from error
        else:
            try:
                game.play(best)
            except ValueError as error:
                raise EngineError(f"AIから不正な指し手を受信しました（{best}）。") from error
    elif action != "position":
        raise ValueError("操作を受け付けられません。")
    return snapshot(game, opponent, metrics)


@dataclass
class LanternMatch:
    game: Game
    human: int
    revision: int = 0
    lock: Lock = field(default_factory=Lock)


class LanternMatches:
    def __init__(self):
        self.matches = {}

    def update(self, data, rules, opponent):
        action = data.get("action")
        session = data.get("session")
        if action == "new" or (action == "position" and session is None):
            human = data.get("human", BLACK)
            if type(human) is not int or human not in (BLACK, WHITE):
                raise ValueError("灯火では先手か後手を選んでください。")
            session = token_urlsafe(18)
            match = LanternMatch(Game(rules), human)
            self.matches[session] = match
        else:
            match = self.matches.get(session) if isinstance(session, str) else None
            if match is None or match.game.rules is not rules:
                raise ValueError("灯火の対局が見つかりません。新しい対局を始めてください。")

        with match.lock:
            if action == "replay":
                if not match.game.result:
                    raise ValueError("棋譜は終局後に再生できます。")
                replay = Game(rules)
                frames = [board_state(replay)]
                for move in match.game.moves:
                    replay.play(move)
                    frames.append(board_state(replay))
                return {"frames": frames}
            if action not in ("new", "position") and data.get("revision") == match.revision:
                self.advance(match, action, data, opponent)
                match.revision += 1
            viewer = None if match.game.result else match.human
            state = snapshot(match.game, opponent, viewer=viewer)
            return {**state, "session": session, "revision": match.revision, "human": match.human}

    @staticmethod
    def advance(match, action, data, opponent):
        game = match.game
        human_turn = game.position.turn == match.human
        if action == "resume" and game.result:
            ply = data.get("ply")
            if type(ply) is not int or not 0 <= ply <= len(game.moves):
                raise ValueError("再開する手数が正しくありません。")
            resumed = Game(game.rules)
            for move in game.moves[:ply]:
                resumed.play(move)
            if resumed.result:
                raise ValueError("対局を続けられる局面を選んでください。")
            match.game = resumed
        elif action == "move" and not game.result and human_turn:
            game.play(data.get("move"))
        elif action == "resign" and not game.result and human_turn:
            game.result = Result("resign", 1 - match.human)
        elif action == "ai" and not game.result and not human_turn:
            preset = data.get("preset")
            if not isinstance(preset, str) or preset not in PRESETS:
                raise ValueError("思考時間が正しくありません。")
            # AIに渡すのは相手の見えない駒と持ち駒を消した、AI側の視界。
            move, _ = opponent.search(observe(game, game.position.turn), preset)
            try:
                game.play(move)
            except ValueError as error:
                raise EngineError("灯火AIの着手を検証できませんでした。") from error
        else:
            raise ValueError("操作を受け付けられません。")


