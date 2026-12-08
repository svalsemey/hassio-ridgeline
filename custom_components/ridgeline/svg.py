"""SVG text helpers shared by the relief and the overlay.

Coordinates are written rounded to 0.1 px with the shortest text, and
polylines as relative path data, which divides the size of a drawing by four
or five compared with absolute polylines.
"""

from collections.abc import Sequence
from itertools import pairwise
import math

# A point of the picture, in px from the top left corner.
type Point = tuple[float, float]


def num(value: float) -> str:
    """Return the shortest text of a value rounded to 0.1, without a negative zero.

    Fixed-point notation keeps the tenth whatever the magnitude, where the
    general format would switch to six significant digits or an exponent.
    """
    text = f"{round(value, 1) + 0:.1f}".removesuffix(".0")
    return text.replace("0.", ".", 1) if text.startswith(("0.", "-0.")) else text


def path_data(points: Sequence[Point]) -> str:
    """Return the relative path data of a polyline (at least one point)."""
    return (
        f"M{num(points[0][0])} {num(points[0][1])}"
        + (
            "l"
            + " ".join(
                f"{num(x2 - x1)} {num(y2 - y1)}"
                for (x1, y1), (x2, y2) in pairwise(points)
            )
            if len(points) > 1
            else ""
        )
    ).replace(" -", "-")


def clip_segment(
    origin: Point, delta: Point, low: Point, high: Point
) -> tuple[float, float] | None:
    """Return the parameter range of origin + t delta inside a box (Liang-Barsky).

    t runs over [0, 1]; None means the segment misses the box.
    """
    start, end = 0.0, 1.0
    for point, step, lower, upper in zip(origin, delta, low, high, strict=True):
        if not step:
            if not lower <= point <= upper:
                return None
            continue
        first, second = (lower - point) / step, (upper - point) / step
        start, end = max(start, min(first, second)), min(end, max(first, second))
    return (start, end) if start < end else None


def simplify(points: Sequence[Point], tolerance: float) -> list[Point]:
    """Return a polyline simplified within a tolerance in px (Ramer-Douglas-Peucker).

    Between two coinciding points, such as the ends of a closed loop, the
    distance is measured to that point instead of a line through them.
    """
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x1, y1), (x2, y2) = points[first], points[last]
        length = math.hypot(x2 - x1, y2 - y1)
        distance, index = max(
            (
                (
                    abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length
                    if length
                    else math.hypot(x - x1, y - y1),
                    index,
                )
                for index, (x, y) in enumerate(points[first + 1 : last], first + 1)
            ),
            default=(0.0, first),
        )
        if distance > tolerance:
            keep[index] = True
            stack += [(first, index), (index, last)]
    return [point for point, kept in zip(points, keep, strict=True) if kept]
