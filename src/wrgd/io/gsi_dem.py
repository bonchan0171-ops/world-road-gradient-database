"""国土地理院の標高タイル（PNG）の取得と標高参照。

データ出典: 国土地理院（標高タイル）
https://maps.gsi.go.jp/development/demtile.html

標高タイルは無料で利用できるが、出典表示「国土地理院」が必要。
DEM1A（航空レーザ測量・約1m、最大z17）とDEM5A（約5m、z15）は
整備範囲が限られるため、範囲外ではDEM10B（約10m、全国、z14）へ
フォールバックする。

デコード仕様（公式ドキュメント）:
x = 2^16*R + 2^8*G + B とし、x < 2^23 なら x*0.01 m、
x = 2^23（RGB 128,0,0）は欠損、x > 2^23 なら (x - 2^24)*0.01 m。
"""

from __future__ import annotations

import math
import shutil
import urllib.error
import urllib.request
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np
import rasterio
from rasterio.errors import NotGeoreferencedWarning

BASE_URL = "https://cyberjapandata.gsi.go.jp/xyz"
ATTRIBUTION = "国土地理院（標高タイル） https://maps.gsi.go.jp/development/demtile.html"
TILE_SIZE = 256
# ルートが長くタイル数が多すぎる場合は粗いデータへ落とす上限。
DEFAULT_MAX_TILES = 512

Downloader = Callable[[str, Path], None]


class TileLevel:
    """標高タイルの種類とズームレベル。"""

    def __init__(self, name: str, zoom: int, label: str) -> None:
        self.name = name
        self.zoom = zoom
        self.label = label


# 優先順位の高い順（細かい順）。
LEVELS: tuple[TileLevel, ...] = (
    TileLevel("dem1a_png", 17, "DEM1A（航空レーザ測量・約1m）"),
    TileLevel("dem5a_png", 15, "DEM5A（航空レーザ測量・約5m）"),
    TileLevel("dem_png", 14, "DEM10B（約10m）"),
)
# 窪地判定用。1mデータは細かすぎて窪地をうまく抽出できないため
# 5m相当を優先する（参考: https://qiita.com/koukita/items/956c2b94a66f8209c657 ）。
DEPRESSION_LEVELS: tuple[TileLevel, ...] = LEVELS[1:]


def decode_rgb(red: int, green: int, blue: int) -> float | None:
    """RGB値から標高（m）を復号する。欠損は None。"""
    value = (red << 16) + (green << 8) + blue
    if value == 1 << 23:
        return None
    if value > 1 << 23:
        value -= 1 << 24
    return value * 0.01


def decode_tile(rgb: np.ndarray) -> np.ndarray:
    """(3, 高さ, 幅) のRGB配列を標高配列（欠損はNaN）へ変換する。"""
    values = (
        rgb[0].astype(np.int64) * (1 << 16)
        + rgb[1].astype(np.int64) * (1 << 8)
        + rgb[2].astype(np.int64)
    )
    elevations = (
        np.where(values > 1 << 23, values - (1 << 24), values).astype(np.float64) * 0.01
    )
    elevations[values == 1 << 23] = np.nan
    return cast(np.ndarray, elevations)


def tile_and_pixel(
    latitude: float, longitude: float, zoom: int
) -> tuple[int, int, int, int]:
    """緯度経度からタイル座標とタイル内ピクセル座標を返す。"""
    scale = 1 << zoom
    x_float = (longitude + 180.0) / 360.0 * scale
    latitude_rad = math.radians(max(-85.05112878, min(85.05112878, latitude)))
    y_float = (1.0 - math.asinh(math.tan(latitude_rad)) / math.pi) / 2.0 * scale
    tile_x = min(scale - 1, max(0, math.floor(x_float)))
    tile_y = min(scale - 1, max(0, math.floor(y_float)))
    pixel_x = min(TILE_SIZE - 1, max(0, math.floor((x_float - tile_x) * TILE_SIZE)))
    pixel_y = min(TILE_SIZE - 1, max(0, math.floor((y_float - tile_y) * TILE_SIZE)))
    return tile_x, tile_y, pixel_x, pixel_y


def tiles_along_route(
    coordinates: list[tuple[float, float]], zoom: int
) -> set[tuple[int, int]]:
    """ルート沿いに必要なタイル座標の集合を返す。

    区間をタイル幅の約1/4間隔で補間して数えることで、
    長い区間でも途中のタイルを取りこぼさない。
    """
    tiles: set[tuple[int, int]] = set()
    step_degrees = 360.0 / (1 << zoom) / 4.0
    for (lat1, lon1), (lat2, lon2) in zip(coordinates, coordinates[1:]):
        span = max(abs(lat2 - lat1), abs(lon2 - lon1))
        steps = max(1, math.ceil(span / step_degrees))
        for index in range(steps + 1):
            ratio = index / steps
            tile_x, tile_y, _, _ = tile_and_pixel(
                lat1 + (lat2 - lat1) * ratio,
                lon1 + (lon2 - lon1) * ratio,
                zoom,
            )
            tiles.add((tile_x, tile_y))
    if coordinates:
        tile_x, tile_y, _, _ = tile_and_pixel(*coordinates[-1], zoom)
        tiles.add((tile_x, tile_y))
    return tiles


