"""Tests for the SVG documents of the panorama."""

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, tzinfo
import math
from typing import Any
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from custom_components.ridgeline.const import ATTRIBUTION
from custom_components.ridgeline.ephemeris import (
    SUN_SEMI_DIAMETER_DEG,
    Crossing,
    DayCourse,
)
from custom_components.ridgeline.models import Frame, Position, Relief
from custom_components.ridgeline.render import (
    Scene,
    Style,
    moon_phase,
    render,
    screen_rotation,
    tilt_bearing,
)
import pytest
from syrupy.assertion import SnapshotAssertion

SVG = "{http://www.w3.org/2000/svg}"
PARIS = ZoneInfo("Europe/Paris")
SUMMER = date(2026, 6, 21)
# Default frame: azimuth 60 to 300, elevation -6 to 70, 2400 x 760 px.
FRAME = Frame()
RIDGE = 5.0
BODY = '<g class="l" fill="none"><path stroke-width="1" d="M0 700h2400"/></g>'
LIGHT = ".l{stroke:#44546A}.t{fill:#44546A}.m{fill:#78909C;stroke:#78909C}.h{stroke:#FFFFFF}"
DARK = ".l{stroke:#B0BEC5}.t{fill:#B0BEC5}.m{fill:#ECEFF1;stroke:#ECEFF1}.h{stroke:#1C1C1C}"
SMALL_RULES = "@media (max-width:900px){.lb{font-size:64.8px}.mk{scale:1.5}}"


def _level(_azimuth: float) -> float:
    """Return the angle of a level ridge."""
    return RIDGE


def _relief(frame: Frame = FRAME, ridge: Callable[[float], float] = _level) -> Relief:
    """Return a hand-built relief whose angle follows a function of the azimuth."""
    profile = tuple(ridge(index * frame.step_deg) for index in range(frame.rays))
    return Relief(
        profile=profile,
        ground=frame.ground(
            (azimuth, profile[index])
            for azimuth, index in zip(frame.azimuths, frame.ray_indices, strict=True)
        ),
        body=BODY,
        observer_altitude=502.0,
        site_ground=500.0,
        tiles=1,
        voids=0,
        silhouettes=1,
        details=0,
        duration=0.01,
    )


def _course(
    track: Iterable[Position] = (),
    hours: Iterable[Position] = (),
    crossings: Iterable[Crossing] = (),
) -> DayCourse:
    """Return a hand-built course whose hours are the noon of the solstice."""
    return DayCourse(
        day=SUMMER,
        track=tuple(track),
        hours=tuple(
            (datetime(2026, 6, 21, 12, tzinfo=PARIS), azimuth, elevation)
            for azimuth, elevation in hours
        ),
        crossings=tuple(crossings),
    )


def _crossing(
    hour: int, minute: int, rising: bool, azimuth: float = 120.0, elevation: float = 6.0
) -> Crossing:
    """Return a ridge crossing at a UTC time of the solstice."""
    return Crossing(
        moment=datetime(2026, 6, 21, hour, minute, tzinfo=UTC),
        rising=rising,
        azimuth=azimuth,
        elevation=elevation,
    )


def _parse(document: str) -> ET.Element:
    """Return the root element of a rendered document."""
    # The document is the output under test, built from trusted values only.
    return ET.fromstring(document)  # noqa: S314


def _draw(scene: Scene, frame: Frame = FRAME, style: Style | None = None) -> ET.Element:
    """Return the root element of the overlay of a scene over a level ridge."""
    return _parse(
        render(frame, _relief(frame), style or Style(), relief_layer=False, scene=scene)
    )


def _find(root: ET.Element, path: str) -> ET.Element:
    """Return the element at a path, which must exist."""
    assert (element := root.find(path.replace("/", f"/{SVG}"))) is not None
    return element


