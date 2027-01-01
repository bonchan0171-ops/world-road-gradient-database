"""ファイル不要のゼロセットアップデモ。

決定的（deterministic）な合成山岳ルートと合成DEMを生成し、
既存の解析パイプラインで解析する。実在の道路・地形データではない。
"""

from __future__ import annotations

import contextlib
import io
import math
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import numpy as np
import rasterio
from rasterio.transform import from_bounds

from wrgd.analysis.orienteering import analyze_orienteering
from wrgd.io.dem_loader import DEMLoader
from wrgd.io.geojson_writer import GeoJSONWriter
from wrgd.models.orienteering import ControlPoint, OrienteeringSummary
from wrgd.profile import ElevationProfile
from wrgd.road.builder import RoadSegmentBuilder
from wrgd.road.segment import RoadSegment
from wrgd.visualization.leaflet import export_leaflet_map
from wrgd.visualization.share_card import write_share_card
from wrgd.visualization.terrain_card import write_terrain_card

# 合成DEMの範囲（緯度・経度）。実在の地形とは無関係な値。
_DEM_BOUNDS = (137.94, 34.96, 138.06, 35.10)  # 西, 南, 東, 北
_DEM_WIDTH = 240
_DEM_HEIGHT = 280
_ROUTE_POINTS = 61


@dataclass(frozen=True, slots=True)
class DemoResult:
    """デモ実行結果。"""

    segment: RoadSegment
    profile_path: Path
    geojson_path: Path
    map_path: Path
    card_path: Path
    terrain_card_path: Path | None = None


def demo_route_coordinates() -> list[tuple[float, float]]:
    """つづら折りの合成山岳ルート座標（緯度, 経度）を返す。"""
    coordinates: list[tuple[float, float]] = []
    for index in range(_ROUTE_POINTS):
        ratio = index / (_ROUTE_POINTS - 1)
        latitude = 34.985 + 0.10 * ratio
        # 峠道らしいつづら折りを正弦波で表現する。
        longitude = 138.0 + 0.012 * math.sin(6.0 * math.pi * ratio)
        coordinates.append((latitude, longitude))
    return coordinates


def _synthetic_elevations(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
) -> np.ndarray:
    """合成DEMの標高（m）を解析式で決定的に計算する。"""
    ridge = 380.0 * np.exp(-(((latitudes - 35.035) / 0.035) ** 2))
    undulation = (
        40.0 * np.sin(40.0 * (longitudes - 138.0)) * np.cos(30.0 * (latitudes - 35.0))
    )
    return cast(np.ndarray, 400.0 + ridge + undulation)


def write_demo_dem(path: Path) -> Path:
    """合成DEMをGeoTIFFとして書き出す。"""
    west, south, east, north = _DEM_BOUNDS
    longitudes = np.linspace(west, east, _DEM_WIDTH)
    latitudes = np.linspace(north, south, _DEM_HEIGHT)
    lon_grid, lat_grid = np.meshgrid(longitudes, latitudes)
    elevations = _synthetic_elevations(lat_grid, lon_grid).astype(np.float32)

    path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "width": _DEM_WIDTH,
        "height": _DEM_HEIGHT,
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": from_bounds(west, south, east, north, _DEM_WIDTH, _DEM_HEIGHT),
    }
    with rasterio.open(path, "w", **profile) as dataset:
        dataset.write(elevations, 1)
    return path


def demo_orienteering_summary(segment: RoadSegment) -> OrienteeringSummary:
    """デモ用の合成コントロール・時刻でオリエンテーリング集計を作る。

    軌跡を6等分する位置にコントロール1〜5を置き、時刻は
    6分/kmペースで進んだものとする（合成データ）。
    """
    count = len(segment.coordinates)
    controls = [
        ControlPoint(
            name=str(number),
            latitude=segment.coordinates[index][0],
            longitude=segment.coordinates[index][1],
        )
        for number, index in enumerate(
            (round(count * ratio / 6) for ratio in range(1, 6)), start=1
        )
    ]
    start = datetime(2026, 1, 1, tzinfo=UTC)
    elapsed_m = 0.0
    times = [start]
    for distance in segment.distances:
        elapsed_m += distance
        times.append(start + timedelta(seconds=elapsed_m * 0.36))
    return analyze_orienteering(segment, controls=controls, times=times)


def demo_elevation(latitude: float, longitude: float) -> float:
    """合成DEMの標高を1点分返す（地形図カードのデモ用）。"""
    return float(_synthetic_elevations(np.array([latitude]), np.array([longitude]))[0])


def run_demo(
    output_dir: Path,
    card_path: Path | None = None,
    mode: str = "road",
    terrain_card_path: Path | None = None,
) -> DemoResult:
    """合成データで解析を実行し、PNG・GeoJSON・HTML地図・シェアカードを書き出す。"""
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temp_dir:
        dem_path = write_demo_dem(Path(temp_dir) / "demo_dem.tif")
        dem_loader = DEMLoader(dem_path)
        # DEMLoaderの情報表示はデモのレポートを煩雑にするため抑える。
        with contextlib.redirect_stdout(io.StringIO()):
            dem_loader.load()
        segment = RoadSegmentBuilder(dem_loader).build(demo_route_coordinates())

    profile_path = output_dir / "elevation_profile.png"
    geojson_path = output_dir / "segments.geojson"
    map_path = output_dir / "gradient_map.html"

    ElevationProfile(segment).save_image(
        profile_path,
        title="WRGD Demo Elevation Profile (synthetic data)",
    )
    GeoJSONWriter(geojson_path).write_segments(segment)
    export_leaflet_map(
        geojson_path=str(geojson_path),
        html_path=str(map_path),
        title="WRGD Demo Gradient Map (synthetic data)",
    )
    if card_path is None:
        card_path = output_dir / "share_card.svg"
    write_share_card(
        segment,
        card_path,
        "デモの峠道（合成データ）",
        mode=mode,
        orienteering=(
            demo_orienteering_summary(segment) if mode == "orienteering" else None
        ),
    )
    if terrain_card_path is not None:
        write_terrain_card(
            segment,
            terrain_card_path,
            "デモの峠道（合成データ）",
            demo_elevation,
            attribution="合成データ（実在の地形ではありません）",
        )
    return DemoResult(
        segment=segment,
        profile_path=profile_path,
        geojson_path=geojson_path,
        map_path=map_path,
        card_path=card_path,
        terrain_card_path=terrain_card_path,
    )
