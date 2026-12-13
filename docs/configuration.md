# Options and geometry of the images

This page completes the [Configuration](../README.md#configuration) section of the README: it details every option of the integration, then the geometry of the images, which the [dashboard examples](dashboards.md) rely on.

## Options

Open Settings → Devices & services → Ridgeline, then select **Configure** on the entry. The entry is reloaded when the options are saved.

| Option | Default | Range | Effect |
| --- | --- | --- | --- |
| Left edge azimuth | 60°, 240° in the Southern Hemisphere | 0° to 359°, whole degrees | Azimuth at the left edge of the frame, in degrees from north clockwise |
| Right edge azimuth | 300°, 120° in the Southern Hemisphere | 0° to 359°, whole degrees | Azimuth at the right edge of the frame; below the left edge, the frame faces north (300° to 60° spans 120° across north); equal to the left edge, it spans the full turn |
| Bottom edge elevation | −6° | −30° to 89° | Elevation at the bottom edge of the frame; a few degrees below the horizon keep the slopes falling toward the valley in the picture |
| Top edge elevation | 70° | −29° to 90° | Elevation at the top edge of the frame; it must stay above the bottom edge elevation |
| Color scheme | Automatic | Automatic, Light, Dark | Light or dark named colors and moon: *Automatic* follows the dark mode of the dashboard showing the image |
| Relief color | Blue gray | Primary text color, Secondary text color, Blue gray, Custom color | Color of the relief lines |
| Custom relief color | blue | any color | Color of the relief lines, shown while *Relief color* is *Custom color* |
| Relief line width | 5 | 1 to 10 | Thickness of the relief lines: each level makes them 1.2 times as thick as the level below, from about half the default thickness at level 1 to 2.5 times at level 10; the near lines stay bolder than the distant ones |
| Show the sun | on | on, off | Draws the sun, a disc as wide as the moon: orange while its upper limb clears the relief, grey while it is hidden behind the relief, light grey below the astronomical horizon. Turn it off to lay your own icon over the images (see [Lay your own icons over the images](dashboards.md#lay-your-own-icons-over-the-images)) |
| Show the moon | on | on, off | Draws the exact lit part of the moon on a faint disc, the lit side turned toward the sun. Turn it off to lay your own icon over the images. Shown when the moon sources are set |
| Size of the sun and the moon | 5° | 2° to 10°, by 0.5° | Diameter of the sun and the moon on the images, in degrees, measured like the frame. In the sky, both look about 0.5° wide: 5° makes them easier to see and to tap on a dashboard. The ridge times keep clear of the sun, and the *Sun masking* and *Moon masking* sensors refer to this size, even while the bodies are not drawn |
| Show the sun course | on | on, off | Draws the course of the sun |
| Show the hour dots | on | on, off | Marks each full hour on the course with a dot, shown while the course is drawn |
| Sun course color | Secondary text color | Primary text color, Secondary text color, Blue gray, Custom color | Color of the course and its hour dots, shown while the course is drawn |
| Custom sun course color | blue | any color | Color of the course and its hour dots, shown while *Sun course color* is *Custom color* |
| Show the ridge times | on | on, off | Writes the ridge rise and ridge set times, with their arrows, above their crossings |
| Ridge times color | Secondary text color | Primary text color, Secondary text color, Blue gray, Custom color | Color of the times and their arrows, shown while the times are drawn |
| Custom ridge times color | blue | any color | Color of the times and their arrows, shown while *Ridge times color* is *Custom color* |
| Time format | 24-hour | 24-hour, 12-hour (AM/PM) | Format of the ridge times, shown while they are drawn |
| Visibility margin | 0° | 0° to 10°, by 0.1° | Height the upper limb of the sun or the moon must clear above the relief for *Sun visible* and *Moon visible*, to allow for trees and roofs, which the elevation data leaves out; the images and the ridge rise and set times stay geometric |

A new frame recomputes the relief, which takes a few seconds; the appearance, the relief line width included, only redraws the images, and the visibility margin only changes the binary sensors. Leaving the course, its hour dots or the ridge times out of the images keeps the *Sun ridge rise* and *Sun ridge set* sensors, and leaving the sun or the moon out keeps all their sensors.

The theme colors are the text colors of the default Home Assistant theme: primary #141414 and secondary #5E5E5E in light mode, #E1E1E1 and #9B9B9B in dark mode. Blue gray, #44546A in light mode and #B0BEC5 in dark mode, is the color of the integration; choosing it for the course and the times too gives the look of the versions before 0.0.3. A field hidden by another choice is not stored: a custom color is forgotten once a theme color is chosen again, and so are the colors of the course or of the times while they are left out.

### Choosing the frame

The frame shows the part of the sky the sun crosses, centred on its azimuth at noon:

- North of the Tropic of Cancer, the sun passes south at noon: the default frame, from 60° to 300°, faces south, and the sun runs from left to right.
- South of the Tropic of Capricorn, the sun passes north at noon: an entry created south of the equator starts with a frame from 240° to 120°, facing north, where the sun runs from right to left, east being on the right. The moon is drawn as it stands in this sky, its lit side turned toward the sun, so a waxing crescent lights its left side.
- Between the tropics, the sun passes north at noon part of the year and south otherwise, nearly overhead in between: no 240° frame shows every noon. Choose a full turn, with equal left and right edge azimuths, 3600 × 760 px in the default elevations, against 2400 × 760 px; or keep the frame of the hemisphere and turn it in the options when the sun changes sides, at the dates it passes overhead.

The frame follows the hemisphere only at the creation of the entry: after a reconfiguration moving the location across the equator, set it in the options.

## Geometry of the images

The images are drawn at 10 px per degree: the default frame (240° by 76°) is 2400 × 760 px, and a full turn is 3600 px wide; the panorama at the top of the README, framed from 80° to 245° and from −4° to 26°, is 1650 × 300 px. Azimuth runs from left to right and elevation from bottom to top, both linearly. In a picture-elements card showing an image stretched to the width of the card, as in the examples, a point at azimuth *a* and elevation *e* sits at:

- `left`: 100% × ((*a* − left edge azimuth) mod 360) / frame width;
- `top`: 100% × (top edge elevation − *e*) / frame height;

with the width and the height of the frame in degrees, 360° for a full turn. The *X position* and *Y position* sensors of the sun and the moon give these values for the centre of each body.

The sizes follow the frame the same way: an element *d* degrees wide is 100% × *d* / frame width of the card wide. The sun and the moon are as wide as *Size of the sun and the moon*: at the default 5°, they are 2.08% of the card wide in the default frame, 240° wide.

On images rendered narrower than 900 px, on a phone for instance, the drawn sun and moon grow 1.5 times so they stay legible; the ridge times, the course and the relief keep their place. The position sensors are not affected: the centres of the bodies do not move.
