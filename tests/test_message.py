import re
from datetime import date

import pytest

from conftest import MODELS, STOCKHOLM, load_models_raw, one_clear_day, overcast_week, parsed
from daylight.config import Confidence, Scoring
from daylight.main import run
from daylight.message import MAX_WORDS, compose, word_count
from daylight.score import forecast_days

WEEKS = {
    "real": load_models_raw,
    "overcast": overcast_week,
    "one_clear": lambda: one_clear_day(date(2026, 12, 13)),
}
# Wording that would turn wellbeing guidance into a medical claim.
MEDICAL = re.compile(
    r"depress|treat|cure|prevent|diagnos|therap|disorder|symptom|\bSAD\b|"
    r"behandl|bota|förebygg|diagnos|terapi|sjukdom|symtom",
    re.IGNORECASE,
)


def message(raw, lang):
    days = forecast_days(parsed(raw), MODELS[0], STOCKHOLM, Scoring(), Confidence())
    return compose(days, STOCKHOLM, lang)


@pytest.mark.parametrize("week", WEEKS)
@pytest.mark.parametrize("lang", ["en", "sv"])
def test_message_is_short_and_makes_no_medical_claims(week, lang):
    text = message(WEEKS[week](), lang)
    assert word_count(text) <= MAX_WORDS
    assert not MEDICAL.search(text)


def test_english_message_has_every_part():
    text = message(one_clear_day(date(2026, 12, 13)), "en")
    assert "Daylight forecast for Stockholm, weeks 50–51" in text
    assert "Sunrise 08:33–08:40, sunset 14:46–14:48." in text
    assert "Best light: Sunday 13 Dec, " in text
    assert "Clear sky, good light" in text
    day_lines = [line for line in text.splitlines() if line.startswith("- ")]
    assert [line[2:5] for line in day_lines] == ["Thu", "Fri", "Sat", "Mon", "Tue", "Wed"]
    assert "Tip:" in text
    assert "Open-Meteo.com" in text


def test_swedish_message_uses_swedish_words_and_times():
    text = message(one_clear_day(date(2026, 12, 13)), "sv")
    assert "Dagsljusprognos för Stockholm, vecka 50–51" in text
    assert "Bäst ljus: söndag 13 dec, " in text
    assert "Klart, gott ljus" in text
    assert re.search(r"\d\d\.\d\d–\d\d\.\d\d", text)
    assert "Tips:" in text
    assert "lågt molntäcke" in text


def test_overcast_week_gets_the_grey_weather_tip():
    text = message(overcast_week(), "en")
    assert "weak light" in text
    assert "even under thick cloud" in text


def test_uncertain_best_day_says_so():
    text = message(load_models_raw(), "en")  # MET Nordic alone sees sun on the 16th
    assert "low confidence" in text
    assert "the models disagree" in text


def test_unknown_language_is_refused():
    with pytest.raises(ValueError, match="Unknown language"):
        message(overcast_week(), "de")


def test_run_saves_the_message_with_the_date_in_the_file_name(tmp_path):
    sample = tmp_path / "week.json"
    sample.write_text(__import__("json").dumps(one_clear_day(date(2026, 12, 13))), encoding="utf-8")
    text, path = run("sv", sample=sample, output_dir=tmp_path / "out")
    assert path.name == "2026-12-10_stockholm_sv.md"
    assert path.read_text(encoding="utf-8") == text
