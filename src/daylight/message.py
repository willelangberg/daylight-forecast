"""Turn the scored week into a short message from a fixed template (English or Swedish).

The message is wellbeing guidance about daylight. It must not claim to treat, prevent
or diagnose any condition: tests/test_message.py checks the wording.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from .config import City
from .score import BROKEN, CLEAR, FOG, HIGH, LOW, LOW_OVERCAST, MEDIUM, THIN_HIGH, Day, Window, best_of_week
from .sun import sun_day

MAX_WORDS = 120
GOOD_LIGHT = 60   # window score at or above this is "good light"
FAIR_LIGHT = 30   # at or above this is "fair light", below is "weak light"

TEXT = {
    "en": {
        "title": "Daylight forecast for {city}, {week}",
        "week": "week {n}",
        "weeks": "weeks {a}–{b}",
        "sun": "Sunrise {rise}, sunset {set}.",
        "best": "Best light: {day}, {window}. {label}, {light} ({confidence} confidence).",
        "line": "{day} {window}: {label}, {light} ({confidence} confidence)",
        "no_light": "{day}: no daylight left",
        "no_best": "No daylight hours in the forecast.",
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "short_weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "labels": {
            CLEAR: "clear sky", THIN_HIGH: "thin high cloud", BROKEN: "broken cloud",
            LOW_OVERCAST: "low overcast", FOG: "fog",
        },
        "light": {"good": "good light", "fair": "fair light", "weak": "weak light"},
        "confidence": {HIGH: "high", MEDIUM: "medium", LOW: "low"},
        "tip": {
            "good": "Tip: put a walk in your calendar for that window, and go even if it starts grey.",
            "fair": "Tip: a walk in the best window gets you the most daylight this week.",
            "uncertain": "Tip: the models disagree about that day, so check again the evening before, and take a walk at midday either way.",
            "weak": "Tip: even under thick cloud, daylight outdoors is far brighter than indoor lighting, so a walk around midday is still worth it.",
        },
        "attribution": "Weather data by Open-Meteo.com",
    },
    "sv": {
        "title": "Dagsljusprognos för {city}, {week}",
        "week": "vecka {n}",
        "weeks": "vecka {a}–{b}",
        "sun": "Soluppgång {rise}, solnedgång {set}.",
        "best": "Bäst ljus: {day}, {window}. {label}, {light} ({confidence} säkerhet).",
        "line": "{day} {window}: {label}, {light} ({confidence} säkerhet)",
        "no_light": "{day}: inget dagsljus kvar",
        "no_best": "Inga timmar med dagsljus i prognosen.",
        "weekdays": ["måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag"],
        "short_weekdays": ["mån", "tis", "ons", "tor", "fre", "lör", "sön"],
        "months": ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"],
        "labels": {
            CLEAR: "klart", THIN_HIGH: "tunna höga moln", BROKEN: "växlande molnighet",
            LOW_OVERCAST: "lågt molntäcke", FOG: "dimma",
        },
        "light": {"good": "gott ljus", "fair": "måttligt ljus", "weak": "svagt ljus"},
        "confidence": {HIGH: "hög", MEDIUM: "medelhög", LOW: "låg"},
        "tip": {
            "good": "Tips: boka in en promenad i det fönstret, och gå även om det börjar grått.",
            "fair": "Tips: en promenad i det bästa fönstret ger mest dagsljus den här veckan.",
            "uncertain": "Tips: modellerna är oeniga om den dagen, så kolla igen kvällen innan, och ta en promenad mitt på dagen oavsett.",
            "weak": "Tips: även under tjocka moln är dagsljuset ute mycket starkare än inomhusbelysning, så en promenad mitt på dagen är värd det.",
        },
        "attribution": "Väderdata från Open-Meteo.com",
    },
}
LANGUAGES = tuple(TEXT)


def _clock(t: datetime, lang: str) -> str:
    """Clock time rounded to the nearest minute (sun times have seconds)."""
    t = (t + timedelta(seconds=30)).replace(second=0, microsecond=0)
    return f"{t:%H.%M}" if lang == "sv" else f"{t:%H:%M}"


def _span(times: list[datetime], lang: str) -> str:
    """Earliest to latest clock time across the week."""
    by_clock = sorted(times, key=lambda t: t.time())
    first, last = _clock(by_clock[0], lang), _clock(by_clock[-1], lang)
    return first if first == last else f"{first}–{last}"


def _window(w: Window, lang: str) -> str:
    return f"{_clock(w.start, lang)}–{_clock(w.end, lang)}"


def _light(score: int) -> str:
    return "good" if score >= GOOD_LIGHT else "fair" if score >= FAIR_LIGHT else "weak"


def _week(days: list[Day], t: dict) -> str:
    a, b = days[0].date.isocalendar().week, days[-1].date.isocalendar().week
    return t["week"].format(n=a) if a == b else t["weeks"].format(a=a, b=b)


def _long_day(d: date, t: dict) -> str:
    return f"{t['weekdays'][d.weekday()]} {d.day} {t['months'][d.month - 1]}"


def compose(days: list[Day], city: City, lang: str = "en") -> str:
    if lang not in TEXT:
        raise ValueError(f"Unknown language {lang!r}; choose one of {', '.join(LANGUAGES)}.")
    t = TEXT[lang]
    suns = [sun_day(city, d.date) for d in days]
    rises = [s.sunrise for s in suns if s.sunrise]
    sets = [s.sunset for s in suns if s.sunset]

    lines = [f"**{t['title'].format(city=city.name, week=_week(days, t))}**", ""]
    if rises and sets:
        lines += [t["sun"].format(rise=_span(rises, lang), set=_span(sets, lang)), ""]

    best = best_of_week(days)
    if best is None:
        lines += [t["no_best"], "", t["attribution"]]
        return "\n".join(lines) + "\n"

    w = best.window
    lines += [
        t["best"].format(
            day=_long_day(best.date, t),
            window=_window(w, lang),
            label=t["labels"][w.label].capitalize(),
            light=t["light"][_light(w.score)],
            confidence=t["confidence"][best.confidence],
        ),
        "",
    ]
    for d in days:
        if d is best:
            continue
        name = t["short_weekdays"][d.date.weekday()]
        if d.window is None:
            lines.append(f"- {t['no_light'].format(day=name)}")
            continue
        lines.append("- " + t["line"].format(
            day=name,
            window=_window(d.window, lang),
            label=t["labels"][d.window.label],
            light=t["light"][_light(d.window.score)],
            confidence=t["confidence"][d.confidence],
        ))
    tip = _light(w.score)
    if tip == "good" and best.confidence == LOW:
        tip = "uncertain"
    lines += ["", t["tip"][tip], "", t["attribution"]]
    return "\n".join(lines) + "\n"


def word_count(text: str) -> int:
    """Words as a reader counts them: markdown markers and dashes are not words."""
    return sum(1 for token in text.split() if any(c.isalnum() for c in token))
