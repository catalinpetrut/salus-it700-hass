# Salus IT700 (Open API) for Home Assistant

A read-only Home Assistant integration for Salus thermostats, using the **Salus Open API**
that Salus provides under the EU Data Act.

It reads the thermostat's change history (temperature, setpoint, burner on/off) with the
**exact times Salus recorded**, keeps it permanently, and turns it into sensors and
long-term statistics.

## Supported devices

| Device | Status |
|---|---|
| IT700TX thermostat with SAWZ600GW gateway | **Tested**, used daily |
| Other Salus thermostats on the Open API (IT600 family, other gateways) | **Untested.** May work if the API reports `current_temperature`, `heating_setpoint` and `running_state`; otherwise some sensors stay *unknown*. Please open an issue with the **Download diagnostics** file |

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

## How it works

```mermaid
flowchart TD
    cloud["Salus cloud (Open API)<br/>keeps ~4 days"]
    subgraph ha["Salus IT700 integration (inside Home Assistant)"]
        timer["Timer<br/>every 5 min"] --> fetch["Fetch<br/>since last fetch − 1 h"]
        full["Full fetch: 96 h<br/>on start or after a gap > 1 h"] -.-> fetch
        fetch --> archive["Archive in .storage<br/>kept ~400 days, in backups"]
        archive --> compute["Compute<br/>burner pulses, heat, gas"]
    end
    cloud --> fetch
    compute --> entities["Entities<br/>temperature, setpoint, heating, today's totals"]
    compute --> stats["Long-term statistics<br/>exact hourly burner minutes and gas"]
    compute --> hist["History attribute<br/>last 4 days, for custom charts"]
```

Everything shown in Home Assistant is calculated from the local archive, so restarts and
cloud outages shorter than ~4 days leave no gaps.

## Install

### HACS (custom repository)

1. HACS → ⋮ → **Custom repositories** → add this repository's URL, type **Integration**.
2. Install **Salus IT700 (Open API)** and restart Home Assistant.

### Manual

Copy `custom_components/salus_it700` into your `/config/custom_components/` and restart.

## Finding your device code

The Open API identifies a thermostat by a **device code** made of the gateway and the
thermostat, each as *model-ID*:

```
SAWZ600GW - 0011223344AA - IT700TX - 0011223344556677
 gateway     gateway MAC   thermostat  thermostat ID
```
(written without the spaces: `SAWZ600GW-0011223344AA-IT700TX-0011223344556677`)

- **Gateway part:** the gateway model (e.g. `SAWZ600GW`) and its MAC address, 12 hex
  characters in capitals, without colons. The MAC is usually printed on the gateway's label.
- **Thermostat part:** the thermostat model (e.g. `IT700TX`) and its
  16-character Zigbee ID.

The login is the same email and password as the **Salus Premium** app / website.

### Get it from the Salus Open API page (no tools needed)

1. Open the API documentation: <https://openapi-eu.salusconnect.io/docs/>
2. **Auth → POST /login** → *Try it out* → enter your email and password → *Execute*.
   Copy the token from the response (the long text after `access_token`/`token`).
3. Click **Authorize** (top right, or any lock icon), paste the token, *Authorize*, *Close*.
4. **Premium Lite → GET /premium-lite/gateways** → *Try it out* → *Execute*.
   Note your gateway's `gateway_code` from the response.
5. **GET /premium-lite/gateways/{gateway_code}/devices** → *Try it out* → paste the gateway
   code → *Execute*. Each thermostat in the response has its **`device_code`**
   (e.g. `SAWZ600GW-0011223344AA-IT700TX-0011223344556677`). That is the code you need.

Optional: **GET /premium-lite/devices/{device_code}** shows the thermostat's current
temperature, setpoint and `running_state`; if those are there, the integration will work
with it.

### Check it before setting up

From a shell with `curl` and `python3` (a Linux PC, WSL on Windows, or Home Assistant's
*Advanced SSH & Web Terminal* add-on), put your code in `DEVICE_CODE` and run:

```bash
API=https://openapi-eu.salusconnect.io
DEVICE_CODE=SAWZ600GW-0011223344AA-IT700TX-0011223344556677
read -p "Salus email: " E; read -sp "Password: " P; echo
TOKEN=$(curl -s "$API/login" -H 'Content-Type: application/json' \
  -d "$(python3 -c 'import json,sys; print(json.dumps({"email":sys.argv[1],"password":sys.argv[2]}))' "$E" "$P")" |
  python3 -c '
import json, sys
def find(o):
    if isinstance(o, dict):
        for k in ("access_token", "token", "id_token", "bearer_token", "jwt"):
            if isinstance(o.get(k), str): return o[k]
        for v in o.values():
            t = find(v)
            if t: return t
print(find(json.load(sys.stdin)) or "")')
[ -n "$TOKEN" ] && echo "Login OK" || echo "Login failed: check email and password"
curl -s -H "Authorization: Bearer $TOKEN" \
  "$API/premium-lite/history/$DEVICE_CODE?$(python3 -c '
from datetime import datetime, timedelta, timezone as tz
n = datetime.now(tz.utc); f = "%Y-%m-%dT%H:%M:%SZ"
print(f"start_date={(n - timedelta(hours=6)).strftime(f)}&end_date={n.strftime(f)}&limit=5")')" |
  head -c 600; echo
```

- **Login OK** and a few records with `"at"`, `"old_value"`, `"value"`: the code is right.
- **Login failed:** wrong email or password (the integration would say *Wrong email or password*).
- **Login OK but an error, 404 or no `properties`:** the device code is wrong (the
  integration would say *Could not reach the Salus cloud, or the device code is wrong*).
  Check capitals, dashes and that the gateway and thermostat parts are in this order.

The password is only read into the shell for this check; nothing is saved.

## Set up

Settings → Devices & services → **Add integration** → *Salus IT700 (Open API)*, then enter:

- your Salus account email and password
- the **device code** (see [Finding your device code](#finding-your-device-code)), e.g.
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
