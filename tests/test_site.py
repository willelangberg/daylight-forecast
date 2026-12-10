import re
from datetime import date, datetime

import pytest

from conftest import MODELS_SAMPLE, TZ
from daylight.config import load_config
from daylight.site import BINS, _bin, build_page, collect, write_site
from test_message import MEDICAL
from test_verify import _write_forecast, CITY, SMHI
from daylight.verify import observe

GENERATED = datetime(2026, 12, 10, 9, 59, tzinfo=TZ)


@pytest.fixture
def weeks(tmp_path):
    return collect(load_config(), sample=MODELS_SAMPLE, data_dir=tmp_path)


@pytest.mark.parametrize("lang", ["en", "sv"])
def test_page_has_every_city_and_no_medical_claims(weeks, lang):
    html = build_page(weeks, lang, GENERATED)
    assert html.startswith("<!DOCTYPE html>")
    assert f'<html lang="{lang}">' in html
    for slug in ["stockholm", "goteborg", "malmo", "umea"]:
        assert f'id="city-{slug}"' in html and f'data-city="{slug}"' in html
    assert "Open-Meteo.com" in html and "SMHI" in html
    text = re.sub(r"<[^>]+>", " ", html.split("<script>")[0])
    assert not MEDICAL.search(text)


def test_heatmap_has_one_cell_per_day_and_column_and_marks_windows(weeks):
    html = build_page(weeks, "en", GENERATED)
    stockholm = html.split('id="city-stockholm"')[1].split("</section>")[0]
    cells = re.findall(r'<div class="c[ "]', stockholm)
    columns = len(re.findall(r'<div class="hl">', stockholm))
    assert len(cells) == 7 * columns
    marked = len(re.findall(r'class="c s\d w"', stockholm))
    assert marked == sum(len(d.window.hours) for d in weeks[0].days if d.window)


def test_every_daylight_cell_has_a_tooltip_with_its_score(weeks):
    html = build_page(weeks, "en", GENERATED)
    tips = re.findall(r'data-tip="(\d+) · ([^"]+)"', html)
    assert tips and all(0 <= int(score) <= 100 for score, _ in tips)


def test_swedish_page_links_back_to_english(weeks):
    html = build_page(weeks, "sv", GENERATED)
    assert 'href="../" hreflang="en"' in html
    assert "Dagsljusprognos" in html and "Visa som tabell" in html


def test_bins_cover_every_score():
    assert [_bin(s) for s in (0, 19, 20, 59, 60, 100)] == [0, 0, 1, 2, 3, 4]
    assert BINS[0][0] == 0 and BINS[-1][1] == 100


def test_city_names_are_escaped(weeks):
    weeks[0].city = weeks[0].city.__class__("<b>Evil</b>", 59.33, 18.07, "Europe/Stockholm")
    html = build_page(weeks, "en", GENERATED)
    assert "<b>Evil</b>" not in html and "&lt;b&gt;Evil&lt;/b&gt;" in html


def test_accuracy_table_appears_once_data_exists(tmp_path):
    _write_forecast(tmp_path, "2026-12-09", lead=1, window=("10:00", "12:00"))
    observe(CITY, date(2026, 12, 10), tmp_path, raw=SMHI)
    weeks = collect(load_config(), sample=MODELS_SAMPLE, data_dir=tmp_path)
    html = build_page(weeks, "en", GENERATED)
    stockholm = html.split('id="city-stockholm"')[1].split("</section>")[0]
    assert "<td>1 day</td><td>1</td><td>1</td><td>100%</td>" in stockholm
    assert "Nothing to check yet" in html  # the other cities have no data


def test_write_site_makes_both_languages(weeks, tmp_path):
    paths = write_site(weeks, GENERATED, tmp_path)
    assert [p.relative_to(tmp_path).as_posix() for p in paths] == ["index.html", "sv/index.html"]