def test_document_safe() -> None:
    """Test that the document parses and holds no active or external content."""
    document = render(
        FRAME,
        _relief(),
        Style(),
        scene=Scene(
            sun=(150.0, 20.0),
            moon=(210.0, 30.0),
            course=_course(
                [(90.0, -6.0), (150.0, 20.0), (240.0, -6.0)],
                [(150.0, 20.0)],
                [_crossing(5, 42, True)],
            ),
            zone=PARIS,
        ),
    )
    root = _parse(document)
    assert root.tag == f"{SVG}svg"
    assert root.attrib == {"viewBox": "0 0 2400 760", "width": "2400", "height": "760"}
    assert document.count("<!--") == 1
    assert f"<!-- {ATTRIBUTION} -->" in document
    assert BODY in document
    tags = {element.tag.removeprefix(SVG) for element in root.iter()}
    assert {"style", "mask", "text"} <= tags
    assert not tags & {"script", "foreignObject", "image", "a", "iframe"}
    for element in root.iter():
        assert not any(name.lower().startswith("on") for name in element.attrib)
        assert all(
            value.startswith("#")
            for name, value in element.attrib.items()
            if name.endswith("href")
        )


def test_without_scene() -> None:
    """Test the relief layer alone: no mask, no overlay."""
    document = render(FRAME, _relief(), Style())
    assert BODY in document
    assert "<mask" not in document
    assert document.endswith(f"{SMALL_RULES}</style>{BODY}</svg>")


def test_without_relief_layer() -> None:
    """Test a sky overlay without the relief layer or anything to draw."""
    document = render(
        FRAME, _relief(), Style(), relief_layer=False, scene=Scene(sun=None)
    )
    assert BODY not in document
    assert "<mask" not in document
    assert document.endswith(f"{SMALL_RULES}</style></svg>")


@pytest.mark.parametrize(
    ("elevation", "fill", "opacity"),
    [
        (30.0, "#F9A825", "1"),
        (RIDGE - SUN_SEMI_DIAMETER_DEG + 0.01, "#F9A825", "1"),
        (RIDGE - SUN_SEMI_DIAMETER_DEG - 0.01, "#9E9E9E", "1"),
        (0.0, "#9E9E9E", "1"),
        (-SUN_SEMI_DIAMETER_DEG - 0.01, "#BDBDBD", "0.6"),
        (-11.9, "#BDBDBD", "0.6"),
    ],
)
def test_sun_colour(elevation: float, fill: str, opacity: str) -> None:
    """Test the colour of the sun from the visibility of its upper limb."""
    root = _draw(Scene(sun=(180.0, elevation)))
    sun = _find(root, "./g/g/path")
    assert (sun.get("fill"), sun.get("fill-opacity")) == (fill, opacity)
    assert _find(root, "./g").get("mask") == "url(#m)"


@pytest.mark.parametrize(("azimuth", "fill"), [(180.0, "#9E9E9E"), (120.0, "#F9A825")])
def test_sun_behind_peak(azimuth: float, fill: str) -> None:
    """Test that the colour follows the relief toward the sun."""
    root = _parse(
        render(
            FRAME,
            _relief(ridge=lambda azimuth: 20.0 if abs(azimuth - 180) < 10 else 2.0),
            Style(),
            scene=Scene(sun=(azimuth, 10.0)),
        )
    )
    assert _find(root, "./g/g/path").get("fill") == fill


def test_sun_placement() -> None:
    """Test the sun icon centred on its position and scaled to its size."""
    root = _draw(Scene(sun=(180.0, 30.0)))
    assert _find(root, "./g/g").attrib == {
        "class": "mk",
        "style": "transform-origin:1200px 400px",
    }
    assert _find(root, "./g/g/path").get("transform") == (
        "translate(1140 340) scale(5)"
    )


@pytest.mark.parametrize(
    "sun", [(30.0, 20.0), (180.0, -12.1), (180.0, 76.1)], ids=["side", "below", "above"]
)
def test_sun_outside(sun: Position) -> None:
    """Test that a sun wholly outside the frame leaves nothing to mask."""
    assert _draw(Scene(sun=sun)).find(f"./{SVG}g") is None


@pytest.mark.parametrize(
    ("sun", "moon", "fraction", "bearing"),
    [
        ((180.0, 10.0), (182.0, 10.0), 0.0, 270.0),
        ((180.0, 0.0), (90.0, 0.0), 0.5, 90.0),
        ((90.0, 0.0), (180.0, 0.0), 0.5, 270.0),
        ((270.0, -10.0), (90.0, 9.0), 1.0, 180.0),
        ((180.0, 40.0), (180.0, 10.0), 0.067, 0.0),
        ((180.0, -20.0), (180.0, 10.0), 0.067, 180.0),
    ],
    ids=["new", "first_quarter", "last_quarter", "full", "sun_above", "sun_below"],
)
def test_moon_phase(
    sun: Position, moon: Position, fraction: float, bearing: float
) -> None:
    """Test the illuminated fraction and the bright limb facing the sun."""
    computed_fraction, computed_bearing = moon_phase(sun, moon)
    assert computed_fraction == pytest.approx(fraction, abs=1e-3)
    assert (computed_bearing - bearing + 180) % 360 - 180 == pytest.approx(0, abs=0.2)


