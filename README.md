<!-- ha-marketplace:exclude-start -->
[![Marketplace Default](https://img.shields.io/badge/Marketplace-Default-blue?style=flat&logo=homeassistantcommunitystore&logoSize=auto)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=svalsemey&repository=hassio-ridgeline&category=integration)
[![HACS Passing](https://github.com/svalsemey/hassio-ridgeline/actions/workflows/validate.yml/badge.svg)](https://github.com/svalsemey/hassio-ridgeline/actions/workflows/validate.yml)
[![Total Downloads](https://img.shields.io/github/downloads/svalsemey/hassio-ridgeline/total.svg)](https://github.com/svalsemey/hassio-ridgeline/releases)
[![Latest Release Downloads](https://img.shields.io/github/downloads/svalsemey/hassio-ridgeline/latest/total.svg)](https://github.com/svalsemey/hassio-ridgeline/releases/latest)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-orange?logo=buy-me-a-coffee)](https://www.buymeacoffee.com/sebastien_valsemey)
<!-- ha-marketplace:exclude-end -->

# Ridgeline for Home Assistant

Integration drawing the relief around your home as seen from there, with the sun, its course of the day and the moon, in an image ready for a picture-elements card.
The skyline, the nearer ridges and the foreground slopes are computed inside Home Assistant from public elevation data, and sensors tell when the sun and the moon really rise above the ridge and set behind it.

![Panorama drawn by Ridgeline: the Mont Blanc massif seen from Le Brévent, with the sun, its course of the day, the ridge rise and ridge set times, and the moon](https://raw.githubusercontent.com/svalsemey/hassio-ridgeline/main/docs/images/panorama.svg)

*The panorama drawn by the integration from the summit of Le Brévent, above Chamonix, facing the north face of Mont Blanc, on 16 December at 14:00. The sun cleared the massif at 09:11, passed over Mont Blanc around noon and goes down on the far horizon at 16:53; the moon, at its first quarter, stands on the left, toward the Grandes Jorasses. The image follows the light or dark mode of the page.*

> Community project — not affiliated with or endorsed by the U.S. Geological Survey, Mapzen or Amazon Web Services.

## Use cases

In a valley or at the foot of a mountain, the sun reaches the home long after sunrise and leaves it long before sunset, sometimes by hours in winter. With this integration, Home Assistant can:

- Show the mountains around the home on a dashboard, as they stand, with the sun and the moon at their current place, faded while they are behind the relief, and the course the sun follows today.
- Tell when the sun clears the ridge in the morning and goes behind it in the evening, as timestamp sensors usable in automations: open the shutters when the sun reaches the home, turn the lights on when it leaves.
- Drive awnings, blinds or heating from whether the sun is actually visible from the home, rather than merely above the astronomical horizon.
- Show the moon rising above the ridge, with its phase and the tilt of its crescent as seen from home, and know when it clears the ridge and goes behind it.
- Compare the seasons: the course of the sun over the relief shows how much of the day the mountains take away.
- By the sea, see whether the sun sets into the water or behind a headland across the bay, the open sea drawn as a flat horizon.
- South of the equator, follow the sun across the northern sky: an entry created there starts with a frame facing north.
- Lay your own sun and moon icons over the relief, going down behind the ridge as the bodies set, or make the drawn sun and moon tappable.

![Winter solstice: a low course of the sun over the Mont Blanc massif, between 09:13 and 16:55](https://raw.githubusercontent.com/svalsemey/hassio-ridgeline/main/docs/images/winter_solstice.svg)

![Summer solstice: a high course of the sun over the Mont Blanc massif, between 05:59 and 21:29](https://raw.githubusercontent.com/svalsemey/hassio-ridgeline/main/docs/images/summer_solstice.svg)

*The same summit at 12:00 on the winter and summer solstices, in a frame from 45° to 315° and from −6° to 70°: the sun shines there from 09:13 to 16:55 in December, and from 05:59 to 21:29 in June.*

![Seaside: the sun setting half hidden behind the Esterel across the Baie des Anges, seen from the Castle Hill of Nice, with the moon rising in the east](https://raw.githubusercontent.com/svalsemey/hassio-ridgeline/main/docs/images/seaside.svg)

*Nice, from the Castle Hill (43.695, 7.281), 75 m above the sea, at 16:51 on the winter solstice, in a frame facing south from 60° to 300° and from −3° to 30°: the open sea draws a flat horizon just below 0°, lowered by the height of the hill, and the sun goes down behind the Esterel, about 45 km away across the bay.*

![Southern Hemisphere: the low winter sun over Queenstown, New Zealand, in a frame facing north, between 10:18 and 14:47](https://raw.githubusercontent.com/svalsemey/hassio-ridgeline/main/docs/images/southern.svg)

*Queenstown, New Zealand, from the shore of Lake Wakatipu (−45.034, 168.660), at 12:45 on 21 June, the winter solstice of the Southern Hemisphere, in a frame facing north from 240° to 120° and from −4° to 36°: the sun runs from right to left, low over the northern sky, clears Queenstown Hill at 10:18 and goes behind Bob's Peak at 14:47.*

Ready-to-use cards and automations are given in [Examples](#examples).

## Features

- Image entity serving an SVG panorama for a picture-elements card, computed from the 1 arc-second SRTM elevation data (about 30 m):
  - the skyline, the silhouettes of the nearer ridges seen against it, and the spurs, gullies and slope breaks of the foreground, with strokes getting thinner and fainter with the distance;
  - the sun, a disc as wide as the moon, orange while its upper limb clears the ridge, grey while it is hidden behind the relief, light grey below the astronomical horizon;
  - its course of the day as a dotted line, with a dot at each full hour, and the times of the first ridge rise and the last ridge set of the day as labels, each centred above an arrow whose tail (↑, rise) or tip (↓, set) points at the ridge crossing, placed clear of the sun and of each other: at a shaded site where the sun shows up only briefly, the label of the higher crossing goes above the other one, its arrow stretched down to the ridge; the course and the times can each be left out;
  - the moon with its exact phase and the orientation of its lit side as seen from the location, computed from the positions of the sun and the moon;
  - whatever lies behind the relief is drawn faded;
  - the relief, the course and the times each in blue gray, in the primary or secondary text color of the default Home Assistant theme, light or dark following the dark mode of the dashboard, or in a custom color, the relief lines in 10 weights, and the sun and the moon from 2 to 10° wide, 5° by default for a disc easy to see and to tap, ten times as wide as in the sky, or left out for icons of your own; labels kept at the size of the state labels of a card whatever its width, markers enlarged on narrow screens.
- Two more images, disabled by default: the relief alone and the sky overlay alone, for a layered card that downloads the relief once (see [Examples](#examples)).
- Sensors: ridge rise and ridge set of the sun and of the moon for the day, apparent elevation of the relief toward the sun and toward the moon, altitude of the ground at the location and of the observer.
- Sensors placing the sun and the moon on the images, disabled by default: their position in percent of the images, the share hidden behind the ridge and the tilt of a moon phase picture, to lay icons of your own over the images or make the drawn sun and moon tappable (see [Dashboard examples](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/dashboards.md)).
- Binary sensors: sun visible and moon visible above the relief.
- Config flow in successive dialogs: the location, a progress bar while the elevation tiles download, the observer height with the altitude of the ground found there, the sun and moon entities, then the appearance of the images; reconfiguration through the same dialogs, and options for the frame, the appearance and a visibility margin for the binary sensors.
- No position computed twice: the current sun and moon come from the entities that already compute them for the rest of Home Assistant, so the images, the sensors, the dashboards and the automations always agree (see [Sources of the sun and the moon](#sources-of-the-sun-and-the-moon)).
- Source entities followed when they are renamed in Home Assistant.
- Computed locally: the tiles are downloaded once and cached, and the relief is computed once per location and frame, then stored.
- Diagnostics download with the location rounded to about 11 km, and repair issues for a missing or disabled source entity or a failed relief computation.
- Translations in 27 languages (see [Translations](#translations)).
- iot_class: calculated

## Requirements

- Home Assistant 2026.11+
- Python 3.14+ (required by Home Assistant)
- numpy >=2.0 (installed automatically by Home Assistant)
- Entities publishing the azimuth and the elevation of the sun, as sensors, input numbers or numbers: the *Solar azimuth* and *Solar elevation* sensors of the [Sun](https://www.home-assistant.io/integrations/sun/) integration are the natural choice. They are disabled by default: enable them on the *Sun* device page (Settings → Devices & services → Sun).
- Optionally, entities publishing the azimuth, the elevation and the tilt of the moon: [Moon Astro](https://github.com/svalsemey/hassio-moon-astro) provides all three, enabled by default, along with the phase used by the [dashboard examples](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/dashboards.md). The [Moon](https://www.home-assistant.io/integrations/moon/) integration of Home Assistant only provides the phase, not the position of the moon.
- Internet access to Amazon S3 for the first download of the elevation tiles, and disk space to keep them (see [Known limitations](#known-limitations)).

<!-- ha-marketplace:exclude-start -->
## Installation

### Marketplace

Ridgeline is part of the default catalog of the Marketplace:

1. Go to Settings → Marketplace and search for **Ridgeline**.
2. Open **Ridgeline** and install it; its setup starts right away.

Or use this link to go directly to the repository in the Marketplace:

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=svalsemey&repository=hassio-ridgeline&category=integration)

### Manual
1. Copy the `custom_components/ridgeline` directory into your Home Assistant `config/custom_components` folder.
2. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Configuration

No YAML configuration is required; everything is handled via the config flow.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ridgeline)

Step overview:
1. Observer location
   - **Observer location**: the point the panorama is seen from, the home location of Home Assistant by default. The images of this page are drawn from 45.934, 6.838, the summit of Le Brévent above Chamonix, facing the north face of Mont Blanc.
2. Elevation data (download)
   - The elevation tiles covering 100 km around the location are downloaded, with a progress bar advancing as each tile is stored; tiles already in the cache are reused. The altitude of the ground at the location is then read from them.
   - When the download fails, the location dialog shows again with an error; submitting it retries, keeping the tiles already downloaded.
3. Observer height
   - The dialog shows the altitude of the ground at the location, as read in the elevation data: the value of the *Ground altitude* sensor. Where the data has a gap at the location, it shows the elevation of Home Assistant instead, which the relief then stands on. An altitude far from the known altitude of the place, away from a summit or a cliff, points to a wrong location: close the dialog and start again.
   - **Observer height**: height of the eyes above this ground, from 0 to 500 m, 2 m by default. Raise it for an upper floor or a terrace: the higher the observer, the more relief shows above the nearby slopes.
4. Sun and moon
   - **Sun azimuth** and **Sun elevation** (required): degrees from north clockwise, and apparent elevation in degrees, such as `sensor.sun_solar_azimuth` and `sensor.sun_solar_elevation`.
   - The moon is optional, as the dialog says before its fields: leave them empty to draw the sun alone. The [Moon Astro](https://github.com/svalsemey/hassio-moon-astro) integration provides the three moon sensors, `sensor.moon_astro_azimuth`, `sensor.moon_astro_elevation` and `sensor.moon_astro_tilt`; if it is not installed yet, add the moon later with **Reconfigure**.
   - **Moon azimuth** and **Moon elevation** (both or none): without them, the moon, its sensor and its binary sensor are left out, and a reconfiguration clearing them removes these entities.
   - **Moon tilt** (requires the moon azimuth and elevation): clockwise rotation of a phase picture lit on the right while the moon waxes, as published by the *Tilt* sensor of Moon Astro. It is redundant: the orientation of the lit side is computed from the positions of the sun and the moon, and the tilt entity, when configured, takes precedence.
5. Appearance
   - The color scheme, the colors of the relief, of the course of the sun and of the ridge times, the width of the relief lines, whether the sun, its course, its hour dots, the moon and the times are drawn, the size of the sun and the moon, and the time format: the appearance fields of the [options](#options), where they can be changed later. The moon switch only shows when the moon sources are set. Submitting the dialog as it is keeps the defaults.
6. Relief computation
   - The entry is created, and the relief is computed in the background, which takes a few seconds; the entities become available once it is done.

Errors are reported in the dialogs so the input can be corrected: a location needing too many tiles (see [Known limitations](#known-limitations)), a failed download, an observer height out of range, a moon azimuth without elevation or the reverse, a moon tilt without the moon position. The flow aborts when an entry already exists for the same location, including one created by another flow during the later steps.

Afterwards:
- **Reconfigure**: change the location, the observer height or the source entities, through the same dialogs pre-filled with the current values: the location, the download of the missing tiles, the observer height with the ground altitude, then the sun and the moon. The entry is reloaded once the last dialog is submitted; a new location or observer height recomputes the relief.
- **Configure**: change the [options](#options); the entry is reloaded.
- **Download diagnostics**: available on the integration entry (see [Security and privacy](#security-and-privacy)).

### Sources of the sun and the moon

> [!IMPORTANT]
> Ridgeline never computes the current position of the sun or of the moon: it reads it from the source entities, which already compute it for the rest of Home Assistant, and places it against the relief. A system needs a single azimuth and a single elevation for each body, shared by Ridgeline, the dashboards and the automations, which never disagree: the sun drawn on the image, *Sun visible* and an automation reading the same elevation all see the sun at the same place.

- With the [Sun](https://www.home-assistant.io/integrations/sun/) integration and [Moon Astro](https://github.com/svalsemey/hassio-moon-astro) as sources, each position is computed once, by these integrations. Do not add template sensors or another integration recomputing the same positions for Ridgeline: they would only bring values slightly different from those of the rest of the system.
- Several Ridgeline entries at home, such as two frames a few meters apart (see [Known limitations](#known-limitations)), share the same source entities: the sun and the moon stand at the same place in their sky.
- Only a Ridgeline far from home, such as a holiday home, needs sources of its own, computed for its location. The Sun integration computes for the home location of Home Assistant, and Moon Astro for the single location of its entry, the home location by default: keep each Ridgeline location within a few kilometers of the location of its sources, which makes no visible difference; farther away, the sun and the moon move by about 1° every 100 km.
- The integration only computes what the sources cannot give: the positions of the sun and the moon at the other times of the day, for the course of the sun and the ridge rise and ridge set times. It does so once per local day, in a fraction of a second in the background (see [Data updates](#data-updates)), and the current sun and moon, their sensors and the binary sensors keep following the sources.
- The orientation of the lit side of the moon comes from the positions of the sun and the moon read from the sources, or from the tilt entity when configured: nothing more is computed for it.

### Options

The options set the frame of the panorama, its appearance and the visibility margin of the binary sensors:

- **Frame**: the azimuths of the left and right edges, 60° to 300° by default, facing south, or 240° to 120°, facing north, for an entry created in the Southern Hemisphere, or a full turn, advised in the tropics (see [Choosing the frame](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/configuration.md#choosing-the-frame)), and the elevations of the bottom and top edges, −6° to 70° by default;
- **Appearance**: the color scheme, automatic, light or dark; the colors of the relief, of the course of the sun and of the ridge times, among the text colors of the default theme, blue gray or a custom color; the width of the relief lines; whether the sun, its course, its hour dots, the moon and the ridge times are drawn; the size of the sun and the moon, in degrees; the time format of the ridge times;
- **Visibility margin**: the height the sun and the moon must clear above the relief for the visible binary sensors, to allow for trees and roofs.

Every option, its default, its range and its effect, the colors of the themes and the geometry of the images, which places an element at an azimuth and an elevation, are detailed in [Options and geometry of the images](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/configuration.md).

## Entities

The entities belong to a service device named after the entry (*Ridgeline* by default). The entity ids below are those created on a Home Assistant in English.

| Entity | Entity id | Description | Disabled by default |
| --- | --- | --- | --- |
| Panorama | `image.ridgeline_panorama` | Relief and sky in one SVG image | No |
| Relief | `image.ridgeline_relief` | Relief alone | Yes |
| Sky overlay | `image.ridgeline_sky_overlay` | Sun, course, labels and moon on a transparent background, to stack over the relief | Yes |
| Sun ridge rise | `sensor.ridgeline_sun_ridge_rise` | First moment of the day the upper limb of the sun clears the relief | No |
| Sun ridge set | `sensor.ridgeline_sun_ridge_set` | Last moment of the day the upper limb of the sun goes behind the relief | No |
| Moon ridge rise | `sensor.ridgeline_moon_ridge_rise` | First moment of the day the upper limb of the moon clears the relief (with the moon sources only) | No |
| Moon ridge set | `sensor.ridgeline_moon_ridge_set` | Last moment of the day the upper limb of the moon goes behind the relief (with the moon sources only) | No |
| Ridge elevation toward the sun | `sensor.ridgeline_ridge_elevation_toward_the_sun` | Apparent elevation of the relief at the azimuth of the sun, in degrees | No |
| Ridge elevation toward the moon | `sensor.ridgeline_ridge_elevation_toward_the_moon` | Apparent elevation of the relief at the azimuth of the moon, in degrees (with the moon sources only) | No |
| Ground altitude | `sensor.ridgeline_ground_altitude` | Altitude of the ground at the location in the elevation data, before the observer height, in meters (diagnostic) | No |
| Observer altitude | `sensor.ridgeline_observer_altitude` | Altitude of the eyes the relief is seen from, the ground altitude plus the observer height, in meters (diagnostic) | No |
| Sun X position on the image | `sensor.ridgeline_sun_x_position_on_the_image` | Centre of the sun on the images, in percent of their width from the left edge | Yes |
| Sun Y position on the image | `sensor.ridgeline_sun_y_position_on_the_image` | Centre of the sun on the images, in percent of their height from the top edge | Yes |
| Sun masking | `sensor.ridgeline_sun_masking` | Share of the height of the sun, at its size on the images, below the skyline toward it, in percent: 0 while it stands clear, 100 once hidden | Yes |
| Moon X position on the image | `sensor.ridgeline_moon_x_position_on_the_image` | Centre of the moon on the images, in percent of their width from the left edge (with the moon sources only) | Yes |
| Moon Y position on the image | `sensor.ridgeline_moon_y_position_on_the_image` | Centre of the moon on the images, in percent of their height from the top edge (with the moon sources only) | Yes |
| Moon masking | `sensor.ridgeline_moon_masking` | Share of the height of the moon, at its size on the images, below the skyline toward it, in percent (with the moon sources only) | Yes |
| Moon tilt | `sensor.ridgeline_moon_tilt` | Clockwise rotation, in degrees from −180 to 180, turning a moon phase picture, lit on the right while the moon waxes and on the left while it wanes, into the moon as drawn on the images (with the moon sources only) | Yes |
| Sun visible | `binary_sensor.ridgeline_sun_visible` | On while the upper limb of the sun is above the relief, by more than the visibility margin | No |
| Moon visible | `binary_sensor.ridgeline_moon_visible` | On while the upper limb of the moon is above the relief, by more than the visibility margin (with the moon sources only) | No |

- The entity ids derive from the entity names in the language of Home Assistant when the entities were created: in French, `sensor.ridgeline_lever_du_soleil_sur_la_crete`, `binary_sensor.ridgeline_soleil_visible` or `image.ridgeline_calque_du_ciel`, for instance. Entities keep the ids they were created with: `sensor.ridgeline_ridge_rise` for the sun ridge rise created by version 0.0.5 or earlier, or `sensor.ridgeline_sun_x_position` for the position sensors created by version 0.0.7 or earlier. Check them in Settings → Devices & services → Entities.
- The ridge rise and ridge set of the sun refer to the current day in the time zone of Home Assistant: they keep the times of the day until midnight rather than moving to the next day once passed. They are unknown on a day the sun never clears the relief (a deep valley in winter, the polar night) or never goes behind it (the polar day). When the sun crosses the ridge several times, behind a peak for instance, ridge rise is the first appearance and ridge set the last disappearance; the image labels these two crossings only.
- The ridge rise and ridge set of the moon follow the same rules. As the moon rises about 50 minutes later every day, its set often comes before its rise in the day, and about once a month a day has no rise or no set at all: the sensor is then unknown. The integration computes the position of the moon over the day itself, from the lunar theory of Jean Meeus, within about ten seconds of reference ephemerides; the moon sources play no part in it.
- The apparent elevations include the curvature of the Earth and the terrestrial refraction, so they compare directly with the apparent elevation of the sun: a negative value means that the relief stays below the astronomical horizon in that direction, on a summit or by the sea.
- *Ground altitude* is interpolated between the four nearest points of the elevation grid, about 30 m apart, before the observer height is added: compare it with the known altitude of the place to check the location. The grid rounds off summits and narrow ridges: from 45.934, 6.838, the location of the images of this page, it reads 2503 m near the summit of Le Brévent, 2525 m on the map. It is unknown where the elevation data has a gap at the location, the relief then standing on the elevation of Home Assistant.
- *Observer altitude* is the altitude the relief is computed from: the ground altitude plus the observer height, or the elevation of Home Assistant plus the observer height where the elevation data has a gap at the location.
- As diagnostic entities, *Ground altitude* and *Observer altitude* appear under *Diagnostic* on the device page and stay out of the dashboards generated automatically.
- The position, masking and tilt sensors serve dashboards laying their own icons over the images, or invisible frames over the drawn sun and moon to make them tappable: enable them only for such a card (see [Dashboard examples](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/dashboards.md)). The positions are those of the bodies as the images draw them, or would draw them while their drawing is turned off; they are unknown while the body is outside the frame, and the vertical position of a body partly in the frame may fall slightly below 0 or above 100. The masking refers to the size of the options, drawn or not. The moon tilt needs the sun sources too, and follows the *Moon tilt* source when one is configured.
- While a sun source is unavailable or not numeric, the image shows the relief and the course without the sun and the moon, and *Ridge elevation toward the sun* and *Sun visible* are unknown; the sun ridge rise and set, computed by the integration, stay known. The same goes for the moon sources and the moon entities.
- The images, sensors and binary sensors are unavailable until the relief is computed.

## Examples

The cards and automations use the entity ids created on a Home Assistant in English; replace them with your own, listed in Settings → Devices & services → Entities. Each card is a complete card configuration: edit a dashboard, add a *Manual* card and paste it.

### Show the panorama

A picture-elements card showing the panorama, stretched to the width of the card. Further elements, such as state labels, can be placed over it in percentages of the card (see [Geometry of the images](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/configuration.md#geometry-of-the-images)).

<details>
<summary>Example YAML configuration</summary>

```yaml
type: picture-elements
image_entity: image.ridgeline_panorama
elements: []
```

</details>

### More examples

[Dashboard examples](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/dashboards.md), with their complete configuration:

- stack the sky overlay over the relief, to download less on a phone;
- lay your own pictures or Material Design icons over the images, moving with the sun and the moon, turned like the moon seen from home and going down behind the ridge;
- make the drawn sun and moon tappable with invisible frames.

[Automation examples](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/automations.md):

- open the shutters when the sun clears the ridge;
- turn on the lights when the sun goes behind the ridge;
- extend the awning while the sun shines on the terrace.

## Data updates

- Nothing is polled: the image, the sensors and the binary sensors follow the source entities. A change is drawn 60 seconds later, together with every change made meanwhile, such as the azimuth and the elevation written one after the other, so the sun is never drawn with a new azimuth and an old elevation; the sun moves by about a quarter of a degree, 2.5 px of the image, per minute.
- The Sun integration itself updates its position every 2 to 4 minutes by day and every 20 minutes at night, and Moon Astro every 5 minutes by default, so the sun and the moon move on the image at that pace.
- One minute after each full hour, the sky is refreshed even if the sources have not changed. The first refresh of a day, normally one minute after midnight, computes the course of the sun, its hour dots and the ridge rise and ridge set of the sun and of the moon for the new day, in a fraction of a second; where daylight saving time starts at midnight, that day starts at 01:00 and so does its first refresh.
- The relief, and the ground and observer altitudes with it, is computed once per location, observer height and frame, then stored and reused after every restart. It is computed again in the background, in a few seconds, when one of them changes or when an update of the integration changes the computation.
- The position, masking and tilt sensors change with the sky, at the same time as the images, so icons laid over the images move with the drawing.
- The state of an image, the time it last changed, only moves when the drawing actually changes. Dashboards reload an image when it changes and when its access token is renewed, every 5 minutes.
- The elevation tiles are downloaded once, during the setup; afterwards, the integration only downloads a tile again if it is missing from the cache. A setup still waiting for its tiles after 5 seconds, at startup for instance, is retried later while the download goes on in the background, so Home Assistant never waits for it.

## Known limitations

- The elevation data comes mostly from SRTM, which covers the latitudes from 60° N to 56° S; beyond, the tiles are built from other sources, whose detail varies. A location needing more than 16 tiles is refused, which happens from about 68.5° of latitude depending on the longitude, and everywhere from about 70.4°.
- Over the sea, the tiles give the depth of the seabed: the integration raises everything below sea level to it, so the sea shows as a flat surface whose horizon dips just below 0°, by about 0.06° from 4 m above the water. Land below sea level farther away, such as polders or a depression, is drawn at sea level too; from a location below sea level, everything is raised to the ground of the location only, so a basin such as the Dead Sea keeps its floor. The rare directions without any elevation data get a flat horizon at 0°.
- The first download fetches the public tiles covering 100 km around the location: 4 to 13 tiles of one degree within the SRTM coverage, usually 6 to 12 at mid-latitudes, and up to 16 beyond 60° of latitude. Each weighs up to 18 MB to download (less over flat land or the sea) and 26 MB once unpacked: up to about 290 MB to download and 420 MB of disk space at most per location, usually 150 to 320 MB, in the cache folder of Home Assistant (`.cache/ridgeline` in the configuration folder), which backups leave out: after restoring a backup on another machine, the tiles are downloaded again. The cache only keeps the tiles of the configured locations: those of a previous location are deleted at the next setup after a reconfiguration.
- The frame follows the hemisphere of the location only when the entry is created: a reconfiguration moving the location across the equator keeps the frame, to be turned in the options.
- One entry per location: a second frame of the same place, such as a full turn next to a south-facing frame, needs a location a few meters away, which makes no visible difference and shares the tiles.
- Computing the relief takes about half a second on a desktop computer and several seconds on a small single-board computer; the entities stay unavailable meanwhile.
- SRTM describes the ground at a resolution of about 30 m, as measured in 2000: buildings, trees and reliefs narrower than that are not drawn.
- The relief is searched up to 100 km away: farther summits, rarely visible above the nearer ridges, are not drawn.
- The moon elevation published by Moon Astro does not include the atmospheric refraction, unlike the sun elevation of the Sun integration: near the horizon, the moon is drawn about half a degree lower than it appears.
- The ridge rise and ridge set of the sun and of the moon, and the course of the sun, are computed by the integration for the configured location, while the current sun and moon come from the sources (see [Sources of the sun and the moon](#sources-of-the-sun-and-the-moon)). *Moon visible* follows the moon sources: with the elevation of Moon Astro, which leaves out the refraction, it turns on a few minutes after the moon ridge rise and off a few minutes before the moon ridge set.
- The color scheme *Automatic* follows the dark mode of the dashboard in Chrome, Edge and Firefox. Safari and the companion app on Apple devices follow the dark mode of the device instead, and before Safari 27 (iOS 27 on iPhone and iPad) they always or sometimes keep the light mode colors while the device is in dark mode, so the lines can change from one load of the image to the next. Choose *Light* or *Dark* in the options to force a palette.
- An image cannot read the colors of the dashboard theme: the theme colors are those of the default Home Assistant theme, so a custom theme is not followed. Choose custom colors to match it.
- An image cannot use the icons of the dashboard either: icons of your own are laid over the images by the card, with the position sensors and [card-mod](https://github.com/thomasloven/lovelace-card-mod), a community card that picture-elements needs to place an element from the state of an entity.
- Nor can an image load the fonts of the dashboard: the ridge times use Roboto, the font of Home Assistant, where the device has it, and the system font otherwise, such as Segoe UI on Windows or San Francisco on Apple devices, whose letters can look slightly larger than those of the cards. Their size follows the width of the card by steps, within 2.5% of the 14 px of the state labels.
- The masking cuts an icon along a horizontal line, at the height of the skyline toward the centre of the body: across a steep slope, the cut does not follow the ridge, whereas the drawn sun and moon fade exactly along it.

## Security and privacy

- The location stays in Home Assistant: the relief, the course of the sun and the image are computed locally, with no account, API key or cloud service.
- The only network traffic is the download of the elevation tiles from the public bucket of the Registry of Open Data on AWS (Amazon S3). The requests carry the names of the one-degree tiles covering 100 km around the location, about 111 × 79 km each at 45° of latitude, and the IP address of Home Assistant, as any download: together, they place the location within a few tens of kilometers at best. Nothing else leaves Home Assistant.
- The SVG images hold only numbers, colors built from integers and escaped text: no script, no link to another site and no entity name, so they are safe to open in a browser tab of Home Assistant.
- A panorama shows the skyline of the location, which can be matched against elevation data to find the place, and the *Ground altitude* and *Observer altitude* sensors narrow it down to a contour line: share screenshots knowingly.
- The diagnostics file is only generated when you download it and only leaves your machine if you share it:
  - the latitude and longitude are rounded to 0.1°, about 11 km of latitude, and the observer altitude to 100 m;
  - the current positions of the sun and the moon, and the elevations of the relief toward them, are rounded to 0.1°: published precisely along with the time, they would locate the observer within meters, on the principle of celestial navigation. For the same reason, the places of the sun and the moon on the images, which the position sensors give precisely, are left out;
  - it also holds the options, the source entity ids and the status of each (numeric, not numeric, unavailable, unknown or missing, without its value), the relief statistics (whether the elevation data covers the location, tiles used, data gaps, lines drawn, computation time, sizes), the status of the last update and the number of ridge crossings of the sun and of the moon of the day, but no tile names;
  - the sections added by Home Assistant describe the installation (versions, operating system, time zone, other custom integrations): review the file before posting it publicly.
- The logs never contain the precise location.

## Troubleshooting

- Setup failing at the download step:
  - Home Assistant must reach `s3.amazonaws.com` over HTTPS: check the firewall, a proxy or a DNS filter. From the machine running Home Assistant, this command must print `HTTP/1.1 200 OK`:

    ```shell
    curl -sI https://s3.amazonaws.com/elevation-tiles-prod/skadi/N45/N45E006.hgt.gz | head -n 1
    ```
  - An error with the HTTP status 403 or 404: a proxy or a filter refuses the request, or the bucket has moved; the tiles are never replaced by a flat relief.
  - Submit the form again to retry: the tiles already downloaded are kept, so a slow or interrupted connection gets there in several attempts.
  - An error about too many tiles: the location lies too far north or south (see [Known limitations](#known-limitations)).
- Entities unavailable:
  - Right after the setup, the relief is being computed: wait a few seconds.
  - Repair issue about the relief computation: the elevation data could not be used; the logs tell why. Reload the entry to try again, or delete `.cache/ridgeline` in the configuration folder to download the tiles again first.
  - When Home Assistant starts while the tiles are unreachable or still downloading and no relief is stored, the setup is retried automatically.
- Renaming a source entity needs nothing: the entry follows the new entity id and reloads.
- Repair issue about a missing source entity: a configured source entity no longer exists, after the removal of its integration for instance, or it is disabled. Enable it, or select another entity with *Reconfigure*.
- Sun missing from the image, sun sensors unknown: the sun source entities are unavailable or not numeric. The *Solar azimuth* and *Solar elevation* sensors of the Sun integration are disabled by default; enable them.
- Ridge rise or ridge set unknown: the sun or the moon does not cross the relief that way on that day, which happens about once a month for the moon (see [Entities](#entities)).
- Relief not matching the view: compare the *Ground altitude* sensor with the known altitude of the place. A gap of more than a few tens of meters, away from a summit or a cliff, points to a wrong location, such as a point on the opposite slope; correct it with *Reconfigure*.
- Lines and times switching between dark and light from one refresh to the next, in Safari or the companion app on Apple devices: a bug of their rendering engine, fixed in Safari 27 and iOS 27 (see [Known limitations](#known-limitations)); update the system, or choose *Light* or *Dark* as color scheme in the options.
- Lines or times too dark or too light for the dashboard, or not matching a custom theme: choose the color scheme, the other theme color or a custom color in the options.
- Icon of your own missing, or stuck in the top left corner of the card: its position sensors are disabled by default, enable them; check that card-mod is installed and that the entity ids of the card are yours.
- Icon of your own off the relief: the card must not set `aspect_ratio`, which crops the image; after a change of the frame or of the size, compute the widths of the icons again (see [Dashboard examples](https://github.com/svalsemey/hassio-ridgeline/blob/main/docs/dashboards.md#before-you-start)).
- Logs:
  - Enable debug logging for the integration to assist diagnosis.
  - Before the integration is configured, enable it from Developer tools → Actions, with the `logger.set_level` action and the data `custom_components.ridgeline: debug`, then retry the setup and download the log from Settings → System → Logs → ⋮ → *Download full log*.
- Reporting a problem:
  - Download the diagnostics (Settings → Devices & services → Ridgeline → ⋮ → *Download diagnostics*) and attach the file to the issue; the location is rounded (see [Security and privacy](#security-and-privacy)).

Example logger configuration in Home Assistant:
```yaml
logger:
  default: info
  logs:
    custom_components.ridgeline: debug
```

## Removing the integration

1. Go to Settings → Devices & services → Ridgeline.
2. Open the ⋮ menu of the entry and select *Delete*.

The device, the entities and the stored relief of the entry are removed; the tile cache is deleted along with the last Ridgeline entry. To uninstall the integration itself, remove it from the Marketplace, or delete `custom_components/ridgeline` for a manual installation, and restart Home Assistant.

## Translations

Includes 27 languages: Arabic, Chinese (Simplified), Czech, Danish, Dutch, English, Finnish, French, German, Greek, Hebrew, Hindi, Hungarian, Italian, Japanese, Korean, Norwegian Bokmål, Polish, Portuguese, Romanian, Russian, Slovak, Slovenian, Spanish, Swedish, Turkish and Ukrainian. Key UI strings cover:
- Setup, download progress, appearance and reconfiguration
- Options (frame, appearance, visibility margin)
- Errors, repair issues and exceptions
- Entity names

## Credits

- Elevation data: SRTM data courtesy of the U.S. Geological Survey, served as the [Mapzen terrain tiles](https://github.com/tilezen/joerd) (Skadi format) of the [Registry of Open Data on AWS](https://registry.opendata.aws/terrain-tiles/); the complete attribution of their sources is in the [Joerd documentation](https://github.com/tilezen/joerd/blob/master/docs/attribution.md).
- Course of the sun: [Astral](https://github.com/sffjunkie/astral), shipped with Home Assistant.
- Position of the moon: the lunar theory ELP-2000/82 as truncated by Jean Meeus in *Astronomical Algorithms* (2nd edition, Willmann-Bell, 1998), chapter 47.
- Relief model: the approach of the original `horizon_profile` script, marching rays from the observer and keeping the highest apparent elevation, corrected for the curvature of the Earth and the terrestrial refraction, then drawing the skyline, the nearer crests and the foreground spurs and gullies with strokes fading with the distance.
- Images of this page: drawn by the integration itself, from the same elevation data.
- Home Assistant community and reviewers

## License

MIT — see [LICENSE](./LICENSE).
