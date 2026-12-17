"""駒の定義。方向ベクトルは先手から見た (列、段)。"""

from dataclasses import dataclass
from types import MappingProxyType

Direction = tuple[int, int]
RankSlide = tuple[int, Direction, int]

FORWARD = (0, -1)
ORTHOGONAL = (FORWARD, (-1, 0), (1, 0), (0, 1))
DIAGONAL = ((-1, -1), (1, -1), (-1, 1), (1, 1))
GOLD = ORTHOGONAL + DIAGONAL[:2]


@dataclass(frozen=True)
class Piece:
    name: str
    steps: tuple[Direction, ...] = ()
    slides: tuple[Direction, ...] = ()
    promotes_to: str | None = None
    unique_in_file: bool = False
    no_mating_drop: bool = False
    royal: bool = False
    points: int = 1
    rank_slides: tuple[RankSlide, ...] = ()
    king_adjacent_steps: tuple[Direction, ...] = ()
    alternate_promotions: tuple[str, ...] = ()
    oriented_on_drop: bool = False

    @property
    def promotion_targets(self):
        return (self.promotes_to, *self.alternate_promotions) if self.promotes_to else ()


STANDARD_PIECES = MappingProxyType({
    "K": Piece("玉", ORTHOGONAL + DIAGONAL, royal=True, points=0),
    "R": Piece("飛", slides=ORTHOGONAL, promotes_to="+R", points=5),
    "B": Piece("角", slides=DIAGONAL, promotes_to="+B", points=5),
    "G": Piece("金", GOLD),
    "S": Piece("銀", (FORWARD,) + DIAGONAL, promotes_to="+S"),
    "N": Piece("桂", ((-1, -2), (1, -2)), promotes_to="+N"),
    "L": Piece("香", slides=(FORWARD,), promotes_to="+L"),
    "P": Piece("歩", (FORWARD,), promotes_to="+P", unique_in_file=True, no_mating_drop=True),
    "+R": Piece("竜", DIAGONAL, ORTHOGONAL),
    "+B": Piece("馬", ORTHOGONAL, DIAGONAL),
    "+S": Piece("全", GOLD),
    "+N": Piece("圭", GOLD),
    "+L": Piece("杏", GOLD),
    "+P": Piece("と", GOLD),
})
