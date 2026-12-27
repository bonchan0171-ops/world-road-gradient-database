"""DEM自動取得のテスト（ネットワーク不要）。"""

import urllib.error
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_bounds

from wrgd.io.dem_fetch import (
    bounds_for_coordinates,
    fetch_dem,
    tile_name,
    tile_url,
    tiles_for_bounds,
)


def test_tile_name_and_url() -> None:
    assert tile_name(35, 137) == "Copernicus_DSM_COG_10_N35_00_E137_00_DEM"
    assert tile_name(-33, -70) == "Copernicus_DSM_COG_10_S33_00_W070_00_DEM"
    assert tile_url(tile_name(35, 137)) == (
        "https://copernicus-dem-30m.s3.amazonaws.com/"
        "Copernicus_DSM_COG_10_N35_00_E137_00_DEM/"
        "Copernicus_DSM_COG_10_N35_00_E137_00_DEM.tif"
    )


def test_tiles_for_bounds() -> None:
    assert tiles_for_bounds((137.1, 35.1, 137.9, 35.9)) == [
        "Copernicus_DSM_COG_10_N35_00_E137_00_DEM"
    ]
    assert len(tiles_for_bounds((136.9, 34.9, 137.1, 35.1))) == 4


def test_bounds_for_coordinates() -> None:
    bounds = bounds_for_coordinates([(35.0, 137.0), (35.1, 137.2)])
    assert bounds == pytest.approx((136.99, 34.99, 137.21, 35.11))


def write_fake_tile(url: str, destination: Path) -> None:
    """タイル名から範囲を復元して小さなGeoTIFFを書くモック。"""
    name = url.rsplit("/", 2)[-2]
    lat_part, lon_part = name.split("_")[4], name.split("_")[6]
    lat = int(lat_part[1:]) * (1 if lat_part[0] == "N" else -1)
    lon = int(lon_part[1:]) * (1 if lon_part[0] == "E" else -1)
    data = np.full((10, 10), 100.0, dtype=np.float32)
    profile = {
        "driver": "GTiff",
        "width": 10,
        "height": 10,
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": from_bounds(lon, lat, lon + 1, lat + 1, 10, 10),
    }
    with rasterio.open(destination, "w", **profile) as dataset:
        dataset.write(data, 1)


def test_fetch_dem_downloads_and_caches(tmp_path: Path) -> None:
    calls: list[str] = []

    def downloader(url: str, destination: Path) -> None:
        calls.append(url)
        write_fake_tile(url, destination)

    bounds = (137.1, 35.1, 137.2, 35.2)
    result = fetch_dem(bounds, tmp_path, downloader=downloader)
    assert result.exists()
    assert len(calls) == 1
    with rasterio.open(result) as dataset:
        assert dataset.read(1).max() == pytest.approx(100.0)

    # 2回目はキャッシュを使いダウンロードしない。
    again = fetch_dem(bounds, tmp_path, downloader=downloader)
    assert again == result
    assert len(calls) == 1


def test_fetch_dem_skips_missing_ocean_tile(tmp_path: Path) -> None:
    def downloader(url: str, destination: Path) -> None:
        if "E138" in url:
            raise urllib.error.HTTPError(url, 404, "not found", None, None)
        write_fake_tile(url, destination)

    result = fetch_dem((137.9, 35.1, 138.1, 35.2), tmp_path, downloader=downloader)
    assert result.exists()


def test_fetch_dem_all_missing_raises(tmp_path: Path) -> None:
    def downloader(url: str, destination: Path) -> None:
        raise urllib.error.HTTPError(url, 404, "not found", None, None)

    with pytest.raises(RuntimeError, match="No Copernicus DEM tiles"):
        fetch_dem((137.1, 35.1, 137.2, 35.2), tmp_path, downloader=downloader)


def test_fetch_dem_network_error_raises(tmp_path: Path) -> None:
    def downloader(url: str, destination: Path) -> None:
        raise urllib.error.URLError("offline")

    with pytest.raises(RuntimeError, match="network error"):
        fetch_dem((137.1, 35.1, 137.2, 35.2), tmp_path, downloader=downloader)
