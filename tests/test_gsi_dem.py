"""国土地理院の標高タイル対応のテスト（ネットワークはモック）。"""

from __future__ import annotations

import math
import urllib.error
from pathlib import Path

import numpy as np
import pytest
import rasterio

from wrgd.io.gsi_dem import (
    GSIDEMLoader,
    decode_rgb,
    decode_tile,
    tile_and_pixel,
    tiles_along_route,
)

# 東京駅付近。
TOKYO = [(35.6812, 139.7671), (35.6822, 139.7681)]


def encode(elevation: float) -> tuple[int, int, int]:
    value = round(elevation * 100)
    if value < 0:
        value += 1 << 24
    return (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF


def write_tile(path: Path, elevation: float | None) -> None:
    rgb = (128, 0, 0) if elevation is None else encode(elevation)
    array = np.zeros((3, 256, 256), dtype=np.uint8)
    for band, value in enumerate(rgb):
        array[band] = value
    with rasterio.open(
        path, "w", driver="PNG", width=256, height=256, count=3, dtype="uint8"
    ) as dataset:
        dataset.write(array)


def test_decode_rgb_positive_negative_and_nodata() -> None:
    assert decode_rgb(*encode(123.45)) == pytest.approx(123.45)
    assert decode_rgb(*encode(-12.34)) == pytest.approx(-12.34)
    assert decode_rgb(0, 0, 0) == 0.0
    assert decode_rgb(128, 0, 0) is None


def test_decode_tile_array() -> None:
    rgb = np.zeros((3, 2, 2), dtype=np.uint8)
    rgb[:, 0, 0] = encode(10.0)
    rgb[:, 0, 1] = encode(-5.0)
    rgb[:, 1, 0] = (128, 0, 0)
    elevations = decode_tile(rgb)
    assert elevations[0, 0] == pytest.approx(10.0)
    assert elevations[0, 1] == pytest.approx(-5.0)
    assert math.isnan(elevations[1, 0])


def test_tile_and_pixel_known_location() -> None:
    # 東京駅付近のz17タイル（実データで確認済み）。
    tile_x, tile_y, pixel_x, pixel_y = tile_and_pixel(35.6812, 139.7671, 17)
    assert (tile_x, tile_y) == (116423, 51613)
    assert 0 <= pixel_x < 256
    assert 0 <= pixel_y < 256


def test_tiles_along_route_covers_long_segment() -> None:
    tiles = tiles_along_route([(35.0, 139.0), (35.0, 139.1)], 17)
    # 約9kmの区間は複数タイルにまたがる。
    assert len(tiles) > 10


def make_loader(tmp_path: Path, available: dict[str, float | None]) -> GSIDEMLoader:
    def downloader(url: str, destination: Path) -> None:
        for name, elevation in available.items():
            if f"/{name}/" in url:
                write_tile(destination, elevation)
                return
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)

    return GSIDEMLoader(tmp_path, downloader=downloader)


def test_prepare_prefers_dem1a(tmp_path: Path) -> None:
    loader = make_loader(tmp_path, {"dem1a_png": 42.0, "dem_png": 10.0})
    loader.prepare(TOKYO)
    assert loader.level is not None
    assert loader.level.name == "dem1a_png"
    assert loader.get_elevation(*TOKYO[0]) == pytest.approx(42.0)


def test_prepare_falls_back_when_dem1a_missing(tmp_path: Path) -> None:
    loader = make_loader(tmp_path, {"dem5a_png": 20.0, "dem_png": 10.0})
    loader.prepare(TOKYO)
    assert loader.level is not None
    assert loader.level.name == "dem5a_png"
    assert loader.get_elevation(*TOKYO[0]) == pytest.approx(20.0)


def test_prepare_falls_back_on_nodata(tmp_path: Path) -> None:
    loader = make_loader(
        tmp_path, {"dem1a_png": None, "dem5a_png": None, "dem_png": 7.5}
    )
    loader.prepare(TOKYO)
    assert loader.level is not None
    assert loader.level.name == "dem_png"
    assert loader.get_elevation(*TOKYO[0]) == pytest.approx(7.5)


def test_prepare_raises_when_no_tiles(tmp_path: Path) -> None:
    loader = make_loader(tmp_path, {})
    with pytest.raises(RuntimeError, match="標高タイル"):
        loader.prepare(TOKYO)


def test_prepare_skips_level_over_tile_cap(tmp_path: Path) -> None:
    def downloader(url: str, destination: Path) -> None:
        write_tile(destination, 30.0)

    loader = GSIDEMLoader(tmp_path, downloader=downloader, max_tiles=4)
    # 長いルートではz17が上限を超え、粗いデータが採用される。
    loader.prepare([(35.0, 139.0), (35.0, 139.02)])
    assert loader.level is not None
    assert loader.level.name != "dem1a_png"


def test_tiles_are_cached(tmp_path: Path) -> None:
    calls: list[str] = []

    def downloader(url: str, destination: Path) -> None:
        calls.append(url)
        write_tile(destination, 42.0)

    GSIDEMLoader(tmp_path, downloader=downloader).prepare(TOKYO)
    first = len(calls)
    GSIDEMLoader(tmp_path, downloader=downloader).prepare(TOKYO)
    assert len(calls) == first
