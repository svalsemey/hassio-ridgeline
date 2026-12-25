"""SVG documents of the panorama.

Pure string builders without Home Assistant imports: the relief layer (the
markup relief.py computes once per site and frame), the sky overlay (sun
course with its hour dots, sun, moon and ridge labels), or both stacked in one
document. The style chooses the colours of the relief, of the sun course and
of the ridge labels, whether the course, its hour dots, the labels, the sun
and the moon are drawn, and the size of the sun and the moon. Everything written here is a
number, a colour built from validated integers or escaped text, so no entity
state can inject markup; the document holds no script, no event attribute
and no external reference, as Home Assistant serves it on its own origin.

A dashboard may lay its own icons over the pictures instead of the drawn sun
and moon: marker() places a body as the pictures would draw it, in percent
of their size, with the share of it hidden by the relief and, for the moon,
the rotation of a phase image (phase_image_tilt).

The overlay elements are drawn through a luminance mask, white over the sky
and _GHOST_GRAY over the ground, so their parts hidden by the relief fade to
0.3 opacity exactly along any ridge slope, with a single copy of each element.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, tzinfo
from itertools import pairwise
import math
from typing import Any, Final, Self
from xml.sax.saxutils import escape

from .const import (
    APPEARANCE_RANGES,
    ATTRIBUTION,
    COLOR_OPTIONS,
    CONF_BODY_SIZE,
    CONF_COLOR_SCHEME,
    CONF_RELIEF_WIDTH,
    CONF_SHOW_COURSE,
    CONF_SHOW_HOUR_DOTS,
    CONF_SHOW_MOON,
    CONF_SHOW_RIDGE_TIMES,
    CONF_SHOW_SUN,
    CONF_TIME_FORMAT,
    DEFAULT_BODY_SIZE,
    DEFAULT_COLOR_SCHEME,
    DEFAULT_COURSE_COLOR,
    DEFAULT_CUSTOM_COLOR,
    DEFAULT_RELIEF_COLOR,
    DEFAULT_RELIEF_WIDTH,
    DEFAULT_RIDGE_TIMES_COLOR,
    DEFAULT_SHOW_COURSE,
    DEFAULT_SHOW_HOUR_DOTS,
    DEFAULT_SHOW_MOON,
    DEFAULT_SHOW_RIDGE_TIMES,
    DEFAULT_SHOW_SUN,
    ColorChoice,
    ColorScheme,
    TimeFormat,
)
from .ephemeris import SUN_SEMI_DIAMETER_DEG, Crossing, DayCourse, clears
from .models import Frame, Position, Relief
from .svg import Point, num, path_data

# Luminance mask value giving the 0.3 ghost opacity below the skyline
# (77 / 255).
_GHOST_GRAY: Final = "#4d4d4d"
# Fill and opacity of the sun whose upper limb clears the relief, stands
# above the astronomical horizon behind the relief, or below the horizon.
_SUN_VISIBLE: Final = ("#F9A825", 1.0)
_SUN_HIDDEN: Final = ("#9E9E9E", 1.0)
_SUN_BELOW: Final = ("#BDBDBD", 0.6)
# Decimal places of the place of a body on the pictures: a hundredth of a
# percent is a fraction of a pixel on the widest pictures.
_PLACE_DECIMALS: Final = 2
# Decimal places of the masking of a body (percent) and of the tilt of a
# phase image (degrees): a tenth is beyond what an icon shows.
_MARKER_DECIMALS: Final = 1
# Rendered narrower than this (CSS px, e.g. a phone card), markers grow so
# they stay legible: media queries inside an SVG image test the size of the
# image itself.
_SMALL_VIEWPORT_PX: Final = 900
_SMALL_MARKER_SCALE: Final = 1.5
# Ridge labels keep the size of the state labels of a card, _LABEL_PX CSS px,
# at any rendered width: their font is set for bands of rendered widths
# _BAND_RATIO apart, bounded by these widths in CSS px (one of them is
# _SMALL_VIEWPORT_PX), each band showing _LABEL_PX at its geometric middle,
# so within 2.5 % of it from 290 to 2770 px wide.
_LABEL_PX: Final = 14
_BAND_RATIO: Final = 1.05
_BAND_BOUNDS: Final = tuple(
    _SMALL_VIEWPORT_PX * _BAND_RATIO**power for power in range(-23, 24)
)
# An SVG image cannot load the web fonts of the frontend: the fonts of the
# frontend where the system has them, then system fonts.
_FONT_FAMILY: Final = (
    "Roboto,'Noto Sans',system-ui,-apple-system,'Segoe UI','Helvetica Neue',"
    "Arial,sans-serif"
)
# Average glyph width of the label font, and inset of a time anchored on an
# edge, which keeps the side bearing of its outer glyph and a small margin
# inside the frame, in em of the label font.
_GLYPH_WIDTH_EM: Final = 0.6
_EDGE_INSET_EM: Final = 0.2
# Heights of the ends of the arrow and of the baseline of the time, in em of
# the label font above the point the label stands on, so the tail or the tip
# of the arrow comes close to the ridge crossing; the label box rises one more
# em above the time, the ascent of its glyphs.
_ARROW_BOTTOM_EM: Final = 0.2
_ARROW_TOP_EM: Final = 1.05
_TIME_RISE_EM: Final = 1.3
_LABEL_HEIGHT_EM: Final = _TIME_RISE_EM + 1
# Line width of the arrow, length of the two strokes of its head, and half
# width kept clear around it, in em of the label font.
_ARROW_STROKE_EM: Final = 0.08
_ARROW_HEAD_EM: Final = 0.36
_ARROW_REACH_EM: Final = 0.4
# Distance between the times of two labels one above the other, in em.
_LINE_HEIGHT_EM: Final = 1.2
# Rules of the arrows, whose top end rises by the --s stretch of the label:
# sh is the shaft, up and dn the heads at its top and at its bottom.
_ARROW_RULES: Final = (
    f".sh{{y:calc(-{_ARROW_TOP_EM}em - var(--s));"
    f"height:calc({_ARROW_TOP_EM - _ARROW_BOTTOM_EM:g}em + var(--s))}}"
    f".up{{translate:0px calc(-{_ARROW_TOP_EM}em - var(--s))}}"
    f".dn{{translate:0px -{_ARROW_BOTTOM_EM}em}}"
)
# Ratio of the relief stroke widths of two consecutive weight levels, equal
# ratios looking like equal steps, and level drawing the stroke widths
# computed with the relief: from 0.28 times these widths at the finest level
# to 1.44 times at the boldest, 0.58 times at the default level.
_RELIEF_WIDTH_STEP: Final = 1.2
_REFERENCE_RELIEF_WIDTH: Final = 8
# Named colours and lit moon of each colour scheme. An SVG image cannot read the CSS variables of the page, so the theme
# colours are the primary and secondary text colours of the default theme of
# the Home Assistant frontend; blue gray belongs to the integration.
_PALETTES: Final = {
    ColorScheme.LIGHT: (
        {
            ColorChoice.PRIMARY: "#141414",
            ColorChoice.SECONDARY: "#5E5E5E",
            ColorChoice.BLUE_GRAY: "#44546A",
        },
        "#78909C",
    ),
    ColorScheme.DARK: (
        {
            ColorChoice.PRIMARY: "#E1E1E1",
            ColorChoice.SECONDARY: "#9B9B9B",
            ColorChoice.BLUE_GRAY: "#B0BEC5",
        },
        "#ECEFF1",
    ),
}

# Colour of a drawn element: a named colour of the palettes (any ColorChoice
# but CUSTOM), or red, green and blue from 0 to 255.
type Color = ColorChoice | tuple[int, int, int]


def out_of_range(values: Mapping[str, Any]) -> list[str]:
    """Return the numeric appearance options of values outside their bounds.

    The comparisons also reject NaN; a missing option is not out of range.
    """
    return [
        key
        for key, (minimum, maximum) in APPEARANCE_RANGES.items()
        if key in values and not minimum <= values[key] <= maximum
    ]


def _color(
    options: Mapping[str, Any], key: str, custom: str, default: ColorChoice
) -> Color:
    """Return the colour of an element from options, its custom colour for CUSTOM.

    A custom colour missing from the options is DEFAULT_CUSTOM_COLOR.
    """
    return (
        tuple(options.get(custom, DEFAULT_CUSTOM_COLOR))
        if (choice := ColorChoice(options.get(key, default))) is ColorChoice.CUSTOM
        else choice
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class Style:
    """Drawing options.

    The relief, the sun course with its hour dots and the ridge labels each
    take a named colour of the colour scheme or a custom colour; the course,
    its hour dots and the labels can be left out. relief_width is the weight level of the
    relief lines. The sun and the moon can be left out too, for icons laid
    over the pictures; body_size is their diameter in degrees of the frame,
    and the ridge labels keep clear of the sun drawn or not.
    """

    color_scheme: ColorScheme = DEFAULT_COLOR_SCHEME
    relief_color: Color = DEFAULT_RELIEF_COLOR
    relief_width: float = DEFAULT_RELIEF_WIDTH
    course_color: Color = DEFAULT_COURSE_COLOR
    ridge_times_color: Color = DEFAULT_RIDGE_TIMES_COLOR
    show_course: bool = DEFAULT_SHOW_COURSE
    show_hour_dots: bool = DEFAULT_SHOW_HOUR_DOTS
    show_ridge_times: bool = DEFAULT_SHOW_RIDGE_TIMES
    hour_24: bool = True
    show_sun: bool = DEFAULT_SHOW_SUN
    show_moon: bool = DEFAULT_SHOW_MOON
    body_size: float = DEFAULT_BODY_SIZE

    def __post_init__(self) -> None:
        """Reject an unknown scheme, an invalid colour or a number out of range.

        CUSTOM is not a colour: the custom colour itself is expected. The
        numbers must stay within their APPEARANCE_RANGES.
        """
        if self.color_scheme not in ColorScheme:
            raise ValueError(f"unknown colour scheme {self.color_scheme!r}")
        if outside := out_of_range(
            {key: getattr(self, key) for key in APPEARANCE_RANGES}
        ):
            raise ValueError(f"{', '.join(outside)} out of range")
        if (
            invalid := next(
                (
                    color
                    for color in self.colors
                    if not (
                        color in ColorChoice and color != ColorChoice.CUSTOM
                        if isinstance(color, str)
                        else len(color) == 3
                        and all(
                            isinstance(value, int) and 0 <= value <= 255
                            for value in color
                        )
                    )
                ),
                None,
            )
        ) is not None:
            raise ValueError(
                f"invalid colour {invalid!r}: a named colour or three integers"
                " from 0 to 255 are expected"
            )

    @property
    def colors(self) -> tuple[Color, Color, Color]:
        """Return the colours of the relief, of the sun course and of the ridge labels."""
        return self.relief_color, self.course_color, self.ridge_times_color

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> Self:
        """Build the style of config entry options, defaults for the missing ones.

        An unknown time format keeps the 24-hour clock.
        """
        relief, course, ridge_times = (_color(options, *keys) for keys in COLOR_OPTIONS)
        return cls(
            color_scheme=ColorScheme(
                options.get(CONF_COLOR_SCHEME, DEFAULT_COLOR_SCHEME)
            ),
            relief_color=relief,
            relief_width=options.get(CONF_RELIEF_WIDTH, DEFAULT_RELIEF_WIDTH),
            course_color=course,
            ridge_times_color=ridge_times,
            show_course=options.get(CONF_SHOW_COURSE, DEFAULT_SHOW_COURSE),
            show_hour_dots=options.get(CONF_SHOW_HOUR_DOTS, DEFAULT_SHOW_HOUR_DOTS),
            show_ridge_times=options.get(
                CONF_SHOW_RIDGE_TIMES, DEFAULT_SHOW_RIDGE_TIMES
            ),
            hour_24=options.get(CONF_TIME_FORMAT) != TimeFormat.H12,
            show_sun=options.get(CONF_SHOW_SUN, DEFAULT_SHOW_SUN),
            show_moon=options.get(CONF_SHOW_MOON, DEFAULT_SHOW_MOON),
            body_size=options.get(CONF_BODY_SIZE, DEFAULT_BODY_SIZE),
        )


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


def _rules(style: Style, scheme: ColorScheme) -> str:
    """Return the colour rules of a style in a colour scheme."""
    named, moon = _PALETTES[scheme]
    relief, course, times = (
        named[color] if isinstance(color, str) else f"#{bytes(color).hex()}"
        for color in style.colors
    )
    return (
        f".l{{stroke:{relief}}}.c{{stroke:{course}}}.t{{fill:{times}}}"
        f".m{{fill:{moon};stroke:{moon}}}"
    )


def _style_sheet(style: Style) -> str:
    """Return the style sheet of the document.

    Classes: l strokes the relief, whose paths scale their --w width by the
    weight level, c the sun course, t fills the ridge labels, m paints the
    moon and mk scales the markers on small renders. The automatic scheme
    follows prefers-color-scheme, which an SVG image takes from the
    color-scheme of the page showing it.
    """
    return (
        "<style>"
        + (
            f"{_rules(style, ColorScheme.LIGHT)}@media (prefers-color-scheme:dark)"
            f"{{{_rules(style, ColorScheme.DARK)}}}"
            if style.color_scheme is ColorScheme.AUTO
            else _rules(style, style.color_scheme)
        )
        + ".l>path{stroke-width:calc(var(--w)*"
        f"{_RELIEF_WIDTH_STEP ** (style.relief_width - _REFERENCE_RELIEF_WIDTH):.3g}px)}}"
        f"@media (max-width:{_SMALL_VIEWPORT_PX}px)"
        f"{{.mk{{scale:{_SMALL_MARKER_SCALE:g}}}}}</style>"
    )


def _course_path(data: str, attributes: str) -> str:
    """Return a path stroked in the course colour at screen width, empty without data."""
    return (
        f'<path class="c" fill="none" {attributes}'
        f' vector-effect="non-scaling-stroke" d="{data}"/>'
        if data
        else ""
    )


def _course(frame: Frame, course: DayCourse, hour_dots: bool) -> str:
    """Return the dotted sun course, and the dots of its hours inside the frame if asked."""
    return _course_path(
        "".join(map(path_data, frame.runs(course.track))),
        'stroke-width="1.5" stroke-dasharray="5 5" stroke-opacity=".5"',
    ) + _course_path(
        "".join(
            f"{path_data([frame.xy(frame.offset(azimuth), elevation)])}h0"
            for _, azimuth, elevation in (course.hours if hour_dots else ())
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


def _sun(
    frame: Frame, relief: Relief, style: Style, sun: Position, points: list[Point]
) -> str:
    """Return the sun at each of its centres, a disc coloured by its upper limb."""
    color, opacity = (
        _SUN_VISIBLE
        if clears(relief.horizon, sun)
        else _SUN_HIDDEN
        if sun[1] + SUN_SEMI_DIAMETER_DEG > 0
        else _SUN_BELOW
    )
    radius = num(style.body_size / 2 * frame.px_per_deg)
    return "".join(
        f'{_group(point)}<circle cx="{num(point[0])}" cy="{num(point[1])}"'
        f' r="{radius}" fill="{color}" fill-opacity="{opacity:g}"/></g>'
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


def _moon_rotation(bearing: float, elevation: float, tilt: float | None) -> float:
    """Return the rotation of the bright limb of the moon from the top of the picture.

    A Moon Astro tilt, when given, sets the bearing of the bright limb
    instead of the one computed from the positions.
    """
    return screen_rotation(
        bearing if tilt is None else tilt_bearing(tilt, bearing), elevation
    )


def _moon(
    frame: Frame, style: Style, sun: Position, moon: Position, tilt: float | None
) -> str:
    """Return the moon, a faint disc and its lit part turned toward the sun."""
    fraction, bearing = moon_phase(sun, moon)
    radius = style.body_size / 2 * frame.px_per_deg
    rotation = num(_moon_rotation(bearing, moon[1], tilt))
    return "".join(
        f'{_group(point)}<g class="m" transform="translate({num(point[0])}'
        f' {num(point[1])}) rotate({rotation})"><circle r="{num(radius)}"'
        ' fill-opacity=".15" stroke-opacity=".5" stroke-width="1"'
        ' vector-effect="non-scaling-stroke"/>'
        f'<path stroke="none" d="{_lit_path(radius, fraction)}"/></g></g>'
        for point in _markers(frame, moon, style.body_size / 2)
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class Marker:
    """Place of a body on the pictures, for an icon laid over them.

    x and y are the centre of the body in percent of the width and of the
    height of the pictures, None while the pictures leave it out, its centre
    outside the azimuth span or the whole body above or below the frame;
    masking is the share of its height below the skyline toward it, in
    percent; tilt, for the moon, is the rotation turning its phase image into
    the moon drawn. Every field is None while the body or the relief is
    unknown.
    """

    x: float | None = None
    y: float | None = None
    masking: float | None = None
    tilt: float | None = None


def marker(
    frame: Frame,
    relief: Relief,
    position: Position,
    diameter: float,
    tilt: float | None = None,
) -> Marker:
    """Return the place on the pictures of a body of a diameter in degrees.

    The body is placed where the pictures draw it, its centre in the azimuth
    span and part of it within the elevations of the frame. Its masking
    compares it with the skyline at its azimuth only, as a horizontal cut.
    """
    x, y = (
        (
            round(value / size * 100, _PLACE_DECIMALS)
            for value, size in zip(points[0], frame.size, strict=True)
        )
        if (points := _markers(frame, position, diameter / 2))
        else (None, None)
    )
    return Marker(
        x=x,
        y=y,
        masking=round(
            min(
                max((relief.horizon(position[0]) - position[1]) / diameter + 0.5, 0.0),
                1.0,
            )
            * 100,
            _MARKER_DECIMALS,
        ),
        tilt=tilt,
    )


def _hour_angle(position: Position, latitude: float) -> float:
    """Return the hour angle of a direction of the sky, in degrees west of south."""
    azimuth, elevation, phi = map(math.radians, (*position, latitude))
    return math.degrees(
        math.atan2(
            -math.sin(azimuth) * math.cos(elevation),
            math.cos(phi) * math.sin(elevation)
            - math.sin(phi) * math.cos(elevation) * math.cos(azimuth),
        )
    )


def phase_image_tilt(
    sun: Position, moon: Position, tilt: float | None, latitude: float
) -> float:
    """Return the rotation turning the phase image of the moon into the moon drawn.

    Phase images are lit on the right while the moon waxes and on the left
    while it wanes, as with Moon Astro, whose tilt this is on the panorama:
    clockwise in degrees, from -180 to 180, jumping half a turn at new and
    full moon. The moon waxes while it stands east of the sun, the hour
    angles of both telling it from the positions.
    """
    rotation = _moon_rotation(moon_phase(sun, moon)[1], moon[1], tilt)
    lit_side = (
        90
        if (_hour_angle(sun, latitude) - _hour_angle(moon, latitude)) % 360 < 180
        else 270
    )
    return round((rotation - lit_side + 180) % 360 - 180, _MARKER_DECIMALS)


def _time_label(moment: datetime, hour_24: bool) -> str:
    """Return a time of day as HH:MM or h:MM AM/PM, whatever the locale."""
    return (
        f"{moment:%H:%M}"
        if hour_24
        else f"{moment.hour % 12 or 12}:{moment:%M} {'PM' if moment.hour >= 12 else 'AM'}"
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class _Band:
    """Ridge labels in a band of rendered widths.

    bound is the widest rendered width of the band in CSS px, infinite for
    the widest band; em is the label font size and reach the half extent of
    the sun icon there, in px of the picture.
    """

    bound: float
    em: float
    reach: float


@dataclass(frozen=True, slots=True, kw_only=True)
class _Label:
    """Ridge label to place: its time, over a ridge crossing at x, y on the picture."""

    x: float
    y: float
    time: str
    rising: bool

    def half(self, em: float) -> float:
        """Return half the width of the time in a font size."""
        return len(self.time) * _GLYPH_WIDTH_EM * em / 2


@dataclass(frozen=True, slots=True, kw_only=True)
class _Slot:
    """Horizontal place of a label in a band, in px of the picture.

    The time is drawn at time_x with its text anchor, which centres it about
    centre, and the arrow is centred at arrow_x.
    """

    anchor: str
    time_x: float
    centre: float
    arrow_x: float


@dataclass(frozen=True, slots=True, kw_only=True)
class _Placement:
    """Place of a ridge label in a band, in px of the picture.

    The arrow stands on foot and the time on base, at the height of foot or
    above it: the arrow is stretched by the distance between them.
    """

    slot: _Slot
    foot: float
    base: float


def _bands(frame: Frame, style: Style) -> list[_Band]:
    """Return the label bands of a frame, widest first as their media queries cascade.

    A max-width query also matches every narrower render, so the narrower
    bands come later and win. The sun grows in the bands up to
    _SMALL_VIEWPORT_PX, as the markers do.
    """
    root = math.sqrt(_BAND_RATIO)
    return [
        _Band(
            bound=bound,
            em=_LABEL_PX * frame.size[0] / middle,
            reach=style.body_size
            / 2
            * frame.px_per_deg
            * (_SMALL_MARKER_SCALE if bound <= _SMALL_VIEWPORT_PX else 1),
        )
        for bound, middle in (
            (math.inf, _BAND_BOUNDS[-1] * root),
            *((bound, bound / root) for bound in reversed(_BAND_BOUNDS)),
        )
    ]


def _slot(frame: Frame, label: _Label, em: float) -> _Slot:
    """Return the horizontal place of a label alone, in a font size.

    The time is centred above the crossing unless it would overflow an edge,
    where it is anchored on the edge, inset, so it stays whole whatever the
    font; the arrow stays on the crossing, moved inside the frame only within
    half a glyph of an edge.
    """
    width, x = frame.size[0], label.x
    inset = _EDGE_INSET_EM * em
    margin, reach = inset + _GLYPH_WIDTH_EM / 2 * em, inset + label.half(em)
    centre = min(max(x, reach), width - reach)
    anchor, time_x = (
        ("start", inset)
        if centre > x
        else ("end", width - inset)
        if centre < x
        else ("middle", x)
    )
    return _Slot(
        anchor=anchor,
        time_x=time_x,
        centre=centre,
        arrow_x=min(max(x, margin), width - margin),
    )


def _placement(
    frame: Frame,
    label: _Label,
    slot: _Slot,
    band: _Band,
    suns: Sequence[Point],
    *,
    ceiling: float = math.inf,
    headroom: float = _LABEL_HEIGHT_EM,
) -> _Placement:
    """Return the place in a band of a label at a horizontal place.

    The time stands on the crossing, or higher on the ceiling given, or on
    the top of a sun icon its box would overlap, and stays inside the frame,
    headroom em below its top. The arrow reaches down to the crossing, or to
    the top of a sun icon it would run into.
    """

    def rest(centre: float, half: float, top: float, bottom: float) -> float:
        """Return the top of a sun icon overlapping a box, its bottom without any."""
        return min(
            (
                sun_y - band.reach
                for sun_x, sun_y in suns
                if abs(sun_x - centre) < half + band.reach
                and sun_y - band.reach < bottom
                and sun_y + band.reach > top
            ),
            default=bottom,
        )

    height, base = frame.size[1], min(label.y, ceiling)
    base = rest(
        slot.centre, label.half(band.em), base - _LABEL_HEIGHT_EM * band.em, base
    )
    base = min(max(base, headroom * band.em), height)
    return _Placement(
        slot=slot,
        foot=min(
            max(rest(slot.arrow_x, _ARROW_REACH_EM * band.em, base, label.y), base),
            height,
        ),
        base=base,
    )


def _side_by_side(
    frame: Frame, lower: _Label, slots: tuple[_Slot, _Slot], em: float
) -> tuple[_Slot, _Slot] | None:
    """Return the places of two arrows side by side, None without room for them.

    slots are those of the lower label and of the upper one, whose stretched
    arrow runs past the time of the lower one: the arrows move apart when they
    would touch, and the lower time slides away from the upper arrow, unless
    it would overflow the frame.
    """
    (low, high), width = slots, frame.size[0]
    reach, inset = _ARROW_REACH_EM * em, _EDGE_INSET_EM * em
    side = 1 if low.arrow_x <= high.arrow_x else -1
    if abs(high.arrow_x - low.arrow_x) < 2 * reach:
        margin = inset + 2 * reach
        middle = min(max((low.arrow_x + high.arrow_x) / 2, margin), width - margin)
        low = replace(low, arrow_x=middle - side * reach)
        high = replace(high, arrow_x=middle + side * reach)
    edge, half = high.arrow_x - side * reach, lower.half(em)
    if side * (edge - low.centre) >= half:
        return low, high
    centre = edge - side * half
    return (
        (
            replace(
                low,
                anchor="end" if side > 0 else "start",
                time_x=edge,
                centre=centre,
            ),
            high,
        )
        if inset + half <= centre <= width - inset - half
        else None
    )


def _layout(
    frame: Frame, labels: Sequence[_Label], band: _Band, suns: Sequence[Point]
) -> list[_Placement]:
    """Return the places in a band of at most two labels, clear of each other.

    Labels that would overlap stand one above the other, the one of the
    higher crossing on top (of the greater azimuth at the same height), its
    arrow stretched down to its crossing past the time of the lower one. When
    an edge of the frame leaves no room beside that arrow, the upper label
    stands on the lower one instead.
    """
    slots = [_slot(frame, label, band.em) for label in labels]
    places = [
        _placement(frame, label, slot, band, suns)
        for label, slot in zip(labels, slots, strict=True)
    ]
    if len(labels) < 2:
        return places
    low, high = sorted((0, 1), key=lambda index: (-labels[index].y, labels[index].x))
    lower, upper, box = labels[low], labels[high], _LABEL_HEIGHT_EM * band.em
    if (
        abs(slots[low].centre - slots[high].centre)
        >= lower.half(band.em) + upper.half(band.em)
        or places[low].base - box >= places[high].foot
    ):
        return places
    if beside := _side_by_side(frame, lower, (slots[low], slots[high]), band.em):
        slots[low], slots[high] = beside
    rise = _LINE_HEIGHT_EM if beside else _LABEL_HEIGHT_EM
    places[low] = _placement(
        frame, lower, slots[low], band, suns, headroom=_LABEL_HEIGHT_EM + rise
    )
    ceiling = places[low].base - rise * band.em
    places[high] = _placement(
        frame,
        upper if beside else replace(upper, y=min(upper.y, ceiling)),
        slots[high],
        band,
        suns,
        ceiling=ceiling,
    )
    return places


def _declarations(first: _Placement, place: _Placement) -> dict[str, tuple[str, ...]]:
    """Return the declarations moving the arrow and the time from a first place."""
    return {
        "ar": (
            f"translate:{num(place.slot.arrow_x - first.slot.arrow_x)}px"
            f" {num(place.foot - first.foot)}px",
            f"--s:{num(place.foot - place.base)}px",
        ),
        "tm": (
            f"translate:{num(place.slot.time_x - first.slot.time_x)}px"
            f" {num(place.base - first.base)}px",
            f"text-anchor:{place.slot.anchor}",
        ),
    }


def _arrow(index: int, rising: bool, place: _Placement) -> str:
    """Return the arrow of a label at its first place, pointing up for a rise.

    The shaft and the two strokes of the head are filled rectangles in em, so
    they follow the font size and the colour of the labels; the strokes start
    from the tip of the arrow, down for a rise and up for a set.
    """
    half = f"{_ARROW_STROKE_EM / 2:g}em"
    stroke = f'x="-{half}" width="{_ARROW_STROKE_EM:g}em"'
    head, angle = ("up", 45) if rising else ("dn", 135)
    return (
        f'<g class="ar{index}" transform="translate({num(place.slot.arrow_x)}'
        f' {num(place.foot)})"><rect class="sh" {stroke}/><g class="{head}">'
        + "".join(
            f'<rect {stroke} y="-{half}" height="{_ARROW_HEAD_EM:g}em"'
            f' transform="rotate({turn})"/>'
            for turn in (-angle, angle)
        )
        + "</g></g>"
    )


def _label(
    index: int, label: _Label, places: Sequence[_Placement]
) -> tuple[str, list[str]]:
    """Return a ridge label and its rules in each band, from its places there.

    The label is drawn at its place in the widest band: the time above an
    arrow pointing up or down from the crossing, whose stretch there is the
    first rule. The rules of each narrower band move and stretch the arrow
    (class ar<index>), move the time (tm<index>) and change its anchor, only
    where they differ from the next wider band, whose rules the narrower
    renders inherit.
    """
    first = places[0]
    styles = [_declarations(first, place) for place in places]
    return (
        f"{_arrow(index, label.rising, first)}"
        f'<text class="tm{index}" text-anchor="{first.slot.anchor}"'
        f' x="{num(first.slot.time_x)}" y="{num(first.base)}"'
        f' dy="-{_TIME_RISE_EM}em">{escape(label.time)}</text>',
        [
            f".ar{index}{{{styles[0]['ar'][1]}}}",
            *(
                "".join(
                    f".{name}{index}{{{';'.join(changed)}}}"
                    for name, declarations in style.items()
                    if (
                        changed := [
                            declaration
                            for declaration, inherited in zip(
                                declarations, wider[name], strict=True
                            )
                            if declaration != inherited
                        ]
                    )
                )
                for wider, style in pairwise(styles)
            ),
        ],
    )


def _shown(
    frame: Frame, style: Style, crossing: Crossing, zone: tzinfo, em: float
) -> _Label | None:
    """Return the label of a crossing in local time, None far outside the frame.

    A crossing at most half a time, in the font size of the widest band,
    beyond an edge keeps its label.
    """
    width = frame.size[0]
    # Outside the span, the offset is counted from the closer edge.
    offset = frame.offset(crossing.azimuth)
    if 360 - offset < offset - frame.span:
        offset -= 360
    label = _Label(
        x=offset * frame.px_per_deg,
        y=(frame.elevation_max - crossing.elevation) * frame.px_per_deg,
        time=_time_label(crossing.moment.astimezone(zone), style.hour_24),
        rising=crossing.rising,
    )
    return label if abs(label.x - width / 2) <= width / 2 + label.half(em) else None


def _labels(frame: Frame, style: Style, scene: Scene, suns: Sequence[Point]) -> str:
    """Return the local times of the ridge rise and set above them.

    The labels are drawn for the widest band; the font size and the rules
    of each narrower band follow in its max-width media query. Nothing is
    drawn when the style leaves the ridge times out.
    """
    if not style.show_ridge_times or (course := scene.course) is None:
        return ""
    bands = _bands(frame, style)
    labels = [
        label
        for crossing in (course.ridge_rise, course.ridge_set)
        if crossing is not None
        and (label := _shown(frame, style, crossing, scene.zone, bands[0].em))
        is not None
    ]
    if not labels:
        return ""
    markups, rules = zip(
        *(
            _label(index, label, places)
            for index, (label, places) in enumerate(
                zip(
                    labels,
                    zip(
                        *(_layout(frame, labels, band, suns) for band in bands),
                        strict=True,
                    ),
                    strict=True,
                )
            )
        ),
        strict=True,
    )
    first, *narrower = map("".join, zip(*rules, strict=True))
    return (
        f'<g class="t lb" font-family="{_FONT_FAMILY}"'
        f' font-size="{num(bands[0].em)}" text-anchor="middle"><style>'
        f"{_ARROW_RULES}{first}"
        + "".join(
            f"@media (max-width:{num(band.bound)}px)"
            f"{{.lb{{font-size:{num(band.em)}px}}{moved}}}"
            for band, moved in zip(bands[1:], narrower, strict=True)
        )
        + f"</style>{''.join(markups)}</g>"
    )


def _overlay(
    frame: Frame, relief: Relief, style: Style, scene: Scene, width: str, height: str
) -> str:
    """Return the masked course and markers of a scene, then its ridge labels.

    The course, the sun and the moon are drawn only when the style shows
    them; the labels keep clear of the sun even when it is not drawn, as an
    icon laid over the pictures takes its place.
    """
    suns = [] if scene.sun is None else _markers(frame, scene.sun, style.body_size / 2)
    masked = "".join(
        (
            ""
            if scene.course is None or not style.show_course
            else _course(frame, scene.course, style.show_hour_dots),
            ""
            if scene.sun is None or not style.show_sun
            else _sun(frame, relief, style, scene.sun, suns),
            ""
            if scene.sun is None or scene.moon is None or not style.show_moon
            else _moon(frame, style, scene.sun, scene.moon, scene.moon_tilt),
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
        f"{_style_sheet(style)}{relief.body if relief_layer else ''}"
        f"{'' if scene is None else _overlay(frame, relief, style, scene, width, height)}"
        "</svg>"
    )
