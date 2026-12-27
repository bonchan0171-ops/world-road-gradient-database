"""Copernicus DEM GLO-30 タイルの自動取得。

データ出典: Copernicus DEM GLO-30（© DLR e.V. 2010-2014 and
© Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS
by the European Union and ESA）。公開S3バケット
``copernicus-dem-30m``（Registry of Open Data on AWS、認証不要）から
1度×1度タイルを取得する。ライセンスは Copernicus WorldDEM-30 の
利用ライセンス（無償・全世界）に従う。
参考: https://registry.opendata.aws/copernicus-dem/
DOI: https://doi.org/10.5270/ESA-c5d3d65
"""

from __future__ import annotations

import hashlib
import math
import shutil
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

import rasterio
from rasterio.merge import merge

BASE_URL = "https://copernicus-dem-30m.s3.amazonaws.com"

# (西, 南, 東, 北) の緯度経度範囲。
Bounds = tuple[float, float, float, float]

Downloader = Callable[[str, Path], None]


def tile_name(latitude_floor: int, longitude_floor: int) -> str:
    """南西角の整数度からタイル名を返す。"""
    lat_part = f"{'N' if latitude_floor >= 0 else 'S'}{abs(latitude_floor):02d}_00"
    lon_part = f"{'E' if longitude_floor >= 0 else 'W'}{abs(longitude_floor):03d}_00"
    return f"Copernicus_DSM_COG_10_{lat_part}_{lon_part}_DEM"


def tile_url(name: str) -> str:
    """タイル名からダウンロードURLを返す。"""
    return f"{BASE_URL}/{name}/{name}.tif"


def tiles_for_bounds(bounds: Bounds) -> list[str]:
    """範囲を覆うタイル名の一覧を返す。"""
    west, south, east, north = bounds
    names = []
    for lat in range(math.floor(south), math.floor(north) + 1):
        for lon in range(math.floor(west), math.floor(east) + 1):
            names.append(tile_name(lat, lon))
    return names


def bounds_for_coordinates(
    coordinates: list[tuple[float, float]],
    margin_degrees: float = 0.01,
) -> Bounds:
    """(緯度, 経度) 列を覆う範囲（余白付き）を返す。"""
    latitudes = [lat for lat, _ in coordinates]
    longitudes = [lon for _, lon in coordinates]
    return (
        min(longitudes) - margin_degrees,
        min(latitudes) - margin_degrees,
        max(longitudes) + margin_degrees,
        max(latitudes) + margin_degrees,
    )


def _download(url: str, destination: Path) -> None:
    """URLをファイルへダウンロードする（標準ライブラリのみ）。"""
    request = urllib.request.Request(url, headers={"User-Agent": "wrgd"})
    with urllib.request.urlopen(request) as response:
        with destination.open("wb") as file:
            shutil.copyfileobj(response, file)


def fetch_dem(
    bounds: Bounds,
    cache_dir: Path,
    *,
    downloader: Downloader | None = None,
) -> Path:
    """範囲を覆うDEMを取得し、切り出したGeoTIFFのパスを返す。

    タイルと切り出し結果は ``cache_dir`` に保存され再利用される。
    海洋などタイルが存在しない場所はスキップし、全タイルが
    取得できない場合は RuntimeError を送出する。
    """
    download = downloader or _download
    cache_dir.mkdir(parents=True, exist_ok=True)

    digest = hashlib.sha256(
        ",".join(f"{value:.5f}" for value in bounds).encode()
    ).hexdigest()[:16]
    merged_path = cache_dir / f"dem_{digest}.tif"
    if merged_path.exists():
        return merged_path

    tile_paths: list[Path] = []
    for name in tiles_for_bounds(bounds):
        tile_path = cache_dir / f"{name}.tif"
        if not tile_path.exists():
            temporary = tile_path.with_suffix(".part")
            try:
                download(tile_url(name), temporary)
            except urllib.error.HTTPError as error:
                temporary.unlink(missing_ok=True)
                if error.code == 404:
                    # 海洋などタイルが無い場所はスキップする。
                    continue
                raise RuntimeError(
                    f"DEM tile download failed ({error.code}): {name}"
                ) from error
            except (urllib.error.URLError, OSError) as error:
                temporary.unlink(missing_ok=True)
                raise RuntimeError(
                    f"DEM tile download failed (network error): {name}: {error}"
                ) from error
            temporary.replace(tile_path)
        tile_paths.append(tile_path)

    if not tile_paths:
        raise RuntimeError(
            "No Copernicus DEM tiles found for this area "
            "(ocean or unsupported region?)."
        )

    datasets = [rasterio.open(path) for path in tile_paths]
    try:
        mosaic, transform = merge(datasets, bounds=bounds)
        profile = datasets[0].profile.copy()
    finally:
        for dataset in datasets:
            dataset.close()

    profile.update(
        height=mosaic.shape[1],
        width=mosaic.shape[2],
        transform=transform,
        count=1,
    )
    with rasterio.open(merged_path, "w", **profile) as destination:
        destination.write(mosaic[0], 1)
    return merged_path
