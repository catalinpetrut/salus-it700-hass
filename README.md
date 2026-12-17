# Salus IT700 (Open API) for Home Assistant

A read-only Home Assistant integration for Salus IT600/IT700 thermostats (for example the
IT700TX with the SAWZ600GW gateway), using the **Salus Open API** that Salus provides under the
EU Data Act.

It reads the thermostat's change history (temperature, setpoint, burner on/off) with the
**exact times Salus recorded**, keeps it permanently, and turns it into sensors and
long-term statistics.

> Not affiliated with Salus. The Open API is read-only, so this integration cannot change
> setpoints or schedules.

## What you get

One device per thermostat with:

| Entity | Notes |
|---|---|
| Temperature, Heating setpoint | normal sensors with history and long-term statistics |
| Heating (binary sensor) | burner on/off, as last reported |
| Heating today, Burner starts today, Last cycle, Average cycle today | computed from the exact burner pulses (local day) |
| Heat delivered today, Gas today (kWh), Gas volume today (m³) | estimates; tune the factors in the options. Gas volume can go on the Energy dashboard |
| History (diagnostic) | newest Salus event; the attribute `properties` holds the last 4 days of raw records, same shape as the API, for custom charts. Not written to the database |

**Long-term statistics with exact times:** every update also writes hourly statistics
`salus_it700:burner_minutes_<serial>` and `salus_it700:gas_energy_<serial>`, built from the
real pulse times, so even 5-minute pulses land in the right hour. Use them in a Statistics
graph card or ApexCharts `statistics:`.

**Permanent archive:** the Salus cloud only keeps about 4 days. The integration stores every
event in Home Assistant's `.storage` (about 400 days), so the history survives the cloud's
limit and is included in Home Assistant backups.

## Install

### HACS (custom repository)

1. HACS → ⋮ → **Custom repositories** → add this repository's URL, type **Integration**.
2. Install **Salus IT700 (Open API)** and restart Home Assistant.

### Manual

Copy `custom_components/salus_it700` into your `/config/custom_components/` and restart.

## Set up

Settings → Devices & services → **Add integration** → *Salus IT700 (Open API)*, then enter:

- your Salus account email and password
- the **device code**, as used by the Open API, e.g.
  `SAWZ600GW-0011223344AA-IT700TX-0011223344556677` (gateway + thermostat)

**Options** (Configure): update interval (default 5 min, minimum 2), hours of history to
fetch on start or after a gap (default 96), heat per burner-minute (default 0.08 kWh, about 4.8 kW), boiler
efficiency (0.95), gas energy per m³ (10.6 kWh).

## API use

Each update normally makes **one request**: it asks only for events since the previous
fetch (minus 1 hour of overlap, for records Salus adds late). The token is reused and a
login happens only when it expires. At the default 5 minutes that is about 12 requests per
hour; the API allows about 100.

On start, and after a gap of more than 1 hour (HA offline, cloud outage), it fetches the
full window again (default 96 hours, about what the Salus cloud keeps), so the gap is filled
automatically. On HTTP 429
the integration slows down automatically and shows a Repairs notice until it recovers.

## Using the history attribute in ApexCharts

```yaml
- entity: sensor.salus_it700tx_history
  name: Burner
  type: area
  curve: stepline
  data_generator: |
    const recs = (entity.attributes.properties?.running_state?.records) || [];
    return recs.map(r => [new Date(r.at).getTime(), r.value && r.value.heating ? 1 : 0]);
```

## Development

```bash
pip install pytest-homeassistant-custom-component
pytest -q
```

The tests replay a real 4-day export (`tests/fixtures/history_sample.json`).

## License

MIT
