"""地形図カード（陰影起伏図＋ルート）生成のテスト。"""

import math
from pathlib import Path

import numpy as np
import pytest

from wrgd.demo import demo_elevation, run_demo
from wrgd.road.segment import RoadSegment
from wrgd.visualization.terrain_card import (
    build_terrain_card_svg,
    contour_interval,
    hillshade_rgb,
    sample_terrain_grid,
    write_terrain_card,
)


def _segment() -> RoadSegment:
    coordinates = []
    elevations = []
    for index in range(41):
        ratio = index / 40
        coordinates.append(
            (34.985 + 0.10 * ratio, 138.0 + 0.012 * math.sin(6.0 * math.pi * ratio))
        )
        elevations.append(400.0 + 380.0 * math.exp(-(((ratio - 0.5) / 0.2) ** 2)))
    distances = [300.0] * 40
    gradients = [
        (elevations[i + 1] - elevations[i]) / distances[i] * 100 for i in range(40)
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def test_sample_grid_and_hillshade() -> None:
    """合成地形でグリッド取得と陰影起伏のRGB化ができる。"""
    grid = sample_terrain_grid(_segment().coordinates, demo_elevation, columns=60)
    assert grid.elevations.shape[1] == 60
    assert grid.width_m > 0 and grid.height_m > 0
    rgb = hillshade_rgb(grid)
    assert rgb.shape == (*grid.elevations.shape, 3)
    assert rgb.dtype == np.uint8
    # 陰影で明暗の差が付いている（単色ではない）。
    assert len(np.unique(rgb.reshape(-1, 3), axis=0)) > 20


def test_sample_grid_fills_missing_and_rejects_all_missing() -> None:
    """欠損セルは補完され、全欠損はエラーになる。"""
    calls = {"count": 0}

    def flaky(lat: float, lon: float) -> float:
        calls["count"] += 1
        if calls["count"] % 3 == 0:
            raise ValueError("outside")
        return 500.0 + lat

    grid = sample_terrain_grid(_segment().coordinates, flaky, columns=30)
    assert np.isfinite(grid.elevations).all()
    with pytest.raises(ValueError, match="標高を取得できません"):
        sample_terrain_grid(
            _segment().coordinates, lambda lat, lon: math.nan, columns=20
        )
    with pytest.raises(ValueError, match="at least 2 points"):
        sample_terrain_grid([(35.0, 138.0)], demo_elevation)


def test_contour_interval() -> None:
    assert contour_interval(np.array([[0.0, 40.0]])) == 5.0
    assert contour_interval(np.array([[0.0, 900.0]])) == 100.0
    assert contour_interval(np.array([[0.0, 9000.0]])) == 1000.0


def test_terrain_card_svg_contents() -> None:
    """SVGに地形画像・ルート・凡例・縮尺・出典が入る。"""
    svg = build_terrain_card_svg(
        _segment(), "テスト峠", demo_elevation, attribution="合成データ"
    )
    assert svg.startswith("<svg")
    assert "テスト峠" in svg
    assert "陰影起伏図にルートを重ねた地形図カード" in svg
    assert 'class="terrain-image"' in svg
    assert "data:image/png;base64," in svg
    assert svg.count('class="route-segment"') == 40
    assert 'class="north-arrow"' in svg
    assert 'class="scale-bar"' in svg
    assert "線の色＝坂のキツさ" in svg
    assert svg.count('class="legend-swatch"') == 4
    assert "等高線間隔" in svg
    assert "出典: 合成データ" in svg
    assert "中心 35." in svg
    assert "スタート" in svg and "ゴール" in svg


def test_terrain_card_hide_location() -> None:
    """場所を伏せるとタイトル・座標が入らない。"""
    svg = build_terrain_card_svg(
        _segment(),
        "秘密の峠",
        demo_elevation,
        attribution="合成データ",
        hide_location=True,
    )
    assert "秘密の峠" not in svg
    assert "中心" not in svg
    assert "場所を伏せています" in svg
    assert "地形図カード" in svg


def test_write_terrain_card_svg_and_png(tmp_path: Path) -> None:
    """SVG/PNGの両方を書き出せる。不正な拡張子はエラー。"""
    svg_path = write_terrain_card(
        _segment(), tmp_path / "sub" / "card.svg", "峠", demo_elevation
    )
    assert svg_path.read_text(encoding="utf-8").startswith("<svg")
    png_path = write_terrain_card(
        _segment(),
        tmp_path / "card.png",
        "峠",
        demo_elevation,
        attribution="合成データ",
        hide_location=True,
    )
    assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    with pytest.raises(ValueError, match=r"\.svg"):
        write_terrain_card(_segment(), tmp_path / "card.jpg", "峠", demo_elevation)


def test_demo_terrain_card(tmp_path: Path) -> None:
    """デモでも合成地形の地形図カードを出せる。"""
    terrain = tmp_path / "terrain.png"
    result = run_demo(tmp_path / "demo", terrain_card_path=terrain)
    assert result.terrain_card_path == terrain
    assert terrain.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_footer_two_lines_with_long_attribution() -> None:
    """長い出典URLでもフッターは2行に分かれ、同じ行で重ならない。"""
    svg = build_terrain_card_svg(
        _segment(),
        "テスト峠",
        demo_elevation,
        attribution=(
            "国土地理院（標高タイル） "
            "https://maps.gsi.go.jp/development/demtile.html"
        ),
    )
    assert svg.count('class="footer"') == 2
    assert 'y="596"' in svg and 'y="618"' in svg
    # URLはスキームを省いて短く表示する。
    assert "maps.gsi.go.jp/development/demtile.html" in svg
    assert "https://maps.gsi.go.jp" not in svg
    assert "WRGD bonchan0171-ops.github.io" in svg


def test_marker_label_merged_when_goal_is_highest() -> None:
    """ゴールが一番高い所と同じ地点ならラベルを1つにまとめる。"""
    coordinates = [(35.0 + 0.01 * i, 138.0 + 0.01 * i) for i in range(11)]
    elevations = [100.0 + 50.0 * i for i in range(11)]
    segment = RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=[1500.0] * 10,
        gradients=[3.3] * 10,
    )
    svg = build_terrain_card_svg(segment, "登り峠", demo_elevation)
    assert "ゴール・一番高い所 600 m" in svg
    assert svg.count('class="marker-label"') == 2


def test_marker_labels_close_to_points_without_text_overlap() -> None:
    """ラベルは点のすぐ脇に置き、文字同士は重ならない。"""
    from wrgd.visualization.terrain_card import _label_positions, _text_width

    markers = [(0, "スタート", "#2ca02c"), (1, "ゴール", "#d62728")]
    points = [(400.0, 300.0), (430.0, 300.0)]
    positions = _label_positions(markers, points)
    # 1つ目は点のすぐ右上（x+10, y-6）。
    assert positions[0] == (410.0, 294.0)
    # 2つ目は文字同士が重ならない位置に逃がす。
    boxes = [
        (x, y - 21, x + _text_width(label, 21.0), y + 6)
        for (_, label, _), (x, y) in zip(markers, positions)
    ]
    overlap_x = min(boxes[0][2], boxes[1][2]) - max(boxes[0][0], boxes[1][0])
    overlap_y = min(boxes[0][3], boxes[1][3]) - max(boxes[0][1], boxes[1][1])
    assert overlap_x <= 0 or overlap_y <= 0
