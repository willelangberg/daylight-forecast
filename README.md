# Daylight forecast

A command-line tool that writes a weekly daylight forecast for Stockholm, Göteborg, Malmö and Umeå. It names the best hours to be outdoors for natural light in the coming week, in a short plain-language message in English or Swedish. It can email the message, and it checks its own past forecasts against measured sunlight.

The message is wellbeing guidance only. It does not claim to treat, prevent or diagnose any condition.

## Run it

Needs Python 3.11 or later.

```sh
python -m venv .venv
.venv/Scripts/activate          # Windows; on macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"         # -e matters: the code finds config.toml, data/ and output/ next to src/

python -m daylight.main                         # every city, English, Monday to Sunday
python -m daylight.main --city Umeå --lang sv   # one city, in Swedish
python -m daylight.main --lang en sv --email    # both languages, emailed to the recipients
python -m daylight.main --start today           # seven days from today instead of from Monday
python -m daylight.main --sample data/samples/stockholm_2026-12-10_models.json   # offline

python -m daylight.verify daily                 # store forecasts and measurements, update the report
python -m daylight.site                         # build the web page into site/ (English and Swedish)
python -m daylight.day --date 2026-12-11        # one day's hours with the sun's height (first city)

pytest                                          # all tests run offline from saved samples
```

The week runs from the coming Monday: tomorrow when run on a Sunday, today when run on a Monday. Messages are printed and saved to `output/<first day>_<city>_<lang>.md`. The accuracy report is saved to `output/accuracy.md`.

`config.toml` holds the cities and their SMHI stations, the models, the morning weighting, the confidence thresholds and the verification settings.

## Email

Email goes through Gmail SMTP (`smtp.gmail.com`, port 465). Each recipient gets their own email, so no one sees the other addresses.

1. Turn on 2-step verification for the sending Gmail account. Then create an app password under Google Account → Security → App passwords.
2. Set the credentials as environment variables, never in a file in the repository: `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD`.
3. List the recipients in `recipients.txt` in the project folder, using `recipients.example.txt` as a model. Git ignores this file. Write one line per person: `address, city, language`. City defaults to the first city in the config, and language to `en`.
4. Run `python -m daylight.main --email`. The messages are saved before anything is sent, so a failed send loses nothing.

Instead of the file, the recipients can be given in the `DAYLIGHT_RECIPIENTS` environment variable, with the same lines. GitHub Actions uses that, because it cannot see your local file.

## Schedule (GitHub Actions)

`.github/workflows/daylight.yml` has two jobs:

| Job | When (UTC) | What it does | What it commits |
|---|---|---|---|
| weekly | Sunday 18:00 (19:00 Swedish winter time, 20:00 summer time) | Writes all cities in English and Swedish, and emails the recipients if the Gmail secrets are set | `output/*.md` |
| verify | Daily 06:00 | Stores today's forecasts for 1, 3 and 7 days ahead and the SMHI measurements for past days, then rewrites the report | `data/verification/`, `output/accuracy.md` |
| pages | After verify | Builds the web page and publishes it to GitHub Pages | nothing: the page is not committed |

To use it, push the project to a GitHub repository. Email is optional and stays off until you add three secrets under Settings → Secrets and variables → Actions: `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` and `DAYLIGHT_RECIPIENTS`. The last one holds the recipient lines. Without them the weekly job only saves the messages. Both jobs can also be started by hand from the Actions tab. The weekly job has a "weekly-without-email" option for a test run.

GitHub may start scheduled runs some minutes late. It stops schedules in a repository with no activity for 60 days, but the daily commits count as activity.

## Web page

`python -m daylight.site` writes `site/index.html` (English) and `site/sv/index.html` (Swedish). The page shows the next seven days from today for every city, and the accuracy so far. It is rebuilt every morning by the daily job and published with GitHub Pages. The `site/` folder is not committed.