@pytest.mark.parametrize(
    ("sun", "lit", "rotation"),
    [
        ((91.0, 0.0), "M-40 0A40 40 0 0 1 40 0A40 40 0 0 0 -40 0Z", "90"),
        ((180.0, 0.0), "M-40 0A40 40 0 0 1 40 0A40 0 0 0 0 -40 0Z", "90"),
        ((210.0, 0.0), "M-40 0A40 40 0 0 1 40 0A40 20 0 0 1 -40 0Z", "90"),
        ((270.0, -1.0), "M-40 0A40 40 0 0 1 40 0A40 40 0 0 1 -40 0Z", "180"),
    ],
    ids=["new", "quarter", "gibbous", "full"],
)
def test_moon_drawing(sun: Position, lit: str, rotation: str) -> None:
    """Test the lit part of the moon and its rotation toward the sun."""
    moon = _find(_draw(Scene(sun=sun, moon=(90.0, 0.0))), "./g/g/g[@class='m']")
    assert moon.get("transform") == f"translate(300 700) rotate({rotation})"
    assert _find(moon, "./path").get("d") == lit
    assert _find(moon, "./circle").get("r") == "40"


@pytest.mark.parametrize(
    ("tilt", "bearing", "expected"),
    [(-30.0, 60.0, 60.0), (-30.0, 230.0, 240.0), (170.0, 0.0, 80.0)],
)
def test_tilt_bearing(tilt: float, bearing: float, expected: float) -> None:
    """Test that a tilt keeps the bright-limb side closer to the computed one."""
    assert tilt_bearing(tilt, bearing) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("tilt", "rotation"), [(None, "90"), (10.0, "98.7")], ids=["computed", "tilt"]
)
def test_moon_tilt_override(tilt: float | None, rotation: str) -> None:
    """Test that a tilt overrides the computed orientation of the moon.

    The bright limb then points 100 degrees from the zenith, turned toward
    the horizontal by the azimuth stretch at 30 degrees of elevation.
    """
    moon = _find(
        _draw(Scene(sun=(180.0, 0.0), moon=(90.0, 30.0), moon_tilt=tilt)),
        "./g/g/g[@class='m']",
    )
    assert moon.get("transform") == f"translate(300 400) rotate({rotation})"


@pytest.mark.parametrize(
    ("bearing", "elevation", "rotation"),
    [
        (45.0, 0.0, 45.0),
        (45.0, 60.0, 63.435),
        (0.0, 70.0, 0.0),
        (180.0, 30.0, 180.0),
        (270.0, 0.0, -90.0),
        (90.0, 90.0, 90.0),
    ],
)
def test_screen_rotation(bearing: float, elevation: float, rotation: float) -> None:
    """Test the bearing turned toward the horizontal by the azimuth stretch."""
    assert screen_rotation(bearing, elevation) == pytest.approx(rotation, abs=1e-3)


@pytest.mark.parametrize(
    "scene",
    [
        Scene(sun=None, moon=(90.0, 10.0)),
        Scene(sun=(180.0, 10.0), moon=(30.0, 10.0)),
        Scene(sun=(180.0, 10.0), moon=(90.0, -10.1)),
    ],
    ids=["without_sun", "side", "below"],
)
def test_moon_not_drawn(scene: Scene) -> None:
    """Test that the moon needs the sun and a place in the frame."""
    assert _draw(scene).find(f".//{SVG}g[@class='m']") is None


