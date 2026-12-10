"""Build the web page: the next seven days for every city, plus the accuracy so far.

    python -m daylight.site                  # fetch and write site/index.html and site/sv/index.html
    python -m daylight.site --sample data/samples/stockholm_2026-12-10_models.json

The page is static HTML with inline CSS and a little JavaScript (city buttons and
hover tooltips). Without JavaScript every city is shown one after another and the
table views still open, so nothing depends on the script.

Colour: one amber ramp in five steps, validated with the dataviz skill's palette
checker (ordinal mode). The light ramp runs pale to dark and the dark ramp dark to
bright, so in both modes a stronger colour means more light.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import PROJECT_ROOT, City, Config, load_config
from .fetch import FetchError, fetch_models, parse_models
from .message import TEXT, _clock, _light, _long_day, _span, _window
from .score import Day, ScoredHour, best_of_week, forecast_days
from .sun import sun_day
from .verify import DATA_DIR, accuracy

SITE_DIR = PROJECT_ROOT / "site"
REPO_URL = "https://github.com/willelangberg/daylight-forecast"
BINS = ((0, 19), (20, 39), (40, 59), (60, 79), (80, 100))

PAGE = {
    "en": {
        "title": "Daylight forecast",
        "intro": "The best hours for natural light in the next seven days.",
        "updated": "Updated {when}.",
        "other": "På svenska",
        "cities": "City",
        "figure": "Light score per hour",
        "caption": "Each square is one daylight hour. A stronger colour means more light: the score is the "
                   "forecast sunlight as a share of a clear sky at noon. The bar under a square marks the "
                   "day's best window.",
        "window_key": "best window",
        "table": "Show as table",
        "day": "Day",
        "no_light": "no daylight",
        "days": "Day by day",
        "accuracy": "Accuracy so far",
        "accuracy_intro": "A hit means the forecast window was among the {n} brightest hours that SMHI "
                          "measured that day. The baseline always picks the hours around noon.",
        "accuracy_none": "Nothing to check yet: a forecast day has to pass first.",
        "ahead": "Made ahead", "checked": "Checked", "hits": "Hits", "rate": "Hit rate", "baseline": "Baseline",
        "days_ahead": "{n} day|{n} days",
        "disclaimer": "Wellbeing guidance about daylight. It is not medical advice.",
        "sources": "Forecasts: {om} (CC BY 4.0). Measurements: {smhi} open data (CC BY 4.0), ranked per day "
                   "by this tool. Code: {repo}.",
        "tip": "{score} · {when} · {label}",
    },
    "sv": {
        "title": "Dagsljusprognos",
        "intro": "De bästa timmarna för dagsljus de kommande sju dagarna.",
        "updated": "Uppdaterad {when}.",
        "other": "In English",
        "cities": "Stad",
        "figure": "Ljuspoäng per timme",
        "caption": "Varje ruta är en timme med dagsljus. Starkare färg betyder mer ljus: poängen är det "
                   "prognostiserade solljuset som andel av en klar himmel mitt på dagen. Strecket under en "
                   "ruta visar dagens bästa fönster.",
        "window_key": "bästa fönster",
        "table": "Visa som tabell",
        "day": "Dag",
        "no_light": "inget dagsljus",
        "days": "Dag för dag",
        "accuracy": "Träffsäkerhet hittills",
        "accuracy_intro": "En träff betyder att prognosens fönster låg bland de {n} ljusaste timmar som SMHI "
                          "mätte den dagen. Jämförelsen väljer alltid timmarna runt middag.",
        "accuracy_none": "Inget att kontrollera ännu: en prognosdag måste passera först.",
        "ahead": "Gjord i förväg", "checked": "Kontrollerade", "hits": "Träffar", "rate": "Träffandel",
        "baseline": "Jämförelse",
        "days_ahead": "{n} dag|{n} dagar",
        "disclaimer": "Råd om dagsljus för välbefinnande. Det är inte medicinsk rådgivning.",
        "sources": "Prognoser: {om} (CC BY 4.0). Mätningar: öppna data från {smhi} (CC BY 4.0), rangordnade "
                   "per dag av det här verktyget. Kod: {repo}.",
        "tip": "{score} · {when} · {label}",
    },
}

CSS = """
:root {
  color-scheme: light;
  --page: #f9f9f9; --surface: #ffffff; --ink: #191919; --ink-2: #666666;
  --grid: #e7e7e7; --axis: #c2c2c2; --ring: rgba(11,11,11,0.10);
  --s0: #e3a93a; --s1: #cf8d17; --s2: #b4700a; --s3: #925605; --s4: #6f3f03;
}
@media (prefers-color-scheme: dark) {
  :root {
    color-scheme: dark;
    --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink-2: #9c9c9c;
    --grid: #303030; --axis: #474747; --ring: rgba(255,255,255,0.10);
    --s0: #735719; --s1: #9b761c; --s2: #c3961f; --s3: #e6b434; --s4: #ffd66b;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 52rem; margin: 0 auto; padding: 1.5rem 1rem 3rem; }
header h1 { font-size: 1.75rem; margin: 0 0 .25rem; }
header p { margin: 0; color: var(--ink-2); }
header .lang { float: right; color: var(--ink); }
a { color: inherit; }
.filters { display: flex; flex-wrap: wrap; gap: .5rem; margin: 1.25rem 0; }
.filters a, .filters button { font: inherit; padding: .5rem 1rem; min-height: 44px; border-radius: 999px;
  border: 1px solid var(--axis); background: var(--surface); color: var(--ink); cursor: pointer;
  text-decoration: none; display: inline-flex; align-items: center; }
.filters [aria-pressed="true"] { background: var(--ink); color: var(--surface); border-color: var(--ink); }
section.city { background: var(--surface); border: 1px solid var(--ring); border-radius: 12px;
  padding: 1.25rem; margin-bottom: 1.5rem; }
section.city h2 { margin: 0 0 .5rem; font-size: 1.4rem; }
.best { font-size: 1.15rem; margin: 0 0 .25rem; }
.sun { color: var(--ink-2); margin: 0 0 1rem; }
h3 { font-size: 1rem; margin: 1.5rem 0 .5rem; }
figure { margin: 0; }
.heat { display: grid; column-gap: 2px; row-gap: 9px; align-items: center; }
.heat .hl { font-size: .75rem; color: var(--ink-2); text-align: center; font-variant-numeric: tabular-nums; }
.heat .dl { font-size: .875rem; color: var(--ink-2); padding-right: .5rem; white-space: nowrap; }
.c { height: 32px; border-radius: 4px; position: relative; }
.c.n { background: transparent; }
.c.s0 { background: var(--s0); } .c.s1 { background: var(--s1); } .c.s2 { background: var(--s2); }
.c.s3 { background: var(--s3); } .c.s4 { background: var(--s4); }
.c.w::after { content: ""; position: absolute; left: 2px; right: 2px; bottom: -6px; height: 3px;
  border-radius: 2px; background: var(--ink); }
.c[data-tip]:hover { outline: 2px solid var(--ink); outline-offset: 1px; }
figcaption { color: var(--ink-2); font-size: .875rem; margin-top: .75rem; }
.legend { display: flex; flex-wrap: wrap; gap: .75rem 1rem; font-size: .8125rem; color: var(--ink-2);
  margin-top: .75rem; align-items: center; }
.legend span { display: inline-flex; align-items: center; gap: .35rem; }
.legend i { display: inline-block; width: 14px; height: 14px; border-radius: 3px; }
.legend i.wk { height: 3px; width: 16px; background: var(--ink); border-radius: 2px; }
details { margin-top: .75rem; }
summary { cursor: pointer; color: var(--ink-2); font-size: .875rem; min-height: 44px; display: flex;
  align-items: center; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; font-size: .875rem; font-variant-numeric: tabular-nums; }
th, td { padding: .35rem .6rem; text-align: right; border-bottom: 1px solid var(--grid); }
th:first-child, td:first-child { text-align: left; }
th { color: var(--ink-2); font-weight: 600; }
ul.days { list-style: none; padding: 0; margin: 0; }
ul.days li { padding: .5rem 0; border-bottom: 1px solid var(--grid); }
ul.days b { display: inline-block; min-width: 3.5rem; }
footer { color: var(--ink-2); font-size: .8125rem; margin-top: 2rem; }
#tip { position: fixed; pointer-events: none; background: var(--ink); color: var(--surface);
  padding: .35rem .6rem; border-radius: 6px; font-size: .8125rem; display: none; z-index: 10;
  max-width: 18rem; }
#tip b { font-size: .9375rem; }
@media (forced-colors: active) { .c.w::after { background: CanvasText; } }
"""

SCRIPT = """
(function () {
  var buttons = document.querySelectorAll('.filters [data-city]');
  var sections = document.querySelectorAll('section.city');
  // Share links use #umea; the section ids are city-umea, so the browser never jumps
  // to an anchor that the script is about to hide or move.
  function show(slug) {
    sections.forEach(function (s) { s.hidden = s.id !== 'city-' + slug; });
    buttons.forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.city === slug)); });
  }
  buttons.forEach(function (b) {
    b.addEventListener('click', function (e) {
      e.preventDefault(); show(b.dataset.city); history.replaceState(null, '', '#' + b.dataset.city);
    });
  });
  var start = location.hash.slice(1).replace(/^city-/, '');
  show(document.getElementById('city-' + start) ? start : buttons[0].dataset.city);

  var tip = document.getElementById('tip');
  document.querySelectorAll('.c[data-tip]').forEach(function (c) {
    c.addEventListener('pointermove', function (e) {
      var parts = c.dataset.tip.split(' · ');
      tip.textContent = '';
      var b = document.createElement('b'); b.textContent = parts.shift();
      tip.appendChild(b); tip.appendChild(document.createTextNode(' · ' + parts.join(' · ')));
      tip.style.display = 'block';
      var x = Math.min(e.clientX + 12, window.innerWidth - tip.offsetWidth - 8);
      tip.style.left = x + 'px'; tip.style.top = (e.clientY + 16) + 'px';
    });
    c.addEventListener('pointerleave', function () { tip.style.display = 'none'; });
  });
})();
"""


@dataclass
class CityWeek:
    city: City
    days: list[Day]
    accuracy: tuple  # (stats by lead, verified dates) from verify.accuracy


def _bin(score: int) -> int:
    return next(i for i, (lo, hi) in enumerate(BINS) if lo <= score <= hi)


def _plural(template: str, n: int) -> str:
    one, many = template.split("|")
    return (one if n == 1 else many).format(n=n)


def _short_day(d: date, t: dict) -> str:
    return f"{t['short_weekdays'][d.weekday()]} {d.day}"


def _columns(days: list[Day]) -> list[int]:
    """Start hours (0-23) with daylight on at least one day, in order."""
    hours = {h.start.hour for d in days for h in d.hours if h.daylight}
    return sorted(hours)


def _heatmap(week: CityWeek, lang: str) -> str:
    t, p = TEXT[lang], PAGE[lang]
    cols = _columns(week.days)
    step = 1 if len(cols) <= 12 else 2  # label every other hour when the week is long
    out = [f'<div class="heat" style="grid-template-columns: auto repeat({len(cols)}, minmax(12px, 1fr))">',
           '<div></div>']
    for i, h in enumerate(cols):
        out.append(f'<div class="hl">{f"{h:02d}" if i % step == 0 else ""}</div>')
    for d in week.days:
        by_start = {h.start.hour: h for h in d.hours if h.daylight}
        in_window = {h.end for h in d.window.hours} if d.window else set()
        out.append(f'<div class="dl">{escape(_short_day(d.date, t))}</div>')
        for col in cols:
            h = by_start.get(col)
            if h is None:
                out.append('<div class="c n"></div>')
                continue
            label = t["labels"][h.label] if h.label else ""
            when = f"{_short_day(d.date, t)} {_clock(h.start, lang)}–{_clock(h.end, lang)}"
            tip = p["tip"].format(score=h.score, when=when, label=label)
            cls = f"c s{_bin(h.score)}" + (" w" if h.end in in_window else "")
            out.append(f'<div class="{cls}" data-tip="{escape(tip)}" aria-label="{escape(tip)}" role="img"></div>')
    out.append("</div>")
    return "\n".join(out)


def _legend(lang: str) -> str:
    swatches = "".join(f'<span><i class="c s{i}" style="height:14px"></i>{lo}–{hi}</span>'
                       for i, (lo, hi) in enumerate(BINS))
    return f'<div class="legend">{swatches}<span><i class="wk"></i>{escape(PAGE[lang]["window_key"])}</span></div>'


def _table(week: CityWeek, lang: str) -> str:
    t, p = TEXT[lang], PAGE[lang]
    cols = _columns(week.days)
    head = "".join(f"<th>{h:02d}</th>" for h in cols)
    rows = []
    for d in week.days:
        by_start = {h.start.hour: h for h in d.hours if h.daylight}
        cells = "".join(f"<td>{by_start[c].score if c in by_start else ''}</td>" for c in cols)
        rows.append(f"<tr><td>{escape(_short_day(d.date, t))}</td>{cells}</tr>")
    return (f'<details><summary>{escape(p["table"])}</summary><div class="scroll"><table>'
            f'<thead><tr><th>{escape(p["day"])}</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody>'
            f"</table></div></details>")


def _day_lines(week: CityWeek, lang: str) -> str:
    t, p = TEXT[lang], PAGE[lang]
    items = []
    for d in week.days:
        name = escape(_short_day(d.date, t))
        if d.window is None:
            items.append(f"<li><b>{name}</b> {escape(p['no_light'])}</li>")
            continue
        w = d.window
        text = (f"{_window(w, lang)}: {t['labels'][w.label]}, {t['light'][_light(w.score)]} "
                f"({t['confidence'][d.confidence]} {'confidence' if lang == 'en' else 'säkerhet'})")
        items.append(f"<li><b>{name}</b> {escape(text)}</li>")
    return f'<ul class="days">{"".join(items)}</ul>'


def _accuracy(week: CityWeek, lang: str, top_hours: int) -> str:
    p = PAGE[lang]
    stats, dates = week.accuracy
    intro = escape(p["accuracy_intro"].format(n=top_hours))
    if not dates:
        return f"<h3>{escape(p['accuracy'])}</h3><p>{escape(p['accuracy_none'])}</p>"

    def pct(a: int, b: int) -> str:
        return f"{round(100 * a / b)}%" if b else "–"

    rows = "".join(
        f"<tr><td>{escape(_plural(p['days_ahead'], s.lead))}</td><td>{s.verified}</td><td>{s.hits}</td>"
        f"<td>{pct(s.hits, s.verified)}</td><td>{pct(s.baseline_hits, s.verified)}</td></tr>"
        for s in stats.values()
    )
    head = "".join(f"<th>{escape(p[k])}</th>" for k in ("ahead", "checked", "hits", "rate", "baseline"))
    return (f"<h3>{escape(p['accuracy'])}</h3><p>{intro} {escape(dates[0])} – {escape(dates[-1])}.</p>"
            f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>')


def _city_section(week: CityWeek, lang: str, top_hours: int) -> str:
    t, p = TEXT[lang], PAGE[lang]
    city, days = week.city, week.days
    suns = [sun_day(city, d.date) for d in days]
    rises = [s.sunrise for s in suns if s.sunrise]
    sets = [s.sunset for s in suns if s.sunset]
    best = best_of_week(days)
    parts = [f'<section class="city" id="city-{city.slug}" aria-labelledby="h-{city.slug}">',
             f'<h2 id="h-{city.slug}">{escape(city.name)}</h2>']
    if best:
        w = best.window
        parts.append('<p class="best">' + escape(t["best"].format(
            day=_long_day(best.date, t), window=_window(w, lang), label=t["labels"][w.label].capitalize(),
            light=t["light"][_light(w.score)], confidence=t["confidence"][best.confidence])) + "</p>")
    if rises and sets:
        parts.append(f'<p class="sun">{escape(t["sun"].format(rise=_span(rises, lang), set=_span(sets, lang)))}</p>')
    parts += [
        f"<figure><h3>{escape(p['figure'])}</h3>", _heatmap(week, lang), _legend(lang),
        f"<figcaption>{escape(p['caption'])}</figcaption>", _table(week, lang), "</figure>",
        f"<h3>{escape(p['days'])}</h3>", _day_lines(week, lang),
        _accuracy(week, lang, top_hours), "</section>",
    ]
    return "\n".join(parts)


def build_page(weeks: list[CityWeek], lang: str, generated: datetime, top_hours: int = 3) -> str:
    p = PAGE[lang]
    other_href = "sv/" if lang == "en" else "../"
    buttons = "".join(f'<a href="#city-{w.city.slug}" data-city="{w.city.slug}">{escape(w.city.name)}</a>'
                      for w in weeks)
    sections = "\n".join(_city_section(w, lang, top_hours) for w in weeks)
    sources = p["sources"].format(
        om='<a href="https://open-meteo.com/">Open-Meteo.com</a>',
        smhi='<a href="https://www.smhi.se/">SMHI</a>',
        repo=f'<a href="{REPO_URL}">GitHub</a>',
    )
    updated = escape(p["updated"].format(when=generated.strftime("%Y-%m-%d %H:%M")))
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(p['title'])}</title>
<meta name="description" content="{escape(p['intro'])}">
<style>{CSS}</style>
</head>
<body>
<main>
<header>
<a class="lang" href="{other_href}" hreflang="{'sv' if lang == 'en' else 'en'}">{escape(p['other'])}</a>
<h1>{escape(p['title'])}</h1>
<p>{escape(p['intro'])} {updated}</p>
</header>
<nav class="filters" aria-label="{escape(p['cities'])}">{buttons}</nav>
{sections}
<footer>
<p>{escape(p['disclaimer'])}</p>
<p>{sources}</p>
</footer>
</main>
<div id="tip" role="tooltip"></div>
<script>{SCRIPT}</script>
</body>
</html>
"""