- **Heatmap:** one row per day and one square per daylight hour. A stronger colour means a higher light score. A bar under the squares marks each day's best window. Hovering over a square shows its score, time and cloud label. "Show as table" gives the same numbers as a table.
- **Colour:** one amber ramp in five steps, separately chosen for light and dark mode, and checked with a palette validator. Even a score of 0 stays visible against the background, so a daylight hour with no light still looks different from night.
- **Text:** the best window and the day-by-day lines use the same wording as the email.
- **Without JavaScript:** the page still works. All cities are shown one after another, and the tables still open. JavaScript adds only the city buttons and the hover tooltips.

## How the forecast is made

1. **Fetch.** One request to Open-Meteo gets every model in `config.toml`. The first model (`metno_seamless`, MET Nordic) is the primary one: it drives every score, label and window. ECMWF (`ecmwf_ifs025`) and ICON (`icon_seamless`) are used only to rate confidence. A comparison model may end early (ICON stops about 7.5 days ahead). It is then compared only on the days it fully covers. If the primary model has a gap, the run stops.
2. **Score.** Each daylight hour gets 0–100: the forecast global radiation as a share of what a clear sky would give at that day's solar noon (Haurwitz clear-sky model). A clear hour near noon scores close to 100. Heavy overcast in December scores about 15–30. Hours with the sun below the horizon score 0.
3. **Morning weighting.** To rank windows, hours ending at or before `morning_until` (13:00) are multiplied by `morning_weight` (1.25). The score shown to the reader is never weighted.
4. **Label.** Cloud cover is an instant value, so each hour uses the mean of its start and end values. The rules are checked in this order. *Fog*: visibility below 1,000 m, which only models that provide visibility can trigger. *Low overcast*: low cloud of at least 80%. *Clear*: total cloud of at most 20%. *Thin high cloud*: low and mid cloud both below 30%. *Broken cloud*: anything else. The thresholds are at the top of `score.py`.
5. **Windows.** Each day's window is the best block of one or two consecutive hours by weighted score. A two-hour block wins unless one hour beats it by more than 10 points. The week's best window is the best of the daily ones. Hours that have already passed are not offered.
6. **Confidence.** For each day, the mean difference in hourly score between the primary model and the most different other model. High is up to 10 points, medium up to 20, low above that. Days more than 3 days after the day of the run never get high.
7. **Message.** A fixed template in English or Swedish, at most 120 words. It gives the city and week number, the sunrise and sunset range, the best window, one line per other day, one tip, and the Open-Meteo attribution. A test checks the length and checks for medical wording in both languages.

## How accuracy is checked

Every day, `verify` stores the best window forecast for 1, 3 and 7 days ahead. Once those days have passed, it stores SMHI's measured global radiation for them.

A forecast is a **hit** when every hour of its window was among the 3 brightest measured daylight hours of that day. In December, Stockholm has only about 6 daylight hours, so picking near noon is often right by chance. The report therefore also shows a **baseline**: a window of the same length taken from the clear-sky curve alone, which is always around solar noon. The forecast is only useful if it beats the baseline.

The first 1-day check is possible the day after the first forecast day, and the 7-day check a week later. The numbers mean little until a few weeks of data exist.

## Known limits

- **Cloud forecasts are the weak point.** Thin and low cloud are hard to forecast. Models often disagree a few days ahead, which is why each day carries a confidence level. A week of grey can turn into a sunny morning, and the reverse, at short notice.
- **The best-match blend is inconsistent.** Open-Meteo's default blend can mix models across fields, for example total cloud 65% with low cloud 100%. This tool always names the models it uses.
- **Labels and light can disagree.** A label comes from cloud cover and the light word from radiation, and these are separate model outputs. Thin low cloud can give "low overcast" with "good light".
- **No slot for thick mid-level cloud.** The five labels in the brief have none, so it comes out as "broken cloud".
- **Fog** can only be labelled from models that give visibility (MET Nordic does; ECMWF and ICON do not).
- **One grid point per city.** The forecast is for one grid point near the city centre (Stockholm comes back as 59.25, 18.0). Coastal and inland areas can differ.
- **Malmö is checked against Lund.** Malmö has no SMHI radiation station, so its forecasts are checked against Lund Sol, about 15 km away.
- **Recent measurements are preliminary.** SMHI values from the last few months are not yet fully quality-checked (quality code Y).
- **Polar night and midnight sun.** The code handles days without sunrise or sunset, but has only been tested for southern and central Sweden.

