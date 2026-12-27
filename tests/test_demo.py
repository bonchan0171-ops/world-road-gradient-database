"""ゼロセットアップデモのテスト。"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
import rasterio

from wrgd.cli import main
from wrgd.demo import demo_route_coordinates, run_demo, write_demo_dem


def test_demo_route_is_deterministic() -> None:
    """合成ルートは毎回同じ座標を返す。"""
    first = demo_route_coordinates()
    second = demo_route_coordinates()

    assert first == second
    assert len(first) == 61


def test_write_demo_dem(tmp_path: Path) -> None:
    """合成DEMがGeoTIFFとして書き出される。"""
    dem_path = write_demo_dem(tmp_path / "demo_dem.tif")

    with rasterio.open(dem_path) as dataset:
        assert dataset.width == 240
        assert dataset.height == 280
        elevations = dataset.read(1)

    assert elevations.min() > 0
    assert elevations.max() > elevations.min()


def test_run_demo_writes_outputs(tmp_path: Path) -> None:
    """デモがPNG・GeoJSON・HTML地図を生成し、結果が決定的である。"""
    first = run_demo(tmp_path / "first")
    second = run_demo(tmp_path / "second")

    for result in (first, second):
        assert result.profile_path.is_file()
        assert result.profile_path.stat().st_size > 0
        assert result.geojson_path.is_file()
        assert result.map_path.is_file()
        assert "synthetic data" in result.map_path.read_text(encoding="utf-8")

    geojson = json.loads(first.geojson_path.read_text(encoding="utf-8"))
    assert len(geojson["features"]) == 60

    assert first.segment.elevations == second.segment.elevations
    assert first.segment.statistics() == second.segment.statistics()
    statistics = first.segment.statistics()
    assert statistics.distance > 0
    assert statistics.ascent > 0
    assert statistics.descent > 0
    assert statistics.max_gradient > 0


def test_cli_demo(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`wrgd demo` がレポートと出力先を表示する。"""
    output_dir = tmp_path / "demo"

    with patch(
        "sys.argv",
        ["wrgd", "demo", "--output-dir", str(output_dir)],
    ):
        main()

    output = capsys.readouterr().out
    assert "WRGD Demo (synthetic data)" in output
    assert "Road Analysis Report" in output
    assert "Distance" in output
    assert "Max Gradient" in output
    assert str(output_dir / "elevation_profile.png") in output
    assert (output_dir / "elevation_profile.png").is_file()
    assert (output_dir / "segments.geojson").is_file()
    assert (output_dir / "gradient_map.html").is_file()


def test_cli_help_lists_demo(capsys: pytest.CaptureFixture[str]) -> None:
    """単独の --help はサブコマンド一覧（demo含む）を表示する。"""
    with patch("sys.argv", ["wrgd", "--help"]):
        with pytest.raises(SystemExit) as excinfo:
            main()

    assert excinfo.value.code == 0
    output = capsys.readouterr().out
    assert "demo" in output
    assert "analyze" in output
