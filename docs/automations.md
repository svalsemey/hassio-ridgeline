# Automation examples

These automations complete the [Examples](../README.md#examples) section of the README. They use the entity ids created on a Home Assistant in English, a shutter named *Living room shutter*, a light named *Living room* and an awning named *Terrace awning*: replace them with your own, listed in Settings → Devices & services → Entities.

Each automation is complete: create a new automation, open the ⋮ menu, select *Edit in YAML* and paste it.

## Open the shutters when the sun clears the ridge

Open the shutters as the sun reaches the home rather than at sunrise.

- **Trigger**: Time: at *Ridgeline Sun ridge rise*
- **Action**: Cover: Open on *Living room shutter*

<details>
<summary>Example YAML configuration</summary>

```yaml
alias: "Open the shutters when the sun clears the ridge"
triggers:
  - trigger: time
    at: sensor.ridgeline_sun_ridge_rise
actions:
  - action: cover.open_cover
    target:
      entity_id: cover.living_room_shutter
```

</details>

## Turn on the lights when the sun goes behind the ridge

Turn on the living room light 15 minutes after the sun goes behind the ridge, when the room starts getting dark.

- **Trigger**: Time: at *Ridgeline Sun ridge set*, with an offset of 15 minutes
- **Action**: Light: Turn on *Living room*

<details>
<summary>Example YAML configuration</summary>

```yaml
alias: "Turn on the lights when the sun goes behind the ridge"
triggers:
  - trigger: time
    at:
      entity_id: sensor.ridgeline_sun_ridge_set
      offset: "00:15:00"
actions:
  - action: light.turn_on
    target:
      entity_id: light.living_room
```

</details>

## Extend the awning while the sun shines on the terrace

Extend the awning while the sun is above the relief and faces the terrace, here from the south-east to the west, and retract it otherwise.

- **Triggers**: *Ridgeline Sun visible* turns on or off, or the *Solar azimuth* rises above 150° or above 270°
- **Action**: if *Ridgeline Sun visible* is on and the *Solar azimuth* is between 150° and 270°, open *Terrace awning*; otherwise, close it

<details>
<summary>Example YAML configuration</summary>

```yaml
alias: "Extend the awning while the sun shines on the terrace"
triggers:
  - trigger: state
    entity_id: binary_sensor.ridgeline_sun_visible
    to:
      - "on"
      - "off"
  - trigger: numeric_state
    entity_id: sensor.sun_solar_azimuth
    above: 150
  - trigger: numeric_state
    entity_id: sensor.sun_solar_azimuth
    above: 270
actions:
  - if:
      - condition: state
        entity_id: binary_sensor.ridgeline_sun_visible
        state: "on"
      - condition: numeric_state
        entity_id: sensor.sun_solar_azimuth
        above: 150
        below: 270
    then:
      - action: cover.open_cover
        target:
          entity_id: cover.terrace_awning
    else:
      - action: cover.close_cover
        target:
          entity_id: cover.terrace_awning
```

</details>
