"""シェアカード（SVG）生成のテスト。"""

import math
from pathlib import Path

import pytest

from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import (
    VIEWER_URL,
    build_share_card_svg,
    write_share_card,
)


def _mountain_segment() -> RoadSegment:
    """つづら折りで登る合成ルート（峠とコーナーが検出される）。"""
    coordinates = []
    elevations = []
    for index in range(61):
        ratio = index / 60
        coordinates.append(
            (34.985 + 0.10 * ratio, 138.0 + 0.012 * math.sin(6.0 * math.pi * ratio))
        )
        elevations.append(400.0 + 380.0 * math.exp(-(((ratio - 0.5) / 0.2) ** 2)))
    distances = [300.0] * 60
    gradients = [
        (elevations[i + 1] - elevations[i]) / distances[i] * 100 for i in range(60)
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def test_share_card_contains_key_numbers() -> None:
    """カードに主要数値・バッジ・URLが含まれる。"""
    segment = _mountain_segment()
    svg = build_share_card_svg(segment, "テスト峠")

    assert svg.startswith("<svg")
    assert 'width="1200"' in svg
    assert 'height="630"' in svg
    assert "テスト峠" in svg
    assert "峠とコーナーの記録" in svg
    # 距離 18.0 km（300m × 60区間）
    assert "18.0 km" in svg
    assert "登った高さ" in svg
    assert "一番高い所" in svg
    assert "坂のキツさ 最大" in svg
    assert "コーナー" in svg
    assert "ヘアピン" in svg
    assert "級の峠を制覇！" in svg
    assert "WRGD" in svg
    assert VIEWER_URL in svg
    # 標高プロファイルの線が描かれている
    assert svg.count("<line") == 60


def test_share_card_escapes_title_and_truncates() -> None:
    """ルート名はエスケープされ、長すぎる場合は切り詰められる。"""
    segment = _mountain_segment()
    svg = build_share_card_svg(segment, "<script>" + "あ" * 40)
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg
    assert "…" in svg


def test_share_card_flat_route_has_no_badge() -> None:
    """平坦なルートでは峠バッジが付かない。"""
    coordinates = [(35.0 + 0.001 * i, 137.0) for i in range(11)]
    segment = RoadSegment(
        coordinates=coordinates,
        elevations=[100.0] * 11,
        distances=[111.0] * 10,
        gradients=[0.0] * 10,
    )
    svg = build_share_card_svg(segment, "平坦ルート")
    assert "制覇" not in svg
    assert "0 個" in svg  # コーナー・ヘアピンとも0


def test_share_card_requires_two_points() -> None:
    """点が1つだけではエラーになる。"""
    segment = RoadSegment(coordinates=[(35.0, 137.0)], elevations=[100.0])
    with pytest.raises(ValueError, match="at least 2 points"):
        build_share_card_svg(segment, "x")


def test_write_share_card(tmp_path: Path) -> None:
    """SVGファイルが書き出される（親ディレクトリも作られる）。"""
    path = write_share_card(_mountain_segment(), tmp_path / "sub" / "card.svg", "峠")
    assert path.is_file()
    assert path.read_text(encoding="utf-8").startswith("<svg")
