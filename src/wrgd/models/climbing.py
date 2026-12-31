"""ロッククライミング向け「アプローチと岩壁」のモデル。"""

from dataclasses import dataclass

from wrgd.models.hike import SteepSection


@dataclass(frozen=True, slots=True)
class WallSection:
    """軌跡から推定した岩壁区間。

    Attributes:
        start_distance_m: ルート開始地点からの距離（m）。
        horizontal_distance_m: 区間の水平距離（m）。
        height_m: 区間の標高差（壁の高さの推定、m）。
        angle_deg: 標高差と水平距離から求めた傾き（度、水平が0度）。
        category: 傾きの目安区分（「スラブ（緩い）」「垂直に近い」
            「オーバーハング気味」のいずれか）。
    """

    start_distance_m: float
    horizontal_distance_m: float
    height_m: float
    angle_deg: float
    category: str


@dataclass(frozen=True, slots=True)
class ClimbingSummary:
    """クライミングの集計（推定を含む試算）。

    Attributes:
        distance_m: 軌跡全体の距離（m）。
        ascent_m: 軌跡全体の累積登り（m）。
        descent_m: 軌跡全体の累積下り（m）。
        approach_distance_m: 岩壁区間の手前（アプローチ）の距離（m）。
            岩壁が見つからなければ軌跡全体の距離。
        approach_ascent_m: アプローチの累積登り（m）。
        approach_descent_m: アプローチの累積下り（m）。
        approach_steepest: アプローチで一番キツい所（約100m窓の平均
            勾配が最大の区間）。なければ None。
        approach_time_hours: アプローチの所要時間の目安（時間）。
        wall: 推定した岩壁区間。見つからなければ None。
        wall_tokyo_tower_count: 壁の高さの東京タワー（333m）換算
            （個分）。岩壁がなければ None。
    """

    distance_m: float
    ascent_m: float
    descent_m: float
    approach_distance_m: float
    approach_ascent_m: float
    approach_descent_m: float
    approach_steepest: SteepSection | None
    approach_time_hours: float
    wall: WallSection | None
    wall_tokyo_tower_count: float | None