@pytest.mark.parametrize(
    ("frame", "track", "data"),
    [
        (
            Frame(azimuth_min=300.0, azimuth_max=60.0),
            [(330.0, 10.0), (350.0, 12.0), (10.0, 12.0), (30.0, 10.0)],
            "M300 600l200-20 200 0 200 20",
        ),
        (
            Frame(azimuth_min=0.0, azimuth_max=0.0),
            [(340.0, 10.0), (350.0, 10.0), (10.0, 10.0), (20.0, 10.0)],
            "M3400 600l100 0 100 0M0 600l100 0 100 0",
        ),
        (FRAME, [(30.0, 10.0), (50.0, 10.0)], None),
    ],
    ids=["north", "full_turn", "outside"],
)
def test_course_runs(frame: Frame, track: list[Position], data: str | None) -> None:
    """Test the dotted course across north, across the seam and outside."""
    course = _draw(Scene(sun=None, course=_course(track)), frame).find(
        f".//{SVG}path[@stroke-dasharray]"
    )
    assert (None if course is None else course.get("d")) == data


def test_hour_dots() -> None:
    """Test that only the hours inside the frame get a dot."""
    root = _draw(
        Scene(
            sun=None,
            course=_course(
                hours=[(100.0, 10.0), (30.0, 10.0), (100.0, -7.0), (200.0, 20.0)]
            ),
        )
    )
    assert _find(root, "./g/path").attrib == {
        "class": "l",
        "fill": "none",
        "stroke-width": "5",
        "stroke-linecap": "round",
        "stroke-opacity": ".7",
        "vector-effect": "non-scaling-stroke",
        "d": "M400 600h0M1400 500h0",
    }


@pytest.mark.parametrize(
    ("zone", "hour_24", "texts"),
    [
        (PARIS, True, ["↑ 07:42", "↓ 00:15"]),
        (PARIS, False, ["↑ 7:42 AM", "↓ 12:15 AM"]),
        (UTC, True, ["↑ 05:42", "↓ 22:15"]),
    ],
)
def test_labels_time(zone: tzinfo, hour_24: bool, texts: list[str]) -> None:
    """Test the ridge rise and set labels in local time, 24 h or 12 h, outside the mask.

    Behind a peak the sun crosses the ridge several times: only its first
    appearance and its last disappearance get a label, as the sensors.
    """
    masked, labels = _draw(
        Scene(
            sun=(180.0, 30.0),
            course=_course(
                crossings=[
                    _crossing(5, 42, True),
                    _crossing(10, 30, False, 170.0),
                    _crossing(11, 5, True, 172.0),
                    _crossing(22, 15, False, 250.0),
                ]
            ),
            zone=zone,
        ),
        style=Style(hour_24=hour_24),
    ).findall(f"./{SVG}g")
    assert masked.get("mask") == "url(#m)"
    assert masked.find(f".//{SVG}text") is None
    assert labels.get("class") == "t h lb"
    assert [text.text for text in labels] == texts


@pytest.mark.parametrize(
    ("azimuth", "elevation", "position"),
    [
        (120.0, 6.0, (None, "600", None, "604")),
        (61.0, 6.0, ("start", "0", "0.2em", "604")),
        (59.68, 6.0, ("start", "0", "0.2em", "604")),
        (299.0, 6.0, ("end", "2400", "-0.2em", "604")),
        (303.69, 6.0, ("end", "2400", "-0.2em", "604")),
        (120.0, 69.9, (None, "600", None, "64.8")),
        (120.0, -12.0, (None, "600", None, "760")),
        (52.0, 6.0, None),
        (30.0, 6.0, None),
    ],
    ids=[
        "middle",
        "left",
        "left_outside",
        "right",
        "right_outside",
        "top",
        "bottom",
        "far_left",
        "far",
    ],
)
def test_labels_in_frame(
    azimuth: float,
    elevation: float,
    position: tuple[str | None, str, str | None, str] | None,
) -> None:
    """Test that the labels stay whole inside the frame at the enlarged size.

    A label overflowing an edge is anchored on it with an inset, a crossing less than half
    a label outside the frame keeps its label there, and the top of the
    label stays in the frame; a crossing farther outside has none.
    """
    text = _draw(
        Scene(
            sun=None,
            course=_course(crossings=[_crossing(5, 42, True, azimuth, elevation)]),
        )
    ).find(f".//{SVG}text")
    assert (
        None
        if text is None
        else (text.get("text-anchor"), text.get("x"), text.get("dx"), text.get("y"))
    ) == position


