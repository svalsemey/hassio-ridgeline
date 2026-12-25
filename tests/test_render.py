"""Tests for the SVG documents of the panorama."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo
import itertools
import math
import re
from typing import Any
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from custom_components.ridgeline.const import ATTRIBUTION, ColorChoice, ColorScheme
from custom_components.ridgeline.ephemeris import (
    SUN_SEMI_DIAMETER_DEG,
    Crossing,
    DayCourse,
)
from custom_components.ridgeline.models import Frame, Position, Relief
from custom_components.ridgeline.render import (
    Marker,
    Scene,
    Style,
    marker,
    moon_phase,
    phase_image_tilt,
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
LIGHT = (
    ".l{stroke:#44546A}.c{stroke:#5E5E5E}.t{fill:#5E5E5E}"
    ".m{fill:#78909C;stroke:#78909C}"
)
DARK = (
    ".l{stroke:#B0BEC5}.c{stroke:#9B9B9B}.t{fill:#9B9B9B}"
    ".m{fill:#ECEFF1;stroke:#ECEFF1}"
)
# Stroke rule of the relief at the default weight level, and markers rule.
WIDTH_RULE = ".l>path{stroke-width:calc(var(--w)*0.579px)}"
SMALL_RULES = "@media (max-width:900px){.mk{scale:1.5}}"
# Media query of a label band: its bound, its font size and its other rules.
BAND = re.compile(
    r"@media \(max-width:([\d.]+)px\)\{\.lb\{font-size:([\d.]+)px\}([^@]*)\}"
)

# Rule of an arrow or of a time, and its declarations: move, stretch, anchor.
RULE = re.compile(r"\.(ar|tm)(\d)\{([^}]*)\}")
MOVE = re.compile(r"translate:([-\d.]+)px ([-\d.]+)px")
STRETCH = re.compile(r"--s:([-\d.]+)px")
ANCHOR = re.compile(r"text-anchor:(\w+)")
ORIGIN = re.compile(r"translate\(([-\d.]+) ([-\d.]+)\)")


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


def _labels(scene: Scene, style: Style | None = None) -> ET.Element | None:
    """Return the group of the ridge labels of a scene over a level ridge, if any."""
    return _draw(scene, style=style).find(f"./{SVG}g[@class='t lb']")


def _rules(labels: ET.Element) -> dict[str, str]:
    """Return the rules of the label bands that move a label, by bound."""
    return {
        bound: rules
        for bound, _, rules in BAND.findall(_find(labels, "./style").text or "")
        if rules
    }


@dataclass(frozen=True, slots=True, kw_only=True)
class _Place:
    """Place of a drawn label in a band, in px, its time from left to right.

    foot is the point its arrow stands on, base the one its time stands on.
    """

    em: float
    arrow_x: float
    foot: float
    base: float
    left: float
    right: float


def _arrow(labels: ET.Element, index: int) -> ET.Element:
    """Return the arrow of a label."""
    return _find(labels, f"./g[@class='ar{index}']")


def _place(
    labels: ET.Element, index: int, em: float, rules: dict[tuple[str, str], str]
) -> _Place:
    """Return the place of a label moved by the rules in force in a band."""
    arrow, time = (rules[name, str(index)] for name in ("ar", "tm"))
    text = _find(labels, f"./text[@class='tm{index}']")
    assert (origin := ORIGIN.fullmatch(_arrow(labels, index).get("transform", "")))
    (arrow_x, foot), (time_x, base) = (
        (
            float(x) + float(move[1] if (move := MOVE.search(rule)) else 0),
            float(y) + float(move[2] if move else 0),
        )
        for x, y, rule in (
            (*origin.groups(), arrow),
            (text.get("x", ""), text.get("y", ""), time),
        )
    )
    assert (stretch := STRETCH.search(arrow)) is not None
    assert foot - base == pytest.approx(float(stretch[1]), abs=0.2)
    width = len(text.text or "") * 0.6 * em
    left = (
        time_x
        - width
        * {"start": 0, "middle": 0.5, "end": 1}[
            anchor[1]
            if (anchor := ANCHOR.search(time))
            else text.get("text-anchor", "")
        ]
    )
    return _Place(
        em=em, arrow_x=arrow_x, foot=foot, base=base, left=left, right=left + width
    )


def _places(labels: ET.Element) -> Iterator[list[_Place]]:
    """Yield the places of the labels in each band, the widest one first.

    The rules cascade: a declaration stays in force until a narrower band
    declares it again.
    """
    sheet = _find(labels, "./style").text or ""
    texts = labels.findall(f"./{SVG}text")
    rules = {
        (name, str(index)): "" for name in ("ar", "tm") for index in range(len(texts))
    }
    for size, moved in (
        (labels.get("font-size", ""), sheet.partition("@media")[0]),
        *((size, moved) for _, size, moved in BAND.findall(sheet)),
    ):
        for name, index, changed in RULE.findall(moved):
            # The first match is the one read: the latest declarations lead.
            rules[name, index] = f"{changed};{rules[name, index]}"
        yield [_place(labels, index, float(size), rules) for index in range(len(texts))]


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
    ("elevation", "color", "opacity"),
    [
        (30.0, "#F9A825", "1"),
        (RIDGE - SUN_SEMI_DIAMETER_DEG + 0.01, "#F9A825", "1"),
        (RIDGE - SUN_SEMI_DIAMETER_DEG - 0.01, "#9E9E9E", "1"),
        (0.0, "#9E9E9E", "1"),
        (-SUN_SEMI_DIAMETER_DEG - 0.01, "#BDBDBD", "0.6"),
        (-8.4, "#BDBDBD", "0.6"),
    ],
)
def test_sun_colour(elevation: float, color: str, opacity: str) -> None:
    """Test the colour of the sun from its upper limb.

    Only the sun below the horizon fades.
    """
    root = _draw(Scene(sun=(180.0, elevation)))
    sun = _find(root, "./g/g/circle")
    assert (sun.get("fill"), sun.get("fill-opacity")) == (color, opacity)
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
    assert _find(root, "./g/g/circle").get("fill") == fill


def test_sun_drawing() -> None:
    """Test the disc of the sun, centred on its position.

    Its radius is half the default diameter of 5 degrees.
    """
    sun = _find(_draw(Scene(sun=(180.0, 30.0))), "./g/g")
    assert sun.attrib == {"class": "mk", "style": "transform-origin:1200px 400px"}
    assert [(child.tag, child.attrib) for child in sun] == [
        (
            f"{SVG}circle",
            {
                "cx": "1200",
                "cy": "400",
                "r": "25",
                "fill": "#F9A825",
                "fill-opacity": "1",
            },
        )
    ]


@pytest.mark.parametrize(
    ("body_size", "radius"), [(2.5, "12.5"), (7.5, "37.5"), (10.0, "50")]
)
def test_body_size(body_size: float, radius: str) -> None:
    """Test the sun and the moon drawn at the size option, a diameter in degrees."""
    root = _draw(
        Scene(sun=(180.0, 30.0), moon=(90.0, 0.0)), style=Style(body_size=body_size)
    )
    moon = _find(root, "./g/g/g[@class='m']")
    assert _find(root, "./g/g/circle").get("r") == radius
    assert _find(moon, "./circle").get("r") == radius
    assert (
        _find(moon, "./path")
        .get("d", "")
        .startswith(f"M-{radius} 0A{radius} {radius} 0 0 1 {radius} 0")
    )


@pytest.mark.parametrize(
    "sun", [(30.0, 20.0), (180.0, -8.6), (180.0, 72.6)], ids=["side", "below", "above"]
)
def test_sun_outside(sun: Position) -> None:
    """Test that a sun wholly outside the frame leaves nothing to mask."""
    assert _draw(Scene(sun=sun)).find(f"./{SVG}g") is None


@pytest.mark.parametrize(("body_size", "drawn"), [(5.0, False), (10.0, True)])
def test_body_size_reach(body_size: float, drawn: bool) -> None:
    """Test that a larger sun below the frame reaches into it."""
    assert (
        _draw(Scene(sun=(180.0, -10.0)), style=Style(body_size=body_size)).find(
            f"./{SVG}g"
        )
        is not None
    ) is drawn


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
        ((91.0, 0.0), "M-25 0A25 25 0 0 1 25 0A25 25 0 0 0 -25 0Z", "90"),
        ((180.0, 0.0), "M-25 0A25 25 0 0 1 25 0A25 0 0 0 0 -25 0Z", "90"),
        ((210.0, 0.0), "M-25 0A25 25 0 0 1 25 0A25 12.5 0 0 1 -25 0Z", "90"),
        ((270.0, -1.0), "M-25 0A25 25 0 0 1 25 0A25 25 0 0 1 -25 0Z", "180"),
    ],
    ids=["new", "quarter", "gibbous", "full"],
)
def test_moon_drawing(sun: Position, lit: str, rotation: str) -> None:
    """Test the lit part of the moon and its rotation toward the sun."""
    moon = _find(_draw(Scene(sun=sun, moon=(90.0, 0.0))), "./g/g/g[@class='m']")
    assert moon.get("transform") == f"translate(300 700) rotate({rotation})"
    assert _find(moon, "./path").get("d") == lit
    assert _find(moon, "./circle").get("r") == "25"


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
    ("style", "sun", "moon"),
    [
        (Style(show_sun=False), False, True),
        (Style(show_moon=False), True, False),
        (Style(show_sun=False, show_moon=False), False, False),
    ],
    ids=["moon_only", "sun_only", "neither"],
)
def test_bodies_shown(style: Style, sun: bool, moon: bool) -> None:
    """Test that the style leaves the sun or the moon out, for icons of a dashboard.

    Without anything left to draw, the overlay holds no mask.
    """
    root = _draw(Scene(sun=(180.0, 30.0), moon=(90.0, 20.0)), style=style)
    assert (root.find(f".//{SVG}circle[@fill]") is not None) is sun
    assert (root.find(f".//{SVG}g[@class='m']") is not None) is moon
    assert (root.find(f"./{SVG}defs") is not None) is (sun or moon)


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        ((180.0, 30.0), Marker(x=50.0, y=52.63, masking=0.0)),
        ((150.0, 5.0), Marker(x=37.5, y=85.53, masking=50.0)),
        ((180.0, 0.0), Marker(x=50.0, y=92.11, masking=95.5)),
        ((180.0, -10.0), Marker(x=50.0, y=105.26, masking=100.0)),
        ((30.0, 20.0), Marker(masking=0.0)),
    ],
    ids=["clear", "half", "mostly_hidden", "below_frame", "outside"],
)
def test_marker(position: Position, expected: Marker) -> None:
    """Test the place of a body on the pictures and the share hidden by the relief.

    The masking compares the box of the body, 11 degrees high here, with the
    skyline toward it; a body the pictures would not draw has no place, and
    its centre may lie outside them while part of it reaches in.
    """
    assert marker(FRAME, _relief(), position, 11.0) == expected


def test_marker_tilt() -> None:
    """Test that the marker keeps the tilt it is given."""
    assert marker(FRAME, _relief(), (180.0, 30.0), 8.0, 12.5).tilt == 12.5


@pytest.mark.parametrize(
    ("latitude", "sun", "moon", "tilt", "expected"),
    [
        (45.0, (270.0, -10.0), (250.0, 15.0), None, 49.4),
        (45.0, (90.0, -10.0), (110.0, 15.0), None, -49.4),
        (45.0, (180.0, 50.0), (90.0, 20.0), None, -46.5),
        (45.0, (180.0, 50.0), (270.0, 20.0), None, 46.5),
        (45.0, (270.0, -10.0), (250.0, 15.0), 30.0, 29.1),
        (-33.9, (250.0, -5.0), (300.0, 30.0), None, 155.8),
        (-33.9, (110.0, -5.0), (60.0, 30.0), None, -155.8),
    ],
    ids=[
        "evening_crescent",
        "morning_crescent",
        "waxing",
        "waning",
        "moon_astro",
        "southern_evening_crescent",
        "southern_morning_crescent",
    ],
)
def test_phase_image_tilt(
    latitude: float,
    sun: Position,
    moon: Position,
    tilt: float | None,
    expected: float,
) -> None:
    """Test the rotation of a phase image lit on the right while waxing, on the left while waning.

    The moon waxes east of the sun: an evening crescent turns its lit side
    down toward the set sun, a morning crescent too, from the other side,
    and a moon below the sun up toward it. A Moon Astro tilt is turned like
    the drawn moon by the azimuth stretch. South of the equator, the crescent
    stands north of the sun and its lit side turns down to the left in the
    evening, nearly upside down from the phase image.
    """
    assert phase_image_tilt(sun, moon, tilt, latitude) == pytest.approx(
        expected, abs=0.1
    )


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
        "class": "c",
        "fill": "none",
        "stroke-width": "5",
        "stroke-linecap": "round",
        "stroke-opacity": ".7",
        "vector-effect": "non-scaling-stroke",
        "d": "M400 600h0M1400 500h0",
    }


def test_hour_dots_hidden() -> None:
    """Test a course drawn without the dots of its hours."""
    root = _draw(
        Scene(
            sun=None,
            course=_course(track=[(100.0, 10.0), (200.0, 20.0)], hours=[(100.0, 10.0)]),
        ),
        style=Style(show_hour_dots=False),
    )
    assert [
        path.get("stroke-dasharray") for path in root.iterfind(f"./{SVG}g/{SVG}path")
    ] == ["5 5"]


@pytest.mark.parametrize(
    ("zone", "hour_24", "texts"),
    [
        (PARIS, True, ["07:42", "00:15"]),
        (PARIS, False, ["7:42 AM", "12:15 AM"]),
        (UTC, True, ["05:42", "22:15"]),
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
    assert labels.get("class") == "t lb"
    assert labels.get("stroke") is labels.get("stroke-width") is None
    assert [text.text for text in labels.iterfind(f"./{SVG}text")] == texts


def test_label_arrows() -> None:
    """Test the arrows, filled rectangles in em: up for a rise and down for a set.

    The shaft and the head at its top follow the stretch of the label, the
    head at its bottom does not.
    """
    assert (
        labels := _labels(
            Scene(
                sun=None,
                course=_course(
                    crossings=[_crossing(5, 42, True), _crossing(22, 15, False, 250.0)]
                ),
            )
        )
    ) is not None
    assert (_find(labels, "./style").text or "").startswith(
        ".sh{y:calc(-1.05em - var(--s));height:calc(0.85em + var(--s))}"
        ".up{translate:0px calc(-1.05em - var(--s))}.dn{translate:0px -0.2em}"
        ".ar0{--s:0px}.ar1{--s:0px}@media"
    )
    assert [
        (
            [element.get("class") for element in arrow],
            [
                stroke.get("transform")
                for stroke in arrow.iterfind(f"./{SVG}g/{SVG}rect")
            ],
        )
        for arrow in (_arrow(labels, index) for index in range(2))
    ] == [
        (["sh", "up"], ["rotate(-45)", "rotate(45)"]),
        (["sh", "dn"], ["rotate(-135)", "rotate(135)"]),
    ]


def test_label_bands() -> None:
    """Test the label font of each band, the size of a state label at its middle.

    The widest band draws the labels without a media query, each narrower
    band sets the font size in a max-width query, narrower bands last so
    they win. A label away from the edges and the sun needs nothing else:
    its arrow stands just above the crossing, its time one line higher.
    """
    assert (
        labels := _labels(
            Scene(sun=None, course=_course(crossings=[_crossing(5, 42, True)]))
        )
    ) is not None
    bands = BAND.findall(_find(labels, "./style").text or "")
    bounds = [float(bound) for bound, _, _ in bands]
    assert (len(bands), bands[0][0], bands[-1][0]) == (47, "2764.4", "293")
    assert 900 in bounds
    assert all(rules == "" for _, _, rules in bands)
    assert [wider / narrower for wider, narrower in itertools.pairwise(bounds)] == (
        pytest.approx([1.05] * 46, rel=0.001)
    )
    root = math.sqrt(1.05)
    assert [
        float(size) * middle / FRAME.size[0]
        for size, middle in zip(
            [labels.get("font-size", ""), *(size for _, size, _ in bands)],
            [bounds[0] * root, *(bound / root for bound in bounds)],
            strict=True,
        )
    ] == pytest.approx([14] * 48, rel=0.01)
    assert _arrow(labels, 0).get("transform") == "translate(600 640)"
    text = _find(labels, "./text")
    assert (text.get("x"), text.get("y"), text.get("dy")) == ("600", "640", "-1.3em")


@pytest.mark.parametrize(
    ("azimuth", "elevation", "placement"),
    [
        (120.0, 6.0, ("600", "middle", "600", "640")),
        (61.0, 6.0, ("10", "start", "2.4", "640")),
        (59.68, 6.0, ("5.9", "start", "2.4", "640")),
        (299.0, 6.0, ("2390", "end", "2397.6", "640")),
        (300.5, 6.0, ("2394.1", "end", "2397.6", "640")),
        (120.0, 69.9, ("600", "middle", "600", "27.3")),
        (120.0, -12.0, ("600", "middle", "600", "760")),
        (58.2, 6.0, None),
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
    azimuth: float, elevation: float, placement: tuple[str, str, str, str] | None
) -> None:
    """Test the arrow on the crossing and the time above it, whole inside the frame.

    The place checked is that of the widest band: the x of the arrow, then
    the anchor and the x of the time, and the y both stand on. A time
    overflowing an edge is anchored on it with an inset, an arrow within
    half a glyph of an edge moves inside, a crossing less than half a time
    outside the frame keeps its label there, and the label box stays in the
    frame; a crossing farther outside has none.
    """
    labels = _labels(
        Scene(
            sun=None,
            course=_course(crossings=[_crossing(5, 42, True, azimuth, elevation)]),
        )
    )
    assert (
        None
        if labels is None
        else (
            f"{next(_places(labels))[0].arrow_x:g}",
            (text := _find(labels, "./text")).get("text-anchor"),
            text.get("x"),
            text.get("y"),
        )
    ) == placement


def test_label_rules_cascade() -> None:
    """Test that a narrower band only declares what differs from the next wider one.

    A max-width query also matches every narrower render, so a time
    anchored on the edge from one band keeps that anchor in the narrower
    bands, which only move it as its inset grows; the arrow, farther than
    half a glyph from the edge, stays on the crossing.
    """
    assert (
        labels := _labels(
            Scene(sun=None, course=_course(crossings=[_crossing(5, 42, True, 73.0)]))
        )
    ) is not None
    assert _rules(labels) == {
        "432.9": ".tm0{translate:-114.1px 0px;text-anchor:start}",
        "412.3": ".tm0{translate:-113.3px 0px}",
        "392.7": ".tm0{translate:-112.5px 0px}",
        "374": ".tm0{translate:-111.6px 0px}",
        "356.2": ".tm0{translate:-110.7px 0px}",
        "339.2": ".tm0{translate:-109.7px 0px}",
        "323": ".tm0{translate:-108.7px 0px}",
        "307.7": ".tm0{translate:-107.6px 0px}",
        "293": ".tm0{translate:-106.5px 0px}",
    }


@pytest.mark.parametrize(
    ("sun", "base", "lift"),
    [
        ((120.0, 6.0), "615", ("900", "-12.5")),
        ((122.0, 20.0), "640", ("740.4", "-177.5")),
        ((120.0, 3.0), "640", ("900", "-7.5")),
        ((120.0, 45.0), "640", None),
        ((120.0, -12.0), "640", None),
        ((160.0, 6.0), "640", None),
    ],
    ids=["at_rise", "rising_past", "below", "above", "far_below", "far_aside"],
)
def test_label_avoids_sun(
    sun: Position, base: str, lift: tuple[str, str] | None
) -> None:
    """Test that a label whose box overlaps the sun icon stands on top of it.

    The label box grows in the narrower bands and the sun icon up to the
    small renders, so a sun clear of the label in the widest band can lift
    it from a narrower band on, which the narrower ones inherit; a sun far
    above, below or aside leaves it on the crossing.
    """
    assert (
        labels := _labels(
            Scene(sun=sun, course=_course(crossings=[_crossing(5, 42, True)]))
        )
    ) is not None
    assert {text.get("y") for text in labels.iterfind(f"./{SVG}text")} == {base}
    assert _rules(labels) == (
        {}
        if lift is None
        else {
            lift[
                0
            ]: f".ar0{{translate:0px {lift[1]}px}}.tm0{{translate:0px {lift[1]}px}}"
        }
    )


def test_label_avoids_sun_not_drawn() -> None:
    """Test that a label keeps clear of a sun not drawn, as an icon takes its place."""
    assert (
        labels := _labels(
            Scene(sun=(120.0, 6.0), course=_course(crossings=[_crossing(5, 42, True)])),
            Style(show_sun=False),
        )
    ) is not None
    assert {text.get("y") for text in labels.iterfind(f"./{SVG}text")} == {"615"}


@pytest.mark.parametrize(
    ("body_size", "lift"),
    [(2.5, ("392.7", "18.8")), (7.5, ("526.2", "56.2")), (10.0, ("671.6", "75"))],
)
def test_label_avoids_sun_aside(body_size: float, lift: tuple[str, str]) -> None:
    """Test that a sun under the time but beside the arrow stretches the arrow.

    The time stands on top of the sun, whose reach follows its size, while
    the arrow still stands on the crossing.
    """
    assert (
        labels := _labels(
            Scene(sun=(135.0, 6.0), course=_course(crossings=[_crossing(5, 42, True)])),
            Style(body_size=body_size),
        )
    ) is not None
    assert _rules(labels) == {
        lift[0]: f".ar0{{--s:{lift[1]}px}}.tm0{{translate:0px -{lift[1]}px}}"
    }


# Two crossings of a shaded site, close enough for their times to overlap.
RISE = (141.0, 8.0)
SET = (151.0, 9.0)


def _pair(
    rise: Position, ridge_set: Position, sun: Position | None = None
) -> ET.Element:
    """Return the ridge labels of a day with a single short appearance."""
    assert (
        labels := _labels(
            Scene(
                sun=sun,
                course=_course(
                    crossings=[
                        _crossing(8, 57, True, *rise),
                        _crossing(9, 45, False, *ridge_set),
                    ]
                ),
            )
        )
    ) is not None
    return labels


@pytest.mark.parametrize(
    ("rise", "ridge_set", "upper"),
    [
        (RISE, SET, 1),
        ((200.0, 9.0), (210.0, 8.0), 0),
        ((141.0, 8.0), (151.0, 8.0), 1),
        ((151.0, 8.0), (141.0, 8.0), 0),
    ],
    ids=["set_higher", "rise_higher", "same_height", "same_height_southern"],
)
def test_labels_stacked(rise: Position, ridge_set: Position, upper: int) -> None:
    """Test that the label of the higher crossing goes above the other one.

    Its arrow is stretched down to its crossing, from the bands whose times
    would overlap; at the same height, the greater azimuth goes on top.
    """
    places = list(_places(_pair(rise, ridge_set)))
    assert [place.foot - place.base for place in places[0]] == [0, 0]
    for band in places:
        high, low = band[upper], band[1 - upper]
        assert [place.foot for place in band] == [
            (70 - elevation) * 10 for _, elevation in (rise, ridge_set)
        ]
        if abs(rise[0] - ridge_set[0]) * 10 < 3 * high.em - 0.2:
            assert low.base == low.foot
            assert low.base - high.base == pytest.approx(1.2 * high.em, abs=0.2)


def test_labels_touching() -> None:
    """Test that the arrows of nearly simultaneous crossings move apart.

    They keep the order of the crossings, and the time of the lower label
    slides away from the arrow of the upper one.
    """
    for rise, ridge_set in _places(_pair((141.0, 8.0), (141.5, 8.1))):
        assert ridge_set.arrow_x - rise.arrow_x == pytest.approx(0.8 * rise.em, abs=0.3)
        assert (rise.arrow_x + ridge_set.arrow_x) / 2 == pytest.approx(812.5, abs=0.2)
        assert ridge_set.arrow_x - rise.right == pytest.approx(0.4 * rise.em, abs=0.3)


def test_labels_stacked_on_edge() -> None:
    """Test that an upper label without room for its arrow stands on the lower one.

    The time of the lower label cannot slide out of the left edge.
    """
    for rise, ridge_set in _places(_pair((61.0, 5.0), (62.0, 6.0))):
        assert ridge_set.foot == ridge_set.base
        assert rise.base - ridge_set.base == pytest.approx(2.3 * rise.em, abs=0.2)


@pytest.mark.parametrize(
    ("rise", "ridge_set"),
    [
        (RISE, SET),
        ((200.0, 14.0), (207.0, 8.0)),
        ((141.0, 8.0), (141.2, 8.1)),
        ((141.0, 8.0), (150.0, 24.0)),
        ((61.0, 5.0), (64.0, 7.0)),
        ((61.0, 7.0), (64.0, 5.0)),
        ((294.0, 5.0), (298.0, 7.0)),
        ((294.0, 9.0), (298.0, 5.0)),
        ((141.0, 68.0), (149.0, 69.5)),
        ((141.0, -5.0), (149.0, -8.0)),
    ],
    ids=[
        "set_higher",
        "rise_higher",
        "touching",
        "steep",
        "left",
        "left_reversed",
        "right",
        "right_reversed",
        "top",
        "bottom",
    ],
)
def test_labels_clear_of_each_other(rise: Position, ridge_set: Position) -> None:
    """Test that the labels never overlap while the sun passes, at any width.

    In every band, both labels stay in the frame, the times overlap neither
    each other nor the arrow of the other label, and the higher crossing
    keeps the higher label whenever they are one above the other.
    """
    upper = 0 if rise[1] > ridge_set[1] else 1
    for sun in (
        None,
        *(
            (rise[0] + shift, (rise[1] + ridge_set[1]) / 2 + lift)
            for shift in range(-24, 34, 3)
            for lift in (-4, 0, 4)
        ),
    ):
        for places in _places(_pair(rise, ridge_set, sun)):
            high, low = places[upper], places[1 - upper]
            for place, other in ((high, low), (low, high)):
                # Text from its ascent to its baseline, rounded to 0.1 px.
                top, bottom = place.base - 2.3 * place.em, place.base - 1.3 * place.em
                assert -0.2 <= place.left <= place.right <= FRAME.size[0] + 0.2
                assert -0.2 <= top <= place.base <= place.foot + 0.2
                assert place.foot <= FRAME.size[1]
                assert (
                    not place.left + 0.2 < other.arrow_x < place.right - 0.2
                    or other.foot <= top + 0.2
                    or other.base - 1.05 * other.em >= bottom
                )
            if high.left + 0.2 < low.right and low.left + 0.2 < high.right:
                assert low.base - high.base >= 1.2 * high.em - 0.2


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
            Style(
                relief_color=(1, 2, 255),
                course_color=ColorChoice.PRIMARY,
                ridge_times_color=ColorChoice.BLUE_GRAY,
            ),
            ".l{stroke:#0102ff}.c{stroke:#141414}.t{fill:#44546A}"
            ".m{fill:#78909C;stroke:#78909C}"
            "@media (prefers-color-scheme:dark){"
            ".l{stroke:#0102ff}.c{stroke:#E1E1E1}.t{fill:#B0BEC5}"
            ".m{fill:#ECEFF1;stroke:#ECEFF1}}",
        ),
        (
            Style(color_scheme="dark", course_color=(255, 160, 0)),
            DARK.replace(".c{stroke:#9B9B9B}", ".c{stroke:#ffa000}"),
        ),
    ],
    ids=["auto", "light", "dark", "auto_colors", "dark_custom_course"],
)
def test_style_sheet(style: Style, rules: str) -> None:
    """Test the palettes of the colour schemes and the colours of the elements."""
    assert _find(_parse(render(FRAME, _relief(), style)), "./style").text == (
        f"{rules}{WIDTH_RULE}{SMALL_RULES}"
    )


@pytest.mark.parametrize(
    ("width", "factor"),
    [(1, "0.279"), (7, "0.833"), (8, "1"), (9, "1.2"), (10, "1.44")],
)
def test_relief_width(width: int, factor: str) -> None:
    """Test that each weight level scales the relief strokes by 1.2 from level 8."""
    assert (
        f".l>path{{stroke-width:calc(var(--w)*{factor}px)}}{SMALL_RULES}</style>"
        in render(FRAME, _relief(), Style(relief_width=width))
    )


@pytest.mark.parametrize(
    "options",
    [
        {"color_scheme": "neon"},
        {"relief_color": (256, 0, 0)},
        {"course_color": (-1, 0, 0)},
        {"ridge_times_color": (1.5, 0, 0)},
        {"relief_color": (1, 2)},
        {"course_color": ColorChoice.CUSTOM},
        {"ridge_times_color": "neon"},
        {"relief_color": ()},
        {"course_color": ""},
        {"relief_width": 0.9},
        {"relief_width": 11},
        {"relief_width": float("nan")},
        {"body_size": 1.9},
        {"body_size": 10.1},
        {"body_size": float("nan")},
    ],
)
def test_style_invalid(options: dict[str, Any]) -> None:
    """Test that an unknown scheme, an invalid colour or a number out of range is rejected.

    CUSTOM only chooses a colour: the style needs the colour itself; the
    weight level stays from 1 to 10 and the size of the bodies from 2 to 10
    degrees.
    """
    with pytest.raises(ValueError):
        Style(**options)


@pytest.mark.parametrize(
    ("options", "style"),
    [
        pytest.param({}, Style(), id="defaults"),
        pytest.param(
            {
                "color_scheme": "dark",
                "relief_color": "secondary",
                "relief_custom_color": [1, 2, 3],
                "relief_width": 3.0,
                "course_color": "custom",
                "course_custom_color": [255, 128, 0],
                "ridge_times_color": "custom",
                "show_course": False,
                "show_hour_dots": False,
                "show_ridge_times": False,
                "time_format": "12h",
            },
            Style(
                color_scheme=ColorScheme.DARK,
                relief_color=ColorChoice.SECONDARY,
                relief_width=3.0,
                course_color=(255, 128, 0),
                ridge_times_color=(3, 169, 244),
                show_course=False,
                show_hour_dots=False,
                show_ridge_times=False,
                hour_24=False,
            ),
            id="options",
        ),
        pytest.param(
            {"show_sun": False, "show_moon": False, "body_size": 7.5},
            Style(show_sun=False, show_moon=False, body_size=7.5),
            id="bodies",
        ),
    ],
)
def test_style_from_options(options: dict[str, Any], style: Style) -> None:
    """Test the style of config entry options.

    A custom colour counts only while CUSTOM is chosen, and a missing one
    takes the default custom colour.
    """
    assert Style.from_options(options) == style


@pytest.mark.parametrize(
    ("style", "course", "texts"),
    [
        pytest.param(Style(show_course=False), False, ["07:42"], id="no_course"),
        pytest.param(Style(show_ridge_times=False), True, [], id="no_ridge_times"),
    ],
)
def test_hidden_elements(style: Style, course: bool, texts: list[str]) -> None:
    """Test that the style leaves the sun course or the ridge times out, not the sun."""
    root = _draw(
        Scene(
            sun=(180.0, 30.0),
            course=_course(
                [(90.0, 10.0), (150.0, 20.0)],
                [(150.0, 20.0)],
                [_crossing(5, 42, True)],
            ),
            zone=PARIS,
        ),
        style=style,
    )
    assert (root.find(f".//{SVG}path[@class='c']") is not None) is course
    assert [text.text for text in root.iter(f"{SVG}text")] == texts
    assert _find(root, "./g/g").get("class") == "mk"


@pytest.mark.parametrize(
    ("options", "noon", "turn"),
    [({}, 180, 1), ({"body_size": 7.5}, 180, 1), ({}, 0, -1)],
    ids=["default_size", "size", "southern"],
)
def test_snapshot(
    snapshot: SnapshotAssertion, options: dict[str, Any], noon: int, turn: int
) -> None:
    """Test a small complete document against its snapshot.

    The frame is centred on the azimuth of the sun at noon, south of the sun
    path in the Northern Hemisphere; in the Southern Hemisphere, the frame
    faces north and the sun runs counterclockwise from the east, from right
    to left on the picture.
    """
    frame = Frame(
        azimuth_min=(noon - 90) % 360,
        azimuth_max=(noon + 90) % 360,
        elevation_min=-5.0,
        elevation_max=35.0,
        px_per_deg=2.0,
        step_deg=1.0,
    )
    track = [
        (
            (noon + turn * offset) % 360,
            round(25 * math.cos(math.radians(offset)) - 5, 2),
        )
        for offset in range(-120, 121, 15)
    ]
    assert (
        render(
            frame,
            _relief(
                frame,
                lambda azimuth: max(
                    2.0, 12 - abs((azimuth - noon + 180) % 360 - 180) / 3
                ),
            ),
            Style(
                relief_color=(32, 64, 96),
                course_color=ColorChoice.PRIMARY,
                ridge_times_color=(200, 80, 40),
                hour_24=False,
                **options,
            ),
            scene=Scene(
                sun=((noon - turn * 30) % 360, 15.0),
                moon=((noon + turn * 50) % 360, 20.0),
                course=_course(
                    track,
                    track[3::3],
                    [
                        _crossing(4, 51, True, (noon - turn * 72) % 360, 2.5),
                        _crossing(19, 9, False, (noon + turn * 72) % 360, 2.5),
                    ],
                ),
                zone=PARIS,
            ),
        )
        == snapshot
    )
