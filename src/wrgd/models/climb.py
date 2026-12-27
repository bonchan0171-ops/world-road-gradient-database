"""登り区間（峠）のモデル。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Climb:
    """検出された1つの登り区間。

    Attributes:
        start_index: ルート点列における開始位置。
        end_index: ルート点列における終了位置。
        start_distance_m: ルート開始地点からの距離（m）。
        distance_m: 登り区間の距離（m）。
        elevation_gain_m: 区間の正味の標高差（m）。
        total_ascent_m: 区間内の上昇量の合計（m）。
        average_gradient_pct: 正味標高差から求めた平均勾配（%）。
        max_gradient_pct: 区間内の最大勾配（%）。
        score: カテゴリ分け用スコア（距離km × 平均勾配%）。
        category: "HC" / "1" / "2" / "3" / "4" / "uncategorized"。
    """

    start_index: int
    end_index: int
    start_distance_m: float
    distance_m: float
    elevation_gain_m: float
    total_ascent_m: float
    average_gradient_pct: float
    max_gradient_pct: float
    score: float
    category: str