def tile_url(level: TileLevel, tile_x: int, tile_y: int) -> str:
    """タイルのURLを返す。"""
    return f"{BASE_URL}/{level.name}/{level.zoom}/{tile_x}/{tile_y}.png"


def _download(url: str, destination: Path) -> None:
    """URLをファイルへダウンロードする（標準ライブラリのみ）。"""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "wrgd (https://github.com/bonchan0171-ops/world-road-gradient-database)"
        },
    )
    with urllib.request.urlopen(request) as response:
        with destination.open("wb") as file:
            shutil.copyfileobj(response, file)


class GSIDEMLoader:
    """国土地理院の標高タイルから標高を参照するローダー。

    DEMLoader と同じ ``get_elevation(lat, lon)`` を提供する。
    ``prepare`` でルート沿いのタイルを取得し、DEM1A → DEM5A →
    DEM10B の順に、タイルが揃いルート上の標高が欠損していない
    最初の種類を採用する。タイルはキャッシュディレクトリに保存する。
    """

    def __init__(
        self,
        cache_dir: Path,
        *,
        downloader: Downloader | None = None,
        max_tiles: int = DEFAULT_MAX_TILES,
        levels: tuple[TileLevel, ...] = LEVELS,
    ) -> None:
        self._cache_dir = cache_dir
        self._download = downloader or _download
        self._max_tiles = max_tiles
        self._levels = levels
        self.level: TileLevel | None = None
        self.tile_count = 0
        self._tiles: dict[tuple[int, int], np.ndarray] = {}

    @property
    def source_label(self) -> str:
        """採用したデータ種別の表示名。"""
        if self.level is None:
            return "未取得"
        return f"{self.level.label}（{self.level.name} z{self.level.zoom}）"

    def prepare(
        self,
        coordinates: list[tuple[float, float]],
        *,
        require_finite: bool = True,
    ) -> None:
        """ルート沿いのタイルを取得し、使うデータ種別を決める。

        require_finite=False では、座標上に標高の欠損があっても
        そのデータ種別を採用する（窪地判定では欠損セルを水の出口と
        して扱えるため）。
        """
        reasons: list[str] = []
        for level in self._levels:
            tiles = tiles_along_route(coordinates, level.zoom)
            if len(tiles) > self._max_tiles:
                reasons.append(
                    f"{level.name}: タイル数{len(tiles)}が上限"
                    f"{self._max_tiles}を超える"
                )
                continue
            loaded: dict[tuple[int, int], np.ndarray] = {}
            missing = False
            for tile_x, tile_y in sorted(tiles):
                array = self._load_tile(level, tile_x, tile_y)
                if array is None:
                    missing = True
                    break
                loaded[(tile_x, tile_y)] = array
            if missing:
                reasons.append(f"{level.name}: 整備範囲外のタイルがある")
                continue
            self.level = level
            self._tiles = loaded
            self.tile_count = len(loaded)
            if not require_finite or all(
                math.isfinite(self.get_elevation(lat, lon)) for lat, lon in coordinates
            ):
                return
            reasons.append(f"{level.name}: ルート上に標高の欠損がある")
            self.level = None
            self._tiles = {}
        raise RuntimeError(
            "国土地理院の標高タイルを取得できませんでした"
            f"（{'; '.join(reasons)}）。日本国内のルートか確認してください。"
        )

    def get_elevation(self, lat: float, lon: float) -> float:
        """緯度・経度から標高（m）を取得する。欠損はNaN。"""
        if self.level is None:
            raise RuntimeError("GSI DEM is not prepared.")
        tile_x, tile_y, pixel_x, pixel_y = tile_and_pixel(lat, lon, self.level.zoom)
        array = self._tiles.get((tile_x, tile_y))
        if array is None:
            array = self._load_tile(self.level, tile_x, tile_y)
            if array is None:
                return float("nan")
            self._tiles[(tile_x, tile_y)] = array
        return float(array[pixel_y, pixel_x])

    def _load_tile(
        self, level: TileLevel, tile_x: int, tile_y: int
    ) -> np.ndarray | None:
        """タイル1枚を取得・復号する。404（範囲外）は None。"""
        path = (
            self._cache_dir
            / "gsi"
            / level.name
            / str(level.zoom)
            / str(tile_x)
            / f"{tile_y}.png"
        )
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".part")
            try:
                self._download(tile_url(level, tile_x, tile_y), temporary)
            except urllib.error.HTTPError as error:
                temporary.unlink(missing_ok=True)
                if error.code == 404:
                    return None
                raise RuntimeError(
                    f"標高タイルの取得に失敗しました ({error.code}): "
                    f"{level.name} z{level.zoom} {tile_x}/{tile_y}"
                ) from error
            except (urllib.error.URLError, OSError) as error:
                temporary.unlink(missing_ok=True)
                raise RuntimeError(
                    "標高タイルの取得に失敗しました（ネットワークエラー）: "
                    f"{level.name} z{level.zoom} {tile_x}/{tile_y}: {error}"
                ) from error
            temporary.replace(path)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with rasterio.open(path) as dataset:
                rgb = dataset.read([1, 2, 3])
        return decode_tile(rgb)
