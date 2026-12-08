"""SVG documents of the panorama.

Pure string builders without Home Assistant imports: the relief layer (the
markup relief.py computes once per site and frame), the sky overlay (sun
course with its hour dots, sun, moon and ridge labels), or both stacked in one
document. Everything written here is a number, a colour built from validated
integers or escaped text, so no entity state can inject markup; the document
holds no script, no event attribute and no external reference, as Home
Assistant serves it on its own origin.

The overlay elements are drawn through a luminance mask, white over the sky
and _GHOST_GRAY over the ground, so their parts hidden by the relief fade to
0.3 opacity exactly along any ridge slope, with a single copy of each element.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
import math
from typing import Final
from xml.sax.saxutils import escape

from .const import ATTRIBUTION, DEFAULT_COLOR_SCHEME, ColorScheme
from .ephemeris import SUN_SEMI_DIAMETER_DEG, Crossing, DayCourse, clears
from .models import Frame, Position, Relief
from .svg import Point, num, path_data

# Luminance mask value giving the 0.3 ghost opacity below the skyline
# (77 / 255).
_GHOST_GRAY: Final = "#4d4d4d"
# Fill and opacity of the sun whose upper limb clears the relief, stands above
# the astronomical horizon behind the relief, or below the horizon.
_SUN_VISIBLE: Final = ("#F9A825", 1.0)
_SUN_HIDDEN: Final = ("#9E9E9E", 1.0)
_SUN_BELOW: Final = ("#BDBDBD", 0.6)
# Material Design Icons "white-balance-sunny" by Pictogrammers, Apache-2.0
# (https://pictogrammers.com/docs/general/license/), drawn in a 24 x 24 box
# whose rays reach 11 units from the centre.
_SUN_ICON: Final = (
    "M3.55 19.09L4.96 20.5L6.76 18.71L5.34 17.29M12 6C8.69 6 6 8.69 6 12S8.69 18"
    " 12 18 18 15.31 18 12C18 8.68 15.31 6 12 6M20 13H23V11H20M17.24 18.71L19.04"
    " 20.5L20.45 19.09L18.66 17.29M20.45 5L19.04 3.6L17.24 5.39L18.66 6.81M13 1H11V4"
    "H13M6.76 5.39L4.96 3.6L3.55 5L5.34 6.81L6.76 5.39M1 13H4V11H1M13 20H11V23H13"
)
_SUN_ICON_BOX: Final = 24
_SUN_ICON_REACH: Final = 11 / 24
# Sizes in degrees of the frame, so they scale with it: sun icon box, moon
# radius and label font.
_SUN_SIZE_DEG: Final = 12.0
_MOON_RADIUS_DEG: Final = 4.0
_LABEL_SIZE_DEG: Final = 3.6
# Rendered narrower than this (CSS px, e.g. a phone card), labels and markers
# grow so they stay legible: media queries inside an SVG image test the size
# of the image itself.
_SMALL_VIEWPORT_PX: Final = 900
_SMALL_LABEL_SCALE: Final = 1.8
_SMALL_MARKER_SCALE: Final = 1.5
# An SVG image cannot load the web fonts of the frontend: system fonts that
# all have the arrows of the ridge labels.
_FONT_FAMILY: Final = (
    "system-ui,-apple-system,'Segoe UI',Roboto,'Noto Sans','Helvetica Neue',"
    "Arial,sans-serif"
)
# Average glyph width of the label font, in em, to place labels in the frame;
# a label box spans one em above its baseline (ascent and halo) and
# _LABEL_DESCENT_EM below it.
_GLYPH_WIDTH_EM: Final = 0.6
_LABEL_DESCENT_EM: Final = 0.25
# Inset of a label anchored on an edge, in em of its own font, which keeps
# the halo and the side bearing of the outer glyph inside the frame.
_EDGE_INSET_EM: Final = 0.2
# Line (relief, course and labels), lit moon and label halo (the card
# background) of each colour scheme.
_PALETTES: Final = {
    ColorScheme.LIGHT: ("#44546A", "#78909C", "#FFFFFF"),
    ColorScheme.DARK: ("#B0BEC5", "#ECEFF1", "#1C1C1C"),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Style:
    """Drawing options.

    line_color, red, green and blue from 0 to 255, replaces the line colour
    of the palettes.
    """

    color_scheme: ColorScheme = DEFAULT_COLOR_SCHEME
    line_color: tuple[int, int, int] | None = None
    hour_24: bool = True

    def __post_init__(self) -> None:
        """Reject an unknown colour scheme or an invalid line colour."""
        if self.color_scheme not in ColorScheme:
            raise ValueError(f"unknown colour scheme {self.color_scheme!r}")
        if self.line_color is not None and (
            len(self.line_color) != 3
            or not all(
                isinstance(value, int) and 0 <= value <= 255
                for value in self.line_color
            )
        ):
            raise ValueError("the line colour needs three integers from 0 to 255")


@dataclass(frozen=True, slots=True, kw_only=True)
class Scene:
    """State of the sky to draw, angles in degrees.

    sun is None while its sources are unknown, which also hides the moon
    (its phase comes from both positions); moon_tilt, from a Moon Astro tilt
    sensor, overrides the computed orientation of the bright limb; zone is
    the local time zone of the ridge labels.
    """

    sun: Position | None
    moon: Position | None = None
    moon_tilt: float | None = None
    course: DayCourse | None = None
    zone: tzinfo = UTC


def moon_phase(sun: Position, moon: Position) -> tuple[float, float]:
    """Return the illuminated fraction and the bright-limb bearing of the moon.

    The phase angle is taken as 180 degrees minus the elongation, the great
    circle angle between the sun and the moon (the sun is about 390 times
    farther, a 0.15 degree error at most). The bright limb faces the sun: its
    bearing is the initial course of the great circle from the moon to the
    sun, in degrees clockwise from the zenith direction (toward increasing
    azimuth, i.e. to the right on the panorama).
    """
    azimuth, sun_elevation, moon_elevation = map(
        math.radians, (sun[0] - moon[0], sun[1], moon[1])
    )
    return (
        1
        - math.sin(sun_elevation) * math.sin(moon_elevation)
        - math.cos(sun_elevation) * math.cos(moon_elevation) * math.cos(azimuth)
    ) / 2, math.degrees(
        math.atan2(
            math.sin(azimuth) * math.cos(sun_elevation),
            math.cos(moon_elevation) * math.sin(sun_elevation)
            - math.sin(moon_elevation) * math.cos(sun_elevation) * math.cos(azimuth),
        )
    ) % 360


def tilt_bearing(tilt: float, bearing: float) -> float:
    """Return the bright-limb bearing given by a Moon Astro tilt.

    The tilt rotates a phase picture whose bright limb points right while the
    moon waxes and left while it wanes; the side kept is the one closer to the
    bearing computed from the sun and moon positions.
    """
    return min(
        ((tilt + side) % 360 for side in (90, 270)),
        key=lambda candidate: abs((candidate - bearing + 180) % 360 - 180),
    )


def screen_rotation(bearing: float, elevation: float) -> float:
    """Return the clockwise rotation on the panorama of a bearing at an elevation.

    The equirectangular frame stretches azimuths by 1 / cos(elevation), which
    turns a direction of the sky toward the horizontal on the picture.
    """
    return math.degrees(
        math.atan2(
            math.sin(math.radians(bearing))
            / max(math.cos(math.radians(elevation)), 1e-6),
            math.cos(math.radians(bearing)),
        )
    )


def _rules(palette: tuple[str, str, str], line: str | None) -> str:
    """Return the colour rules of a palette, its line colour optionally replaced."""
    default, moon, halo = palette
    return (
        f".l{{stroke:{line or default}}}.t{{fill:{line or default}}}"
        f".m{{fill:{moon};stroke:{moon}}}.h{{stroke:{halo}}}"
    )


def _style_sheet(frame: Frame, style: Style) -> str:
    """Return the style sheet of the document.

    Classes: l strokes and t fills in the line colour, m paints the moon, h
    strokes the label halo, lb sizes the labels on small renders and mk
    scales the markers there. The automatic scheme follows
    prefers-color-scheme, which an SVG image takes from the color-scheme of
    the page showing it.
    """
    line = None if style.line_color is None else f"#{bytes(style.line_color).hex()}"
    return (
        "<style>"
        + (
            f"{_rules(_PALETTES[ColorScheme.LIGHT], line)}"
            f"@media (prefers-color-scheme:dark)"
            f"{{{_rules(_PALETTES[ColorScheme.DARK], line)}}}"
            if style.color_scheme is ColorScheme.AUTO
            else _rules(_PALETTES[style.color_scheme], line)
        )
        + f"@media (max-width:{_SMALL_VIEWPORT_PX}px){{.lb{{font-size:"
        f"{num(_LABEL_SIZE_DEG * frame.px_per_deg * _SMALL_LABEL_SCALE)}px}}"
        f".mk{{scale:{_SMALL_MARKER_SCALE:g}}}}}</style>"
    )


def _line_path(data: str, attributes: str) -> str:
    """Return a path stroked in the line colour at screen width, empty without data."""
    return (
        f'<path class="l" fill="none" {attributes}'
        f' vector-effect="non-scaling-stroke" d="{data}"/>'
        if data
        else ""
    )


def _course(frame: Frame, course: DayCourse) -> str:
    """Return the dotted sun course and the dots of its hours inside the frame."""
    return _line_path(
        "".join(map(path_data, frame.runs(course.track))),
        'stroke-width="1.5" stroke-dasharray="5 5" stroke-opacity=".5"',
    ) + _line_path(
        "".join(
            f"{path_data([frame.xy(frame.offset(azimuth), elevation)])}h0"
            for _, azimuth, elevation in course.hours
            if frame.contains(azimuth, elevation)
        ),
        'stroke-width="5" stroke-linecap="round" stroke-opacity=".7"',
    )


def _markers(frame: Frame, position: Position, extent: float) -> list[Point]:
    """Return the centres of a marker of extent degrees around a direction.

    Empty when the direction is outside the azimuth span or the marker wholly
    above or below the frame. In a full turn, a marker crossing the seam,
    enlarged as on small renders, also gets a copy one turn away, which the
    viewport clips.
    """
    azimuth, elevation = position
    if (
        not frame.elevation_min - extent <= elevation <= frame.elevation_max + extent
        or (point := frame.project(azimuth, elevation)) is None
    ):
        return []
    width, reach = frame.size[0], extent * frame.px_per_deg * _SMALL_MARKER_SCALE
    return [
        point,
        *(
            (point[0] + shift, point[1])
            for shift in (width, -width)
            if frame.span == 360
            and abs(point[0] + shift - width / 2) < width / 2 + reach
        ),
    ]


def _group(point: Point) -> str:
    """Return the opening group of a marker, scaled around its centre on small renders."""
    return (
        f'<g class="mk" style="transform-origin:{num(point[0])}px {num(point[1])}px">'
    )


def _sun(frame: Frame, relief: Relief, sun: Position, points: list[Point]) -> str:
    """Return the sun icon at each of its centres, coloured by its upper limb."""
    color, opacity = (
        _SUN_VISIBLE
        if clears(relief.horizon, sun)
        else _SUN_HIDDEN
        if sun[1] + SUN_SEMI_DIAMETER_DEG > 0
        else _SUN_BELOW
    )
    size = _SUN_SIZE_DEG * frame.px_per_deg
    return "".join(
        f'{_group(point)}<path fill="{color}" fill-opacity="{opacity:g}"'
        f' transform="translate({num(point[0] - size / 2)} {num(point[1] - size / 2)})'
        f' scale({size / _SUN_ICON_BOX:.4g})" d="{_SUN_ICON}"/></g>'
        for point in points
    )


def _lit_path(radius: float, fraction: float) -> str:
    """Return the lit part of a disc centred on the origin, bright limb up.

    The limb half circle runs from left to right through the top, then the
    terminator, a half ellipse of semi-minor axis radius x |2 fraction - 1|,
    returns through the bottom when gibbous and through the top otherwise.
    """
    return (
        f"M-{(text := num(radius))} 0A{text} {text} 0 0 1 {text} 0"
        f"A{text} {num(radius * abs(2 * fraction - 1))} 0 0 {int(fraction > 0.5)}"
        f" -{text} 0Z"
    )


def _moon(frame: Frame, sun: Position, moon: Position, tilt: float | None) -> str:
    """Return the moon disc, its lit part turned toward the sun or by a tilt."""
    fraction, bearing = moon_phase(sun, moon)
    rotation = num(
        screen_rotation(
            bearing if tilt is None else tilt_bearing(tilt, bearing), moon[1]
        )
    )
    radius = _MOON_RADIUS_DEG * frame.px_per_deg
    return "".join(
        f'{_group(point)}<g class="m" transform="translate({num(point[0])}'
        f' {num(point[1])}) rotate({rotation})"><circle r="{num(radius)}"'
        ' fill-opacity=".15" stroke-opacity=".5"'
        ' stroke-width="1" vector-effect="non-scaling-stroke"/>'
        f'<path stroke="none" d="{_lit_path(radius, fraction)}"/></g></g>'
        for point in _markers(frame, moon, _MOON_RADIUS_DEG)
    )


def _time_label(moment: datetime, hour_24: bool) -> str:
    """Return a time of day as HH:MM or h:MM AM/PM, whatever the locale."""
    return (
        f"{moment:%H:%M}"
        if hour_24
        else f"{moment.hour % 12 or 12}:{moment:%M} {'PM' if moment.hour >= 12 else 'AM'}"
    )


def _label(frame: Frame, crossing: Crossing, text: str, suns: Sequence[Point]) -> str:
    """Return a label above a ridge crossing, whole inside the frame, clear of the sun.

    A crossing at most half a label beyond an edge keeps its label. A label
    that would overflow an edge is anchored on it, so it stays whole
    whatever the font, and a label overlapping the sun icon rises above it.
    The boxes are those of the font and the icon enlarged on small renders,
    so this holds at both sizes. Empty for a crossing farther outside.
    """
    width, height = frame.size
    size = _LABEL_SIZE_DEG * frame.px_per_deg
    em, reach = (
        size * _SMALL_LABEL_SCALE,
        _SUN_SIZE_DEG * _SUN_ICON_REACH * frame.px_per_deg * _SMALL_MARKER_SCALE,
    )
    half = len(text) * em * _GLYPH_WIDTH_EM / 2
    # Outside the span, the offset is counted from the closer edge.
    offset = frame.offset(crossing.azimuth)
    if 360 - offset < offset - frame.span:
        offset -= 360
    if abs((x := offset * frame.px_per_deg) - width / 2) > (
        width / 2 + half / _SMALL_LABEL_SCALE
    ):
        return ""
    centre, rest = (
        min(max(x, half), width - half),
        (frame.elevation_max - crossing.elevation) * frame.px_per_deg - size,
    )
    baseline = min(
        (
            sun_y - reach - em * _LABEL_DESCENT_EM
            for sun_x, sun_y in suns
            if abs(sun_x - centre) < half + reach
            and sun_y - reach < rest + em * _LABEL_DESCENT_EM
            and sun_y + reach > rest - em
        ),
        default=rest,
    )
    anchor = (
        f' text-anchor="start" x="0" dx="{_EDGE_INSET_EM}em"'
        if x < half
        else f' text-anchor="end" x="{num(width)}" dx="-{_EDGE_INSET_EM}em"'
        if x > width - half
        else f' x="{num(x)}"'
    )
    return (
        f'<text{anchor} y="{num(min(max(baseline, em), height))}">{escape(text)}</text>'
    )


def _labels(frame: Frame, style: Style, scene: Scene, suns: Sequence[Point]) -> str:
    """Return the local times of the ridge rise and set above them, with a halo."""
    texts = (
        ""
        if (course := scene.course) is None
        else "".join(
            _label(
                frame,
                crossing,
                f"{'↑' if crossing.rising else '↓'}"
                f" {_time_label(crossing.moment.astimezone(scene.zone), style.hour_24)}",
                suns,
            )
            for crossing in (course.ridge_rise, course.ridge_set)
            if crossing is not None
        )
    )
    return (
        f'<g class="t h lb" font-family="{_FONT_FAMILY}"'
        f' font-size="{num(_LABEL_SIZE_DEG * frame.px_per_deg)}"'
        ' text-anchor="middle" stroke-width=".16em" stroke-linejoin="round"'
        f' paint-order="stroke">{texts}</g>'
        if texts
        else ""
    )


def _overlay(
    frame: Frame, relief: Relief, style: Style, scene: Scene, width: str, height: str
) -> str:
    """Return the masked course and markers of a scene, then its ridge labels."""
    suns = [] if scene.sun is None else _markers(frame, scene.sun, _SUN_SIZE_DEG / 2)
    masked = "".join(
        (
            "" if scene.course is None else _course(frame, scene.course),
            "" if scene.sun is None else _sun(frame, relief, scene.sun, suns),
            ""
            if scene.sun is None or scene.moon is None
            else _moon(frame, scene.sun, scene.moon, scene.moon_tilt),
        )
    )
    return (
        f'<defs><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0"'
        f' width="{width}" height="{height}"><rect width="{width}"'
        f' height="{height}" fill="#fff"/><path fill="{_GHOST_GRAY}"'
        f' d="{relief.ground}"/></mask></defs><g mask="url(#m)">{masked}</g>'
        if masked
        else ""
    ) + _labels(frame, style, scene, suns)


def render(
    frame: Frame,
    relief: Relief,
    style: Style,
    *,
    relief_layer: bool = True,
    scene: Scene | None = None,
) -> str:
    """Return a standalone SVG document of the relief, the sky overlay or both.

    The overlay of a scene is drawn over the relief layer; its course, hour
    dots, sun and moon fade below the skyline, its ridge labels stay opaque.
    """
    width, height = map(num, frame.size)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}"'
        f' width="{width}" height="{height}"><!-- {ATTRIBUTION} -->'
        f"{_style_sheet(frame, style)}{relief.body if relief_layer else ''}"
        f"{'' if scene is None else _overlay(frame, relief, style, scene, width, height)}"
        "</svg>"
    )
