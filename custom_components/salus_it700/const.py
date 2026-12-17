"""Constants for the Salus IT700 integration."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "salus_it700"

CONF_DEVICE_CODE = "device_code"
CONF_API_URL = "api_url"
CONF_SCAN_MINUTES = "scan_minutes"
CONF_HISTORY_HOURS = "history_hours"
CONF_KWH_PER_MIN = "kwh_per_burner_minute"
CONF_EFFICIENCY = "boiler_efficiency"
CONF_KWH_PER_M3 = "kwh_per_m3"

DEFAULT_API_URL = "https://openapi-eu.salusconnect.io"
DEFAULT_SCAN_MINUTES = 5
MIN_SCAN_MINUTES = 2
DEFAULT_HISTORY_HOURS = 96          # the Salus cloud keeps about 4 days
DEFAULT_KWH_PER_MIN = 0.08          # heat delivered per burner-minute (about 4.8 kW)
DEFAULT_EFFICIENCY = 0.95
DEFAULT_KWH_PER_M3 = 10.6

ARCHIVE_KEEP_DAYS = 400             # how long exact events stay in .storage
STATS_BACKFILL_DAYS = 7             # hours re-sent to long-term statistics on each update
ATTRIBUTE_HOURS = 96                # history exposed as the 'properties' attribute

BACKOFF_MAX = timedelta(minutes=60)
# Incremental fetch: normally ask only for events since the last good fetch minus
# this overlap (catches records Salus adds late). After a longer gap, or on start,
# fetch the full history window again to fill the hole.
FETCH_OVERLAP = timedelta(hours=1)
FULL_FETCH_AFTER = timedelta(hours=1)

PROP_TEMPERATURE = "current_temperature"
PROP_SETPOINT = "heating_setpoint"
PROP_RUNNING = "running_state"