def collect(config: Config, *, sample: Path | None = None, now: datetime | None = None,
            data_dir: Path = DATA_DIR) -> list[CityWeek]:
    """Forecast the next seven days for every city and read its accuracy so far."""
    weeks = []
    for city in config.cities:
        if sample:
            raw = json.loads(sample.read_text(encoding="utf-8"))
            per_model, _ = parse_models(raw, len(raw["hourly"]["time"]) // 24, config.models)
            issued = None
        else:
            now = now or datetime.now(ZoneInfo(city.timezone))
            issued = now.date()
            _, per_model, warnings = fetch_models(city, config.days, config.models, start=issued)
            for w in warnings:
                print(f"Warning ({city.name}): {w}", file=sys.stderr)
        days = forecast_days(per_model, config.primary_model, city, config.scoring, config.confidence,
                             now, issued)
        weeks.append(CityWeek(city, days, accuracy(city, config, data_dir)))
    return weeks


def write_site(weeks: list[CityWeek], generated: datetime, out_dir: Path = SITE_DIR, top_hours: int = 3) -> list[Path]:
    paths = []
    for lang, sub in (("en", ""), ("sv", "sv")):
        path = out_dir / sub / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(build_page(weeks, lang, generated, top_hours), encoding="utf-8")
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", type=Path, help="use a saved multi-model response for every city")
    parser.add_argument("--out", type=Path, default=SITE_DIR, help="output folder (default: site/)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    config = load_config()
    try:
        weeks = collect(config, sample=args.sample)
    except FetchError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    generated = datetime.now(ZoneInfo(config.city.timezone))
    for path in write_site(weeks, generated, args.out, config.verification.top_hours):
        print(f"Saved {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
