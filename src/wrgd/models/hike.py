"""ハイカー向け「山の記録」のモデル。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SteepSection:
    """急な登り区間（急登）。

    Attributes:
        start_distance_m: ルート開始地点からの距離（m）。
        distance_m: 区間の距離（m）。
        elevation_gain_m: 区間の正味の標高差（m）。
        average_gradient_pct: 区間の平均勾配（%）。
    """

    start_distance_m: float
    distance_m: float
    elevation_gain_m: float
    average_gradient_pct: float


@dataclass(frozen=True, slots=True)
class HikeSummary:
    """山の記録の集計。

    Attributes:
        distance_m: ルートの距離（m）。
        ascent_m: 累積の登り（m）。
        descent_m: 累積の下り（m）。
        highest_elevation_m: 最高点の標高（m）。
        lowest_elevation_m: 最低点の標高（m）。
        summit_reached: 登頂と判定されたか（推定）。
        summit_elevation_m: 登頂判定時の山頂の標高（m）。判定されなければ
            最高点の標高。
        summit_distance_m: 山頂（最高点）がルート開始から何m地点か。
        summit_latitude: 山頂（最高点）の緯度。
        summit_longitude: 山頂（最高点）の経度。
        steepest_section: 一番キツい登り区間。なければ None。
        steep_sections: 急登区間の一覧。
        course_time_hours: コースタイムの目安（時間）。
        fuji_count: 登った高さの富士山（3776m）換算（個分）。
        tokyo_tower_count: 登った高さの東京タワー（333m）換算（個分）。
    """

    distance_m: float
    ascent_m: float
    descent_m: float
    highest_elevation_m: float
    lowest_elevation_m: float
    summit_reached: bool
    summit_elevation_m: float
    summit_distance_m: float
    summit_latitude: float
    summit_longitude: float
    steepest_section: SteepSection | None
    steep_sections: tuple[SteepSection, ...]
    course_time_hours: float
    fuji_count: float
    tokyo_tower_count: float
