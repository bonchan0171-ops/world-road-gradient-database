"""標高グリッドから窪地（水がたまりやすい箇所）を推定する。

考え方: ルート周辺の標高を面（グリッド）で取得し、優先度付き
洪水法（priority-flood）で「窪地を埋めた標高」を計算する。
埋めた標高と元の標高の差が大きいセルは、水がどこにも流れずに
たまる窪地と推定できる。これは QGIS / GRASS の r.fill.dir で
窪地を抽出する手法と同じ考え方である。

参考（手法の考え方のみ。文章・画像は転載していない）:
- 【大雨災害】QGISで道路に水がたまりやすい（かもしれない）箇所を
  推定する https://qiita.com/koukita/items/956c2b94a66f8209c657
  （5mDEMが適し、1mDEMは細かすぎるという知見を含む）

注意: 地形のみからの推定であり、排水施設・路肩・塀などの人工物に
より実際と異なる場合がある。冠水の判定ではなく、公式の
ハザードマップやリアルタイム情報の代わりにはならない。
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable
from dataclasses import dataclass

# 窪地とみなす深さ（埋めた標高との差）の下限（m）。
# DEMのノイズで生じる浅い窪みを除くための目安。
MIN_DEPTH_M = 0.3
# グリッド間隔の目標（m）。5m相当の標高データを少し均して使う。
TARGET_SPACING_M = 10.0
# 計算量の上限（セル数）。超える場合は間隔を粗くする。
MAX_CELLS = 250_000
# ルートの外側に確保する余白（m）。窪地の出口を判定するため。
MARGIN_M = 300.0
# 近い窪地候補（この距離以内）は最も深いものだけ残す。
MERGE_DISTANCE_M = 200.0

ElevationFunc = Callable[[float, float], float]


@dataclass(frozen=True)
class DepressionSpot:
    """水がたまりやすいかもしれない箇所（地形からの推定）。"""

    lat: float
    lon: float
    distance_m: float  # 出発地からの距離
    elevation_m: float
    depth_m: float  # 窪地の深さの目安（埋めた標高との差）


def fill_depression_depths(
    grid: list[list[float]],
) -> list[list[float]]:
    """優先度付き洪水法で各セルの窪地の深さ（m）を返す。

    グリッドの縁と欠損（NaN）セルを水の出口とし、低い縁から
    内側へ「水位」を広げる。水位が元の標高より高いセルは、
    その差の分だけ水がたまる窪地と推定する。8近傍で接続する。
    """
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    filled = [[math.nan] * cols for _ in range(rows)]
    heap: list[tuple[float, int, int]] = []
    for r in range(rows):
        for c in range(cols):
            value = grid[r][c]
            on_edge = r == 0 or c == 0 or r == rows - 1 or c == cols - 1
            if on_edge or not math.isfinite(value):
                # 欠損セルは出口として扱い、周囲を窪地にしない。
                level = value if math.isfinite(value) else -math.inf
                filled[r][c] = level
                heapq.heappush(heap, (level, r, c))
    while heap:
        level, r, c = heapq.heappop(heap)
        if level != filled[r][c]:
            continue
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nr, nc = r + dr, c + dc
                if not (0 <= nr < rows and 0 <= nc < cols):
                    continue
                if math.isfinite(filled[nr][nc]) or filled[nr][nc] == -math.inf:
                    continue
                # 隣のセルは、自分の標高か流入した水位の高い方まで埋まる。
                filled[nr][nc] = max(grid[nr][nc], level)
                heapq.heappush(heap, (filled[nr][nc], nr, nc))
    return [
        [
            (
                max(0.0, filled[r][c] - grid[r][c])
                if math.isfinite(grid[r][c]) and math.isfinite(filled[r][c])
                else 0.0
            )
            for c in range(cols)
        ]
        for r in range(rows)
    ]


def _smooth_grid(grid: list[list[float]]) -> list[list[float]]:
    """3x3平均で細かいノイズを均す（欠損は除いて平均する）。"""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    smoothed: list[list[float]] = []
    for r in range(rows):
        row: list[float] = []
        for c in range(cols):
            values = [
                grid[nr][nc]
                for nr in range(max(0, r - 1), min(rows, r + 2))
                for nc in range(max(0, c - 1), min(cols, c + 2))
                if math.isfinite(grid[nr][nc])
            ]
            row.append(sum(values) / len(values) if values else math.nan)
        smoothed.append(row)
    return smoothed


class DepressionGrid:
    """ルート周辺の標高グリッドと窪地の深さ。"""

    def __init__(
        self,
        *,
        min_lat: float,
        min_lon: float,
        d_lat: float,
        d_lon: float,
        elevations: list[list[float]],
        depths: list[list[float]],
        spacing_m: float,
    ) -> None:
        self.min_lat = min_lat
        self.min_lon = min_lon
        self.d_lat = d_lat
        self.d_lon = d_lon
        self.elevations = elevations
        self.depths = depths
        self.spacing_m = spacing_m

    @property
    def rows(self) -> int:
        return len(self.depths)

    @property
    def cols(self) -> int:
        return len(self.depths[0]) if self.depths else 0

    def boundary_points(self) -> list[tuple[float, float]]:
        """グリッド範囲の四隅（標高タイル取得範囲の指定用）。"""
        max_lat = self.min_lat + self.d_lat * (self.rows - 1)
        max_lon = self.min_lon + self.d_lon * (self.cols - 1)
        return [
            (self.min_lat, self.min_lon),
            (self.min_lat, max_lon),
            (max_lat, max_lon),
            (max_lat, self.min_lon),
            (self.min_lat, self.min_lon),
        ]

    def depth_at(self, lat: float, lon: float) -> tuple[float, float]:
        """地点の窪地の深さと標高を返す（最も近いセル）。"""
        r = round((lat - self.min_lat) / self.d_lat) if self.d_lat else 0
        c = round((lon - self.min_lon) / self.d_lon) if self.d_lon else 0
        r = min(max(r, 0), self.rows - 1)
        c = min(max(c, 0), self.cols - 1)
        return self.depths[r][c], self.elevations[r][c]

    def spots_for_route(
        self,
        points: list[tuple[float, float]],
        cumulative: list[float],
        *,
        min_depth_m: float = MIN_DEPTH_M,
    ) -> list[DepressionSpot]:
        """ルートが窪地を通る箇所を、近いものはまとめて返す。"""
        candidates: list[DepressionSpot] = []
        for (lat, lon), distance in zip(points, cumulative):
            depth, elevation = self.depth_at(lat, lon)
            if depth >= min_depth_m and math.isfinite(elevation):
                candidates.append(
                    DepressionSpot(
                        lat=lat,
                        lon=lon,
                        distance_m=distance,
                        elevation_m=elevation,
                        depth_m=depth,
                    )
                )
        merged: list[DepressionSpot] = []
        last_distance: float | None = None
        for spot in candidates:
            # 候補が連続する区間は1か所にまとめ、最も深い地点を残す。
            if (
                merged
                and last_distance is not None
                and spot.distance_m - last_distance <= MERGE_DISTANCE_M
            ):
                if spot.depth_m > merged[-1].depth_m:
                    merged[-1] = spot
            else:
                merged.append(spot)
            last_distance = spot.distance_m
        return merged


def plan_grid(
    points: list[tuple[float, float]],
    *,
    spacing_m: float = TARGET_SPACING_M,
    max_cells: int = MAX_CELLS,
    margin_m: float = MARGIN_M,
) -> DepressionGrid:
    """ルート周辺グリッドの範囲と間隔を決める（標高は未取得）。

    セル数が上限を超える場合は間隔を粗くして収める。
    """
    if not points:
        raise ValueError("ルートの点がありません。")
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    center_lat = (min(lats) + max(lats)) / 2.0
    meters_per_deg_lat = 111320.0
    meters_per_deg_lon = 111320.0 * max(0.1, math.cos(math.radians(center_lat)))
    height_m = (max(lats) - min(lats)) * meters_per_deg_lat + 2 * margin_m
    width_m = (max(lons) - min(lons)) * meters_per_deg_lon + 2 * margin_m
    spacing = spacing_m
    cells = (height_m / spacing + 1) * (width_m / spacing + 1)
    if cells > max_cells:
        spacing *= math.sqrt(cells / max_cells)
    rows = max(3, int(height_m / spacing) + 1)
    cols = max(3, int(width_m / spacing) + 1)
    margin_lat = margin_m / meters_per_deg_lat
    margin_lon = margin_m / meters_per_deg_lon
    min_lat = min(lats) - margin_lat
    min_lon = min(lons) - margin_lon
    d_lat = (max(lats) + margin_lat - min_lat) / (rows - 1)
    d_lon = (max(lons) + margin_lon - min_lon) / (cols - 1)
    empty = [[math.nan] * cols for _ in range(rows)]
    return DepressionGrid(
        min_lat=min_lat,
        min_lon=min_lon,
        d_lat=d_lat,
        d_lon=d_lon,
        elevations=empty,
        depths=[[0.0] * cols for _ in range(rows)],
        spacing_m=spacing,
    )


def build_depression_grid(
    points: list[tuple[float, float]],
    get_elevation: ElevationFunc,
    *,
    spacing_m: float = TARGET_SPACING_M,
    max_cells: int = MAX_CELLS,
    margin_m: float = MARGIN_M,
) -> DepressionGrid:
    """標高グリッドを取得し、窪地の深さを計算して返す。"""
    grid = plan_grid(
        points, spacing_m=spacing_m, max_cells=max_cells, margin_m=margin_m
    )
    elevations = [
        [
            get_elevation(grid.min_lat + grid.d_lat * r, grid.min_lon + grid.d_lon * c)
            for c in range(grid.cols)
        ]
        for r in range(grid.rows)
    ]
    smoothed = _smooth_grid(elevations)
    grid.elevations = smoothed
    grid.depths = fill_depression_depths(smoothed)
    return grid
