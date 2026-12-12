# Dashboard examples

These cards complete the [Examples](../README.md#examples) section of the README. They use the entity ids created on a Home Assistant in English: replace them with your own, listed in Settings → Devices & services → Entities.

Each card is a complete card configuration: edit a dashboard, add a *Manual* card and paste it.

- [Show the panorama](#show-the-panorama)
- [Stack the sky overlay over the relief](#stack-the-sky-overlay-over-the-relief)
- [Lay your own icons over the images](#lay-your-own-icons-over-the-images)
  - [Your own pictures](#your-own-pictures)
  - [Material Design icons](#material-design-icons)
  - [Hide the part behind the ridge](#hide-the-part-behind-the-ridge)
- [Make the drawn sun and moon tappable](#make-the-drawn-sun-and-moon-tappable)

## Show the panorama

A picture-elements card showing the panorama, stretched to the width of the card. Further elements, such as state labels, can be placed over it in percentages of the card (see [Geometry of the images](configuration.md#geometry-of-the-images)).

<details>
<summary>Example YAML configuration</summary>

```yaml
type: picture-elements
image_entity: image.ridgeline_panorama
elements: []
```

</details>

## Stack the sky overlay over the relief

The panorama changes with every move of the sun, so dashboards download all of it again each time. Stacking the sky overlay, a few kilobytes, over the relief, which only changes with the settings, roughly halves this traffic by day, which matters on a phone or a slow connection; it saves little at night, as dashboards download every image again when its access token is renewed, every 5 minutes. Enable the *Relief* and *Sky overlay* entities first, both disabled by default.

- **Card image**: *Relief*, stretched to the width of the card
- **Element**: an image showing *Sky overlay*, set to the full width of the card from its top left corner, so that both images match exactly, and letting taps and long presses through

<details>
<summary>Example YAML configuration</summary>

```yaml
type: picture-elements
image_entity: image.ridgeline_relief
elements:
  - type: image
    image_entity: image.ridgeline_sky_overlay
    tap_action:
      action: none
    hold_action:
      action: none
    style:
      left: 0%
      top: 0%
      width: 100%
      transform: none
      pointer-events: none
```

</details>

## Lay your own icons over the images

The integration draws the sun and the moon itself, but either can be left out of the images and replaced by your own icon: a picture of yours or a Material Design icon, moving with the body over the relief, turned like the moon seen from home and hidden as the body goes behind the ridge.

### Before you start

1. In the options of the entry (Settings → Devices & services → Ridgeline → **Configure**), turn off **Show the sun**, **Show the moon** or both, for the bodies you replace. Keep the **Size of the sun and the moon** you want: the masking sensors refer to it.
2. Enable the sensors the cards use, disabled by default: in Settings → Devices & services → Entities, search for *Ridgeline*, then open *Sun X position on the image*, *Sun Y position on the image* and *Sun masking*, and for the moon *Moon X position on the image*, *Moon Y position on the image*, *Moon masking* and *Moon tilt*, select ⚙ and turn on **Enabled**. They get their first value within a minute.
3. Install [card-mod](https://github.com/thomasloven/lovelace-card-mod) from the Marketplace (category *Dashboard*). A picture-elements card places its elements at fixed positions only; card-mod lets each element read its position from the sensors, through a template rendered by Home Assistant.
4. For the phase of the moon, install [Moon Astro](https://github.com/svalsemey/hassio-moon-astro) from the Marketplace, which provides `sensor.moon_astro_phase` along with the azimuth, the elevation and the tilt of the moon that Ridgeline reads as sources: a single integration then feeds both Ridgeline and the cards. The [Moon](https://www.home-assistant.io/integrations/moon/) integration of Home Assistant also has a phase sensor, with the same states, but not the position of the moon.

Each element of the cards below works the same way:

- picture-elements centres an element on its `left` and `top` position: the card-mod style sets them to the *X position* and *Y position* sensors, in percent of the card, so the centre of the icon follows the centre of the body;
- the element is hidden while the sensors are unknown, when the body is outside the frame or its sources are unavailable;
- its width is given in percent of the card, so it follows the width of the card like the image.

The width of an icon in percent of the card is its diameter in degrees divided by the width of the frame in degrees, 360 for a full turn, times 100 (see [Geometry of the images](configuration.md#geometry-of-the-images)). For the default frame, 240° wide, and the default size of 5°:

| Icon | Diameter | Width in % of the card |
| --- | --- | --- |
| Sun picture filling its square | 5° | 2.08% |
| Moon picture filling its square | 5° | 2.08% |
| `mdi:white-balance-sunny`, whose drawing fills 22/24 of its box | 5.45° | 2.27% |
| Moon phase icons, whose disc fills 20/24 of their box | 6° | 2.5% |

For another size, multiply these widths by the size divided by 5; for another frame, by 240 divided by the width of the frame in degrees. Do not set `aspect_ratio` on the card: it would crop the image, and the icons would no longer match the relief.

### Your own pictures

Square pictures of your choice, with a transparent background and the body filling the square, such as PNG or SVG files:

- `sun.png` for the sun;
- one picture per phase of the moon, named after the states of `sensor.moon_astro_phase`: `new_moon.png`, `waxing_crescent.png`, `first_quarter.png`, `waxing_gibbous.png`, `full_moon.png`, `waning_gibbous.png`, `last_quarter.png` and `waning_crescent.png`. The waxing phases must be lit on the right and the waning ones on the left, as moon pictures usually are; the *Moon tilt* sensor turns them as the moon stands in your sky, in the Southern Hemisphere too.

Copy them into a `www/ridgeline` folder of the Home Assistant configuration folder, which serves them as `/local/ridgeline/…`; restart Home Assistant if the `www` folder did not exist before.

- **Card image**: *Panorama*, stretched to the width of the card
- **Sun**: an image element showing `sun.png`, 2.08% of the card wide, placed by *Sun X position on the image* and *Sun Y position on the image*, turned grey while *Sun visible* is off, letting taps through
- **Moon**: an image element showing the picture of the current phase, 2.08% of the card wide, placed by *Moon X position on the image* and *Moon Y position on the image* and turned by *Moon tilt*, letting taps through

<details>
<summary>Example YAML configuration</summary>

```yaml
type: picture-elements
image_entity: image.ridgeline_panorama
elements:
  - type: image
    entity: binary_sensor.ridgeline_sun_visible
    image: /local/ridgeline/sun.png
    aspect_ratio: "1"
    tap_action:
      action: none
    hold_action:
      action: none
    style:
      width: 2.08%
      pointer-events: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_sun_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_sun_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
  - type: image
    entity: sensor.moon_astro_phase
    image: /local/ridgeline/full_moon.png
    state_image:
      new_moon: /local/ridgeline/new_moon.png
      waxing_crescent: /local/ridgeline/waxing_crescent.png
      first_quarter: /local/ridgeline/first_quarter.png
      waxing_gibbous: /local/ridgeline/waxing_gibbous.png
      full_moon: /local/ridgeline/full_moon.png
      waning_gibbous: /local/ridgeline/waning_gibbous.png
      last_quarter: /local/ridgeline/last_quarter.png
      waning_crescent: /local/ridgeline/waning_crescent.png
    aspect_ratio: "1"
    tap_action:
      action: none
    hold_action:
      action: none
    style:
      width: 2.08%
      pointer-events: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_moon_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_moon_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
        hui-image {
          rotate: {{ states('sensor.ridgeline_moon_tilt') | float(0) }}deg;
        }
```

</details>

The sun picture is linked to *Sun visible*: Home Assistant shows the picture of an image element in grey while its entity is off, so the sun turns grey once it goes behind the ridge, like the drawn sun. To make an icon tappable, give it the `tap_action` of your choice, such as `action: more-info` with an `entity`, and remove `pointer-events: none`: the image element then catches the taps on its whole square.

### Material Design icons

The icons of Home Assistant, as on the rest of the dashboard: `mdi:white-balance-sunny` for the sun, orange while it clears the relief and grey behind it, and the icon of the current phase of `sensor.moon_astro_phase` for the moon, in the secondary text color of the theme. An icon is sized by `--mdc-icon-size` rather than by its width: the card is declared as a container, so that `cqw`, one percent of the width of the card, sizes the icons like the image.

- **Card image**: *Panorama*, stretched to the width of the card, declared as a container
- **Sun**: an icon element showing `mdi:white-balance-sunny`, 2.27% of the card wide, placed by *Sun X position on the image* and *Sun Y position on the image*, colored by *Sun visible*
- **Moon**: a state icon element showing the icon of `sensor.moon_astro_phase`, 2.5% of the card wide, placed by *Moon X position on the image* and *Moon Y position on the image* and turned by *Moon tilt*

<details>
<summary>Example YAML configuration</summary>

```yaml
type: picture-elements
image_entity: image.ridgeline_panorama
card_mod:
  style: |
    ha-card {
      container-type: inline-size;
    }
elements:
  - type: icon
    icon: mdi:white-balance-sunny
    tap_action:
      action: none
    hold_action:
      action: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_sun_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_sun_y_position_on_the_image') %}
        :host {
          display: {{ 'flex' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
        ha-icon {
          --mdc-icon-size: 2.27cqw;
          color: {{ '#F9A825' if is_state('binary_sensor.ridgeline_sun_visible', 'on') else '#9E9E9E' }};
        }
  - type: state-icon
    entity: sensor.moon_astro_phase
    state_color: false
    tap_action:
      action: none
    hold_action:
      action: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_moon_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_moon_y_position_on_the_image') %}
        :host {
          display: {{ 'flex' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
        state-badge {
          width: 2.5cqw;
          height: 2.5cqw;
          --mdc-icon-size: 2.5cqw;
          --state-icon-color: var(--secondary-text-color);
          color: var(--secondary-text-color);
          rotate: {{ states('sensor.ridgeline_moon_tilt') | float(0) }}deg;
        }
```

</details>

### Hide the part behind the ridge

The *Sun masking* and *Moon masking* sensors give the share of the height of the body, at its size on the images, below the skyline toward it: 0% while it stands clear of the ridge, 100% once it is hidden. Clipping that share from the bottom of the icon, with `clip-path: inset(0 0 <masking>% 0)`, makes it go down behind the ridge. A faint copy of the icon under it shows the hidden part, as the drawn sun and moon do.

The clip is exact for a picture filling its square, sized as in the table above. This card completes the one of [Your own pictures](#your-own-pictures):

- **Card image**: *Panorama*, stretched to the width of the card
- **Sun**: a faint copy of the sun at 30% opacity, then the sun clipped by *Sun masking*
- **Moon**: a faint copy of the moon at 30% opacity, then the moon clipped by *Moon masking*

<details>
<summary>Example YAML configuration</summary>

```yaml
type: picture-elements
image_entity: image.ridgeline_panorama
elements:
  - type: image
    entity: binary_sensor.ridgeline_sun_visible
    image: /local/ridgeline/sun.png
    aspect_ratio: "1"
    tap_action:
      action: none
    hold_action:
      action: none
    style:
      width: 2.08%
      opacity: 0.3
      pointer-events: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_sun_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_sun_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
  - type: image
    entity: binary_sensor.ridgeline_sun_visible
    image: /local/ridgeline/sun.png
    aspect_ratio: "1"
    tap_action:
      action: none
    hold_action:
      action: none
    style:
      width: 2.08%
      pointer-events: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_sun_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_sun_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
          clip-path: inset(0 0 {{ states('sensor.ridgeline_sun_masking') | float(0) }}% 0);
        }
  - type: image
    entity: sensor.moon_astro_phase
    image: /local/ridgeline/full_moon.png
    state_image:
      new_moon: /local/ridgeline/new_moon.png
      waxing_crescent: /local/ridgeline/waxing_crescent.png
      first_quarter: /local/ridgeline/first_quarter.png
      waxing_gibbous: /local/ridgeline/waxing_gibbous.png
      full_moon: /local/ridgeline/full_moon.png
      waning_gibbous: /local/ridgeline/waning_gibbous.png
      last_quarter: /local/ridgeline/last_quarter.png
      waning_crescent: /local/ridgeline/waning_crescent.png
    aspect_ratio: "1"
    tap_action:
      action: none
    hold_action:
      action: none
    style:
      width: 2.08%
      opacity: 0.3
      pointer-events: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_moon_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_moon_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
        hui-image {
          rotate: {{ states('sensor.ridgeline_moon_tilt') | float(0) }}deg;
        }
  - type: image
    entity: sensor.moon_astro_phase
    image: /local/ridgeline/full_moon.png
    state_image:
      new_moon: /local/ridgeline/new_moon.png
      waxing_crescent: /local/ridgeline/waxing_crescent.png
      first_quarter: /local/ridgeline/first_quarter.png
      waxing_gibbous: /local/ridgeline/waxing_gibbous.png
      full_moon: /local/ridgeline/full_moon.png
      waning_gibbous: /local/ridgeline/waning_gibbous.png
      last_quarter: /local/ridgeline/last_quarter.png
      waning_crescent: /local/ridgeline/waning_crescent.png
    aspect_ratio: "1"
    tap_action:
      action: none
    hold_action:
      action: none
    style:
      width: 2.08%
      pointer-events: none
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_moon_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_moon_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
          clip-path: inset(0 0 {{ states('sensor.ridgeline_moon_masking') | float(0) }}% 0);
        }
        hui-image {
          rotate: {{ states('sensor.ridgeline_moon_tilt') | float(0) }}deg;
        }
```

</details>

The clip applies to the element, which stays level, and the rotation to the picture inside it, so the cut stays horizontal whatever the tilt of the moon.

The Material Design icons leave a margin around their drawing, which the clip must skip. Add this line to the `:host` rule of each icon of [Material Design icons](#material-design-icons), whose boxes are sized as in the table above:

- sun: `clip-path: inset(0 0 {{ 4.17 + 0.9167 * (states('sensor.ridgeline_sun_masking') | float(0)) }}% 0);`
- moon: `clip-path: inset(0 0 {{ 8.33 + 0.8333 * (states('sensor.ridgeline_moon_masking') | float(0)) }}% 0);`

## Make the drawn sun and moon tappable

With the sun and the moon drawn by the integration, invisible frames laid over them make them tappable: a tap on the sun opens the dialog of *Sun visible*, with its history, and a tap on the moon the one of *Moon visible*. Each frame is an image element showing a transparent pixel, placed by the position sensors like an icon. Enable *Sun X position on the image*, *Sun Y position on the image*, *Moon X position on the image* and *Moon Y position on the image* and install card-mod first (see [Before you start](#before-you-start)).

The frames are 1.5 times as wide as the bodies, 3.13% of the card for the default frame and size: the drawn bodies grow 1.5 times on images rendered narrower than 900 px, and a larger frame is easier to tap. The sun and the moon, 5° wide, would leave frames about 12 px wide on a phone 400 px wide, too narrow for a finger: their width, `max(3.13%, 32px)`, keeps them at 3.13% of the card but never narrower than 32 px. The frames are invisible, so a frame wider than its body only widens the area catching the taps around it. Any other action fits, such as `navigate` to another dashboard or `perform-action`.

- **Card image**: *Panorama*, stretched to the width of the card
- **Sun frame**: a transparent image element, 3.13% of the card wide and at least 32 px, placed by *Sun X position on the image* and *Sun Y position on the image*, opening *Sun visible* when tapped
- **Moon frame**: a transparent image element, 3.13% of the card wide and at least 32 px, placed by *Moon X position on the image* and *Moon Y position on the image*, opening *Moon visible* when tapped

<details>
<summary>Example YAML configuration</summary>

```yaml
type: picture-elements
image_entity: image.ridgeline_panorama
elements:
  - type: image
    entity: binary_sensor.ridgeline_sun_visible
    image: "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
    aspect_ratio: "1"
    tap_action:
      action: more-info
    hold_action:
      action: none
    style:
      width: max(3.13%, 32px)
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_sun_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_sun_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
  - type: image
    entity: binary_sensor.ridgeline_moon_visible
    image: "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
    aspect_ratio: "1"
    tap_action:
      action: more-info
    hold_action:
      action: none
    style:
      width: max(3.13%, 32px)
    card_mod:
      style: |
        {% set x = states('sensor.ridgeline_moon_x_position_on_the_image') %}
        {% set y = states('sensor.ridgeline_moon_y_position_on_the_image') %}
        :host {
          display: {{ 'block' if is_number(x) and is_number(y) else 'none' }} !important;
          left: {{ x }}% !important;
          top: {{ y }}% !important;
        }
```

</details>

The drawn moon needs the sun sources too, which give its phase: while they are unknown, the moon is not drawn, but its frame stays in place.
