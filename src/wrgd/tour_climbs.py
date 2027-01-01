"""ツール・ド・フランスの有名峠との比較。

走った登り区間を、アルプ・デュエズやモン・ヴァントゥなどの
有名峠に例えて「ここは○○峠に似てる」と楽しむための比較である。
公式の格付けや難易度判定ではない。

有名峠の距離・獲得標高・平均勾配・最大勾配・山頂標高は
公開情報に基づく概略値で、登りの開始・終了地点の取り方で
数値は変わる。出典は同梱データ（``data/tour_climbs.json``）の
各峠の ``source_name`` / ``source_url`` に記録している
（2027年1月確認）。

比較の方法:

- 「勾配の感じが近い峠」: 平均勾配（%）の差が一番小さい有名峠。
- 「規模（スケール）」: その峠に対する距離比と獲得標高比の
  幾何平均×100（%）。勾配が同じなら距離比と獲得標高比は
  ほぼ等しくなり、その値がそのままスケールになる。
- 「形が一番近い峠」: 距離・獲得標高・平均勾配それぞれの
  比の対数を二乗して合計した値が一番小さい有名峠。
  大きさと勾配の両方が似ている峠を選ぶ。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from wrgd.models.climb import Climb

# 有名峠データの出典表示。
ATTRIBUTION = (
    "有名峠の数値: 公開情報に基づく概略値"
    "（各峠の出典は同梱データ tour_climbs.json に記録、2027年1月確認）"
)

# 概略データである旨の注意書き。
DISCLAIMER = (
    "ツール比較は楽しむための目安です。有名峠の数値は開始・終了地点の"
    "取り方で変わる概略値で、公式の格付けや難易度ではありません。"
)


@dataclass(frozen=True)
class FamousClimb:
    """ツール・ド・フランスの有名峠1件（概略値）。"""

    climb_id: str
    name: str
    short_name: str
    original_name: str
    start: str
    distance_km: float
    elevation_gain_m: float
    average_gradient_pct: float
    max_gradient_pct: float
    summit_elevation_m: float
    source_name: str
    source_url: str
    note: str


@dataclass(frozen=True)
class TourComparison:
    """検出した登り1区間と有名峠との比較結果。

    Attributes:
        gradient_match: 平均勾配が一番近い有名峠（勾配の感じ）。
        scale_pct: gradient_match に対する規模（%）。
            距離比と獲得標高比の幾何平均×100。
        distance_ratio_pct: gradient_match に対する距離の比（%）。
        gain_ratio_pct: gradient_match に対する獲得標高の比（%）。
        gradient_diff_pct_points: 平均勾配の差（パーセントポイント、
            検出区間−有名峠）。
        closest_match: 距離・獲得標高・平均勾配の形が一番近い有名峠。
        closest_scale_pct: closest_match に対する規模（%）。
        similarity_pct: closest_match との近さの目安（100が同一形状）。
            対数比の二乗和の平方根を d として 100×exp(-d)。
    """

    gradient_match: FamousClimb
    scale_pct: float
    distance_ratio_pct: float
    gain_ratio_pct: float
    gradient_diff_pct_points: float
    closest_match: FamousClimb
    closest_scale_pct: float
    similarity_pct: float

    @property
    def badge(self) -> str:
        """シェアカード用バッジ文言（例: アルプ・デュエズの約50%スケール！）。"""
        return f"{self.gradient_match.short_name}の約{self.scale_pct:.0f}%スケール！"


@lru_cache(maxsize=1)
def load_famous_climbs() -> tuple[FamousClimb, ...]:
    """同梱データから有名峠一覧を読み込む。"""
    data = json.loads(
        resources.files("wrgd.data")
        .joinpath("tour_climbs.json")
        .read_text(encoding="utf-8")
    )
    return tuple(
        FamousClimb(
            climb_id=item["id"],
            name=item["name"],
            short_name=item["short_name"],
            original_name=item["original_name"],
            start=item["start"],
            distance_km=float(item["distance_km"]),
            elevation_gain_m=float(item["elevation_gain_m"]),
            average_gradient_pct=float(item["average_gradient_pct"]),
            max_gradient_pct=float(item["max_gradient_pct"]),
            summit_elevation_m=float(item["summit_elevation_m"]),
            source_name=item["source_name"],
            source_url=item["source_url"],
            note=item["note"],
        )
        for item in data["climbs"]
    )


def _ratios(climb: Climb, famous: FamousClimb) -> tuple[float, float, float]:
    """距離・獲得標高・平均勾配の比（検出区間÷有名峠）を返す。"""
    return (
        climb.distance_m / 1000.0 / famous.distance_km,
        climb.total_ascent_m / famous.elevation_gain_m,
        climb.average_gradient_pct / famous.average_gradient_pct,
    )


def _scale_pct(climb: Climb, famous: FamousClimb) -> float:
    """距離比と獲得標高比の幾何平均×100（規模%）を返す。"""
    distance_ratio, gain_ratio, _ = _ratios(climb, famous)
    return math.sqrt(distance_ratio * gain_ratio) * 100.0


def _shape_distance(climb: Climb, famous: FamousClimb) -> float:
    """距離・獲得標高・平均勾配の対数比の二乗和の平方根を返す。"""
    return math.sqrt(sum(math.log(ratio) ** 2 for ratio in _ratios(climb, famous)))


def compare_climb(
    climb: Climb,
    famous_climbs: tuple[FamousClimb, ...] | None = None,
) -> TourComparison:
    """検出した登り区間を有名峠と比較する。

    Args:
        climb: 検出した登り区間。距離・獲得標高・平均勾配が
            すべて正であること。
        famous_climbs: 比較対象。省略時は同梱データの全峠。

    Raises:
        ValueError: 区間の数値が正でない、または比較対象が空の場合。
    """
    if (
        climb.distance_m <= 0
        or climb.total_ascent_m <= 0
        or climb.average_gradient_pct <= 0
    ):
        raise ValueError("climb distance, ascent and gradient must be positive.")
    candidates = famous_climbs if famous_climbs is not None else load_famous_climbs()
    if not candidates:
        raise ValueError("famous_climbs must not be empty.")

    gradient_match = min(
        candidates,
        key=lambda famous: (
            abs(climb.average_gradient_pct - famous.average_gradient_pct),
            abs(math.log(_scale_pct(climb, famous) / 100.0)),
        ),
    )
    closest_match = min(candidates, key=lambda famous: _shape_distance(climb, famous))
    distance_ratio, gain_ratio, _ = _ratios(climb, gradient_match)
    return TourComparison(
        gradient_match=gradient_match,
        scale_pct=_scale_pct(climb, gradient_match),
        distance_ratio_pct=distance_ratio * 100.0,
        gain_ratio_pct=gain_ratio * 100.0,
        gradient_diff_pct_points=(
            climb.average_gradient_pct - gradient_match.average_gradient_pct
        ),
        closest_match=closest_match,
        closest_scale_pct=_scale_pct(climb, closest_match),
        similarity_pct=100.0 * math.exp(-_shape_distance(climb, closest_match)),
    )


def format_tour_comparison(climb: Climb) -> str:
    """登り区間1件のツール比較を日本語の1行で返す。"""
    comparison = compare_climb(climb)
    famous = comparison.gradient_match
    text = (
        f"ツール比較（目安）: 勾配の感じは{famous.name}に近い"
        f"（平均{climb.average_gradient_pct:.1f}% vs "
        f"{famous.average_gradient_pct:.1f}%）、"
        f"規模は約{comparison.scale_pct:.0f}%スケール"
        f"（距離{comparison.distance_ratio_pct:.0f}%・"
        f"獲得標高{comparison.gain_ratio_pct:.0f}%）"
    )
    if comparison.closest_match.climb_id != famous.climb_id:
        text += (
            f"。形が一番近いのは{comparison.closest_match.name}"
            f"（約{comparison.closest_scale_pct:.0f}%スケール）"
        )
    return text + "。"
