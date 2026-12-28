"""スキー／スノーボード向け「滑走の記録」のモデル。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SkiRun:
    """滑走1本（リフト等の上りと分けた下り区間、推定）。

    Attributes:
        start_distance_m: ルート開始地点からの距離（m）。
        distance_m: 滑った距離（m）。
        vertical_drop_m: 滑り降りた高さ（標高差、m）。
        average_angle_deg: 平均斜度（度）。
    """

    start_distance_m: float
    distance_m: float
    vertical_drop_m: float
    average_angle_deg: float


@dataclass(frozen=True, slots=True)
class SlopeSection:
    """一番急だった斜面の区間（約100m窓の平均、推定）。

    Attributes:
        start_distance_m: ルート開始地点からの距離（m）。
        distance_m: 区間の距離（m）。
        vertical_drop_m: 区間の標高差（m）。
        average_gradient_pct: 平均勾配（%、下りなので正の値で表す）。
        average_angle_deg: 平均斜度（度）。
        level: 初級・中級・上級の目安区分。
    """

    start_distance_m: float
    distance_m: float
    vertical_drop_m: float
    average_gradient_pct: float
    average_angle_deg: float
    level: str


@dataclass(frozen=True, slots=True)
class SkiSummary:
    """滑走の記録の集計（本数の判定・区分は目安）。

    Attributes:
        run_count: 滑走本数（推定）。
        lift_count: リフト等とみなした上り区間の数（推定）。
        ski_distance_m: 滑った距離の合計（m）。
        vertical_drop_m: 滑り降りた高さの合計（累積下降、m）。
        runs: 滑走1本ごとの一覧。
        longest_run: 一番長い1本。なければ None。
        steepest_slope: 一番急だった斜面。なければ None。
        slope_shares: 斜度分布（ゆるやか・中くらい・急・とても急の
            距離割合、0〜1）。滑走区間の距離で重み付けする。
    """

    run_count: int
    lift_count: int
    ski_distance_m: float
    vertical_drop_m: float
    runs: tuple[SkiRun, ...]
    longest_run: SkiRun | None
    steepest_slope: SlopeSection | None
    slope_shares: dict[str, float]
