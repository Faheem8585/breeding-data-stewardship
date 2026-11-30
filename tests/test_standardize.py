import pytest

from bds.standardize import MasterData, normalise_code, parse_date, parse_value


@pytest.fixture(scope="module")
def md():
    return MasterData.load()


@pytest.mark.parametrize("raw,expected", [
    ("kws_sb 1002 ", "KWS-SB-1002"), ("SB1002", "KWS-SB-1002"), ("KWS--ZM-2001", "KWS-ZM-2001"),
])
def test_normalise_code(raw, expected):
    assert normalise_code(raw) == expected


def test_germplasm_resolution_methods(md):
    assert md.resolve_germplasm("KWS-SB-1001", "sugar_beet").method == "exact"
    assert md.resolve_germplasm("kws-sb-1001", "sugar_beet").method == "synonym"
    assert md.resolve_germplasm("sb1001", "sugar_beet").method == "normalised"
    typo = md.resolve_germplasm("KWS-SB-l001", "sugar_beet")
    assert typo.method == "fuzzy" and typo.germplasm_id is not None


def test_fuzzy_never_merges_a_longer_code(md):
    """'KWS-ZM-2009X' may be a new line; it must not silently become KWS-ZM-2009."""
    r = md.resolve_germplasm("KWS-ZM-2009X", "maize")
    assert r.germplasm_id is None and r.candidate == "KWS-ZM-2009"


def test_fuzzy_respects_crop(md):
    assert md.resolve_germplasm("KWS-SB-1001", "maize").germplasm_id is None


@pytest.mark.parametrize("alias", ["EINBECK", "Einb.", "Einbek", "Poznań", "Kl. Wanzleben"])
def test_location_aliases(md, alias):
    assert md.resolve_location(alias) is not None


@pytest.mark.parametrize("raw", ["", "NA", "-", "999", "n/a", "."])
def test_missing_tokens(raw):
    assert parse_value(raw) is None


def test_decimal_comma_and_dates():
    assert parse_value("12,5") == 12.5
    assert parse_date("12.04.2025") == parse_date("2025-04-12") == parse_date("04/12/2025")