## Data sources

### Open-Meteo forecast API

Endpoint: `https://api.open-meteo.com/v1/forecast`. It needs no API key. These findings were checked against the [documentation](https://open-meteo.com/en/docs) and live responses on 2026-12-10.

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
| Visibility | `visibility` | m | instant; empty for ECMWF and ICON |

- **Time stamps.** With `timezone=Europe/Stockholm`, `hourly.time` is local time without an offset (`2026-12-10T00:00`). A value stamped 10:00 for radiation or sunshine describes 09:00–10:00, so the sun's height is taken at the middle of that hour.
- **Dates.** `forecast_days=7` starts today. `start_date` and `end_date` give a fixed range, which the Monday start uses.
- **Several models.** Asking for `models=metno_seamless,ecmwf_ifs025,icon_seamless` returns every field once per model, with the model id appended (`cloud_cover_ecmwf_ifs025`). With one model, nothing is appended. When no model is given, the API picks a "best match" blend.
- **Errors.** A bad request returns HTTP 400 with `{"error": true, "reason": "..."}`.
- **Rate limits (free tier).** 600 calls a minute, 5,000 an hour and 10,000 a day. The free tier is for non-commercial use.

### SMHI observations (metobs)

Endpoint: `https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/11/station/{station}/period/latest-months/data.json`. It needs no API key. The documentation is now at [opendata.smhi.se/metobs](https://opendata.smhi.se/metobs/introduction). The older `apidocs` addresses return 404.

- **Parameter 11, "Global Irradians (svenska stationer)".** Watt per square metre, described as "medelvärde 1 timma, varje timme" (mean over one hour, every hour).
- **Period `latest-months`.** Covers the last four months. The newest values are not yet quality-checked.
- **Values.** Each value has `date` (Unix time in milliseconds, UTC), `value` (a string) and `quality`. `G` means "controlled and approved". `Y` means "suspicious or aggregated values. Roughly controlled archive data and uncontrolled real-time data".
- **Time stamp = end of the hour.** The documentation does not say whether a time stamp marks the start or end of the hour; the data shows it is the end. On 2026-12-09 the Stockholm value stamped 14:00 UTC is 10 W/m², and the sun set at 13:48 UTC. This matches Open-Meteo's convention.
- **Night values.** Small negative values at night are sensor noise and are stored as 0.
- **Stations.** All four are in SMHI's CORE network, which SMHI inspects and maintains: Stockholm Sol (98735), Göteborg Sol (71415), Lund Sol (53445) for Malmö, and Umeå Sol (140615).

### Failure handling

Each request times out after 20 seconds. Network errors, time-outs and HTTP 5xx or 429 responses are retried twice. Other 4xx errors are not retried. If the forecast is still missing or incomplete, the tool exits with code 1 and a message that names the problem. In `verify`, one city failing does not stop the others.

## Sun position

`sun.py` uses [astral](https://astral.readthedocs.io/) for sunrise, sunset, solar noon and the sun's height, with refraction included. It was checked against timeanddate.com for Stockholm in December 2026. The results agree to within 1.3 minutes, and the noon height to within 0.1°. `tests/test_sun.py` keeps that check. The message rounds times to the nearest minute.

| Date | Published rise / set | sun.py rise / set |
|---|---|---|
| 2026-12-10 | 08:32 / 14:48 | 08:32:55 / 14:47:47 |
| 2026-12-11 | 08:33 / 14:47 | 08:34:18 / 14:47:20 |
| 2026-12-12 | 08:35 / 14:47 | 08:35:37 / 14:46:58 |
| 2026-12-21 | 08:43 / 14:48 | 08:43:54 / 14:47:37 |

## Attribution

- **Forecasts:** weather data by [Open-Meteo.com](https://open-meteo.com/), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Anywhere the data is shown, put a link to Open-Meteo next to it. Every message ends with this line.
- **Measurements:** [SMHI](https://www.smhi.se/) open data, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([conditions of use](https://www.smhi.se/en/services/open-data/conditions-of-use-1.33347)). Name SMHI as the source and say whether the data was changed. The accuracy report does both: the hourly values are ranked per day by this tool.
