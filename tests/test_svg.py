"""Tests for the SVG text helpers."""

from custom_components.ridgeline.svg import (
    Point,
    clip_segment,
    num,
    path_data,
    simplify,
)
import pytest


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (12.0, "12"),
        (100, "100"),
        (1.26, "1.3"),
        (-3.14, "-3.1"),
        (0.5, ".5"),
        (-0.5, "-.5"),
        (0.04, "0"),
        (-0.04, "0"),
        (-0.0, "0"),
        (-2400.04, "-2400"),
        (123456.78, "123456.8"),
        (1e6, "1000000"),
    ],
)
def test_num(value: float, text: str) -> None:
    """Test that values are written rounded to 0.1 with the shortest text."""
    assert num(value) == text


@pytest.mark.parametrize(
    ("points", "data"),
    [
        ([(1.0, 2.0)], "M1 2"),
        ([(0.0, 0.0), (1.5, 2.0), (1.5, 2.0)], "M0 0l1.5 2 0 0"),
        ([(10.0, 5.0), (5.0, 2.0), (5.5, -1.0)], "M10 5l-5-3 .5-3"),
        ([(-0.5, 760.0), (2399.96, 760.0)], "M-.5 760l2400.5 0"),
    ],
)
def test_path_data(points: list[Point], data: str) -> None:
    """Test the relative path data of polylines."""
    assert path_data(points) == data


@pytest.mark.parametrize(
    ("origin", "delta", "expected"),
    [
        ((1.0, 1.0), (2.0, 2.0), (0.0, 1.0)),
        ((-2.0, 5.0), (4.0, 0.0), (0.5, 1.0)),
        ((5.0, 5.0), (10.0, 10.0), (0.0, 0.5)),
        ((5.0, 12.0), (0.0, -4.0), (0.5, 1.0)),
        ((-5.0, 5.0), (2.0, 0.0), None),
        ((5.0, 15.0), (1.0, 0.0), None),
        ((-5.0, 5.0), (5.0, 5.0), None),
    ],
)
def test_clip_segment(
    origin: Point, delta: Point, expected: tuple[float, float] | None
) -> None:
    """Test the clipping of segments against the box (0, 0)-(10, 10)."""
    assert clip_segment(origin, delta, (0.0, 0.0), (10.0, 10.0)) == expected


@pytest.mark.parametrize(
    ("points", "tolerance", "expected"),
    [
        ([], 1.0, []),
        ([(0.0, 0.0), (5.0, 5.0)], 1.0, [(0.0, 0.0), (5.0, 5.0)]),
        (
            [(0.0, 0.0), (1.0, 0.1), (2.0, -0.1), (3.0, 0.0)],
            0.5,
            [(0.0, 0.0), (3.0, 0.0)],
        ),
        (
            [(0.0, 0.0), (1.0, 2.0), (2.0, 0.1), (3.0, 0.0)],
            0.5,
            [(0.0, 0.0), (1.0, 2.0), (2.0, 0.1), (3.0, 0.0)],
        ),
        (
            [(0.0, 0.0), (1.0, 0.0), (2.0, 3.0), (3.0, 0.0), (4.0, 0.0)],
            0.5,
            [(0.0, 0.0), (1.0, 0.0), (2.0, 3.0), (3.0, 0.0), (4.0, 0.0)],
        ),
        ([(0.0, 0.0), (0.2, 0.0), (0.0, 0.0)], 1.0, [(0.0, 0.0), (0.0, 0.0)]),
        (
            [(0.0, 0.0), (2.0, 0.0), (0.0, 0.0)],
            1.0,
            [(0.0, 0.0), (2.0, 0.0), (0.0, 0.0)],
        ),
    ],
)
def test_simplify(points: list[Point], tolerance: float, expected: list[Point]) -> None:
    """Test the Ramer-Douglas-Peucker simplification."""
    assert simplify(points, tolerance) == expected