@pytest.mark.parametrize(
    ("sun", "baseline"),
    [
        ((122.0, 8.0), "521.3"),
        ((122.0, 20.0), "401.3"),
        ((122.0, 0.0), "601.3"),
        ((122.0, 25.0), "604"),
        ((122.0, -5.0), "604"),
        ((143.0, 8.0), "604"),
    ],
    ids=["at_rise", "rising_past", "below", "above", "far_below", "aside"],
)
def test_label_avoids_sun(sun: Position, baseline: str) -> None:
    """Test that a label overlapping the sun icon rises above it.

    The boxes are those of the label and the icon enlarged on small renders,
    so the label clears the sun at both sizes; a sun aside, wholly above or
    wholly below the label leaves it in place.
    """
    text = _find(
        _draw(Scene(sun=sun, course=_course(crossings=[_crossing(5, 42, True)]))),
        "./g[@class='t h lb']/text",
    )
    assert (text.get("x"), text.get("y")) == ("600", baseline)


@pytest.mark.parametrize(
    ("scene", "centres"),
    [
        (Scene(sun=(359.0, 20.0)), ["3590px 500px", "-10px 500px"]),
        (Scene(sun=(180.0, 20.0)), ["1800px 500px"]),
        (
            Scene(sun=(180.0, 20.0), moon=(1.0, 30.0)),
            ["1800px 500px", "10px 400px", "3610px 400px"],
        ),
    ],
    ids=["sun_seam", "sun_middle", "moon_seam"],
)
def test_markers_across_seam(scene: Scene, centres: list[str]) -> None:
    """Test that a marker across the seam of a full turn is drawn on both edges."""
    assert [
        group.get("style", "").removeprefix("transform-origin:")
        for group in _draw(scene, Frame(azimuth_min=0.0, azimuth_max=0.0)).iterfind(
            f"./{SVG}g/{SVG}g[@class='mk']"
        )
    ] == centres


@pytest.mark.parametrize(
    ("style", "rules"),
    [
        (Style(), f"{LIGHT}@media (prefers-color-scheme:dark){{{DARK}}}"),
        (Style(color_scheme="light"), LIGHT),
        (Style(color_scheme="dark"), DARK),
        (
            Style(line_color=(1, 2, 255)),
            f"{LIGHT}@media (prefers-color-scheme:dark){{{DARK}}}".replace(
                "#44546A", "#0102ff"
            ).replace("#B0BEC5", "#0102ff"),
        ),
        (
            Style(color_scheme="dark", line_color=(255, 160, 0)),
            DARK.replace("#B0BEC5", "#ffa000"),
        ),
    ],
    ids=["auto", "light", "dark", "auto_line_color", "dark_line_color"],
)
def test_style_sheet(style: Style, rules: str) -> None:
    """Test the palettes of the colour schemes and the line colour."""
    assert _find(_parse(render(FRAME, _relief(), style)), "./style").text == (
        f"{rules}{SMALL_RULES}"
    )


@pytest.mark.parametrize(
    "options",
    [
        {"color_scheme": "neon"},
        {"line_color": (256, 0, 0)},
        {"line_color": (-1, 0, 0)},
        {"line_color": (1.5, 0, 0)},
        {"line_color": (1, 2)},
    ],
)
def test_style_invalid(options: dict[str, Any]) -> None:
    """Test that an unknown scheme or an invalid line colour is rejected."""
    with pytest.raises(ValueError):
        Style(**options)


def test_snapshot(snapshot: SnapshotAssertion) -> None:
    """Test a small complete document against its snapshot."""
    frame = Frame(
        azimuth_min=90.0,
        azimuth_max=270.0,
        elevation_min=-5.0,
        elevation_max=35.0,
        px_per_deg=2.0,
        step_deg=1.0,
    )
    track = [
        (azimuth, round(25 * math.cos(math.radians(azimuth - 180)) - 5, 2))
        for azimuth in range(60, 301, 15)
    ]
    assert (
        render(
            frame,
            _relief(frame, lambda azimuth: max(2.0, 12 - abs(azimuth - 180) / 3)),
            Style(line_color=(32, 64, 96), hour_24=False),
            scene=Scene(
                sun=(150.0, 15.0),
                moon=(230.0, 20.0),
                course=_course(
                    track,
                    track[3::3],
                    [
                        _crossing(4, 51, True, 108.0, 2.5),
                        _crossing(19, 9, False, 252.0, 2.5),
                    ],
                ),
                zone=PARIS,
            ),
        )
        == snapshot
    )
