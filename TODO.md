# Daylight forecast: build list for Claude Code

## Brief

Build a command-line tool that produces a weekly daylight forecast for one city: the best hours to be outdoors for natural light in the coming seven days, written as a short plain-language message.

**First version:** a Python script run by hand for Stockholm that prints the message and saves it as a Markdown file. No mobile app, no website, no user accounts.

**Rules for Claude Code**

- Work through the tasks in order and stop after each phase so the result can be reviewed.
- Read the data provider's current documentation before writing any request. Do not assume field names from memory.
- Use free, open data only. No API keys in the first version.
- Keep everything in one small project: Python 3.11 or later, few dependencies, a README that explains how to run it.
- Write tests for the scoring logic. Use saved sample responses so tests run without the network.
- The message is wellbeing guidance. It must not claim to treat, prevent or diagnose depression or any other condition.

## Phase 1: setup and data

- [x] Create the project: git repository, virtual environment, `pyproject.toml`, `README.md`, folders `src/`, `tests/`, `data/samples/` and `output/`.
- [x] Add a config file with the city name, latitude, longitude and time zone. Start with Stockholm (59.33, 18.07, Europe/Stockholm).
- [x] Read the Open-Meteo forecast API documentation and list the exact hourly fields available for: total cloud cover, cloud cover by layer (low, mid, high), ground-level solar radiation, and sunshine duration. Record the findings in the README.
- [x] Write `fetch.py`: request seven days of hourly data for the configured location, in local time, and return it as a table.
- [x] Handle failures: time out after 20 seconds, retry twice, and exit with a clear error message if the data is missing or incomplete.
- [x] Save one real response to `data/samples/` for use in tests.
- [x] Write `sun.py`: calculate sunrise, sunset and the sun's height above the horizon for each hour. Use an established library such as `astral` instead of writing the astronomy by hand.
- [x] Check the sun calculation against a published sunrise and sunset time for Stockholm on the same date.

**Stop for review.** Show a table of one day's hourly data with sun height next to it.

## Phase 2: scoring and the message

- [x] Write `score.py`: give every hour between sunrise and sunset a brightness score from 0 to 100, based mainly on forecast solar radiation at ground level. Hours with the sun below the horizon score 0.
- [x] Add a weighting that favours hours before 13:00, since morning light matters most. Keep the weight in the config file so it can be changed.
- [x] Label each hour with the reason for its score using the cloud layers: clear, thin high cloud, broken cloud, low overcast, or fog.
- [x] Find the best window: the highest-scoring continuous block of one to two hours on each day, and the single best window of the week.
- [x] Add a confidence level per day (high, medium, low). Fetch the same forecast from at least two weather models and compare them; days where they agree get high confidence. Days more than three days ahead never get high.
- [x] Write tests for scoring, windows and confidence using the saved sample data, including an all-overcast week and a week with one clear day.
- [x] Write `message.py`: turn the results into a message of at most 120 words containing the city and week number, sunrise and sunset, the best window of the week, one line for each remaining weekday, and one practical suggestion.
- [x] Use a fixed template first, with no AI text generation, so the output is predictable and testable.
- [x] Add a `--lang` option for Swedish and English.
- [x] Write `main.py` so that one command runs fetch, score and message, prints the result and saves it to `output/` with the date in the file name.

**Stop for review.** Show the generated message for the coming week in both languages.

## Phase 3: accuracy, scheduling and delivery

- [ ] Write `verify.py`: each day, store what was forecast for that day at one, three and seven days ahead, then fetch what was observed (measured radiation or sunshine from SMHI open data, after reading its documentation).
- [ ] Produce a small accuracy report: how often the predicted best window was in fact among the brightest hours of the day, split by how far ahead the forecast was made.
- [ ] Add support for several cities from the config file: Stockholm, Göteborg, Malmö, Umeå.
- [ ] Add a GitHub Actions workflow that runs the forecast every Sunday evening and the verification every day, and commits the output files.
- [ ] Add email delivery of the weekly message to a list of addresses in a local file that is excluded from git. Ask before choosing an email service, and keep credentials in environment variables.
- [ ] Finish the README: what the tool does, how to run it, where the data comes from, known limits of cloud forecasts, and the data providers' attribution requirements.

**Stop for review.** Show the first accuracy report once a week of data exists.

## Later, not now

- A same-morning update using satellite cloud images.
- A web page showing the week as a chart.
- Slack or Teams delivery for employers.
- AI-written wording in place of the template.

## How to start

Open Claude Code in an empty folder, save this list there as `TODO.md`, and say: "Read TODO.md and begin Phase 1. Stop when you reach the review point."
