# Daylight forecast

A command-line tool that will produce a weekly daylight forecast for one city: the best hours to be outdoors for natural light in the coming seven days, written as a short plain-language message. The message is wellbeing guidance only. It does not claim to treat, prevent or diagnose any condition.

Status: Phase 1 (setup and data) of `TODO.md`. The tool fetches the forecast and calculates the sun's position. Scoring and the message come in Phase 2.

## Run it

Needs Python 3.11 or later.

```sh
python -m venv .venv
.venv/Scripts/activate          # Windows; on macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

python -m daylight.fetch                    # fetch 7 days for the configured city
python -m daylight.fetch --save-sample      # also save the raw response to data/samples/
python -m daylight.day --date 2026-12-11    # one day's hours with the sun's height
python -m daylight.day --sample data/samples/stockholm_2026-12-10.json   # same, offline
pytest                                      # tests run offline from saved samples
```

The city, coordinates, time zone and number of days are set in `config.toml`.

## Data: Open-Meteo forecast API

Endpoint: `https://api.open-meteo.com/v1/forecast`. It needs no API key. These findings were checked against the [documentation](https://open-meteo.com/en/docs) and a live response on 2026-12-10.

| What | Hourly field | Unit | Time meaning |
|---|---|---|---|
| Total cloud cover | `cloud_cover` | % | instant, at the hour |
| Low cloud and fog, up to 3 km | `cloud_cover_low` | % | instant |
| Mid cloud, 3–8 km | `cloud_cover_mid` | % | instant |
| High cloud, above 8 km | `cloud_cover_high` | % | instant |
| Global horizontal radiation at ground level | `shortwave_radiation` | W/m² | mean over the **preceding** hour |
| Direct part of it | `direct_radiation` | W/m² | mean over the preceding hour |
| Diffuse part of it | `diffuse_radiation` | W/m² | mean over the preceding hour |
| Direct normal irradiance | `direct_normal_irradiance` | W/m² | mean over the preceding hour (not fetched) |
| Sunshine duration | `sunshine_duration` | s | sum over the preceding hour. Sunshine counts when direct normal irradiance is above 120 W/m² (WMO definition) |

Each radiation field also has a `_instant` variant (for example `shortwave_radiation_instant`). The documentation names these only by a wildcard pattern.

Other points:

- **Time stamps.** With `timezone=Europe/Stockholm`, `hourly.time` is local time without an offset (`2026-12-10T00:00`), and `utc_offset_seconds` gives the offset. A value stamped 10:00 for radiation or sunshine describes 09:00–10:00. The `day` table therefore also shows the sun's height at the middle of that hour.
- **Several models.** `models=ecmwf_ifs025,icon_seamless,metno_seamless` returns every field once per model, with the model id appended (`cloud_cover_ecmwf_ifs025`). Phase 2 uses this for the confidence level. When no models are given, the API picks a "best match" blend.
- **Grid.** The response snaps to the model grid. A request for 59.33, 18.07 came back as 59.25, 18.0.
- **Errors.** A bad request returns HTTP 400 with `{"error": true, "reason": "..."}`.
- **Rate limits (free tier).** 600 calls a minute, 5,000 an hour and 10,000 a day. The free tier is for non-commercial use.

### Failure handling

Each request times out after 20 seconds. Network errors, time-outs and HTTP 5xx or 429 responses are retried twice. Other 4xx errors are not retried. If the data is still missing, or the response lacks a field, has the wrong number of hours or has an empty value, the tool exits with code 1 and a message that names the problem.

## Sun position

`sun.py` uses [astral](https://astral.readthedocs.io/) for sunrise, sunset, solar noon and the sun's height, with refraction included. It was checked against timeanddate.com for Stockholm in December 2026. The results agree to within 1.3 minutes, and the noon height to within 0.1°. `tests/test_sun.py` keeps that check.

| Date | Published rise / set | sun.py rise / set |
|---|---|---|
| 2026-12-10 | 08:32 / 14:48 | 08:32:55 / 14:47:47 |
| 2026-12-11 | 08:33 / 14:47 | 08:34:18 / 14:47:20 |
| 2026-12-12 | 08:35 / 14:47 | 08:35:37 / 14:46:58 |
| 2026-12-21 | 08:43 / 14:48 | 08:43:54 / 14:47:37 |

## Attribution

Weather data by [Open-Meteo.com](https://open-meteo.com/), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Anywhere the data is shown, put a link to Open-Meteo next to it.
