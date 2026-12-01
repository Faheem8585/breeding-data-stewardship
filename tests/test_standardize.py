import pytest

from bds.config import load_settings
from bds.standardize import MasterData, UnitConverter, normalise_code, parse_date, parse_value

MISSING = {"", "na", "n/a", "-", ".", "999"}


@pytest.fixture(scope="module")
def md():
    st = load_settings()
    return MasterData.load(st.master_dir, st.raw["germplasm_matching"])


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


def test_resolution_respects_crop(md):
    assert md.resolve_germplasm("KWS-SB-1001", "maize").germplasm_id is None


@pytest.mark.parametrize("alias", ["EINBECK", "Einb.", "Einbek", "Poznań", "Kl. Wanzleben", "Norwich UK"])
def test_location_aliases(md, alias):
    assert md.resolve_location(alias) is not None


@pytest.mark.parametrize("raw", ["", "NA", "-", "999", "n/a", "."])
def test_missing_tokens(raw):
    assert parse_value(raw, MISSING) is None


def test_decimal_comma_and_date_formats():
    assert parse_value("12,5", MISSING) == 12.5
    fmts = ["%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y"]
    assert parse_date("12.04.2025", fmts) == parse_date("2025-04-12", fmts) == parse_date("04/12/2025", fmts)
    assert parse_date("TBC", fmts) is None


def test_unit_conversions():
    uc = UnitConverter(load_settings())
    assert uc.convert(750.0, "dt/ha", "t/ha", None)[0] == 75.0
    assert uc.convert(2.65, "m", "cm", None)[0] == 265.0
    assert uc.convert(8.1, "kg/plot", "t/ha", 10.8)[0] == pytest.approx(7.5, abs=1e-3)
    assert uc.convert(8.1, "kg/plot", "t/ha", None)[1] == "not_convertible"   # plot area required
    assert uc.convert(1.0, "bushel/acre", "t/ha", None)[1] == "not_convertible"
    assert uc.canonical("Pfl./Parzelle") == "plants/plot"
