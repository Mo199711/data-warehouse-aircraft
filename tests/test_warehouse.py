import numpy as np
import pandas as pd
import pytest

from src import etl, warehouse
from src.geo import haversine_km, scheduled_minutes


# ---------------------------------------------------------------- fonctions unitaires

def test_clean_city_name_coupe_et_retire_les_espaces():
    names = pd.Series(["Buenos Aires (Ezeiza)", "Graz, Styria", "Bâle/Mulhouse", "Paris"])
    assert etl.clean_city_name(names).tolist() == ["Buenos Aires", "Graz", "Bâle", "Paris"]


def test_haversine():
    assert haversine_km(0, 0, 0, 0) == pytest.approx(0)
    # 1 degré le long de l'équateur = 2 * pi * R / 360
    assert haversine_km(0, 0, 0, 1) == pytest.approx(2 * np.pi * 6371.0088 / 360, rel=1e-9)
    assert haversine_km(48.0, 2.0, 40.0, -74.0) == pytest.approx(haversine_km(40.0, -74.0, 48.0, 2.0))


def test_duree_convertie_en_utc():
    # Paris 10:00 (UTC+1 en janvier) -> New York 12:30 (UTC-5) le même jour : 8 h 30
    m = scheduled_minutes([1], ["10:00"], [1], ["12:30"], ["Europe/Paris"], ["America/New_York"])
    assert m.iloc[0] == 510
    # Vol de nuit du dimanche au lundi : le décalage de jour passe la fin de semaine
    m = scheduled_minutes([7], ["23:00"], [1], ["01:00"], "UTC", "UTC")
    assert m.iloc[0] == 120


# ---------------------------------------------------------------- entrepôt complet

@pytest.fixture(scope="module")
def built():
    log = []
    tables = etl.build_warehouse_tables(log)
    con = warehouse.build(tables)
    yield tables, con, pd.DataFrame(log)
    con.close()


def test_integrite_referentielle(built):
    _, con, _ = built
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_chaque_vol_a_ses_roles(built):
    tables, con, _ = built
    fr = tables["Flight_References"]
    roles = tables["Companies_FR_Roles"]
    assert len(fr) == 16_497
    assert fr["CodeFR"].between(10_000_000, 99_999_999).all()
    assert set(roles["CodeFR"]) == set(fr["CodeFR"])
    counts = roles.groupby("CodeR").size()
    assert counts[1] == counts[3] == len(fr)  # Operating et Owner pour chaque vol
    assert counts[2] == 8_218  # Marketing seulement si renseigné (pas '#N/A')
    n = con.execute("SELECT COUNT(*) FROM V_Operated_Flight_References").fetchone()[0]
    assert n == len(fr)


def test_premier_vol_relie_a_ses_compagnies(built):
    """Le premier vol de la source garde ses compagnies (l'original décalait d'un vol)."""
    tables, con, _ = built
    row = con.execute("""
        SELECT fr.CodeAP_Dep, fr.CodeAP_Arr, op.NameC, mk.NameC
        FROM F_Flights f JOIN Flight_References fr ON fr.CodeFR = f.CodeFR
        JOIN Companies op ON op.CodeC = f.CodeC_Operating
        JOIN Companies mk ON mk.CodeC = f.CodeC_Marketing
        ORDER BY f.CodeFR LIMIT 1""").fetchone()
    assert row == ("MEX", "CDG", "Sky Bahamas", "Sham Wing Airlines")


def test_aeroports_homonymes_et_noms_abimes(built):
    tables, _, _ = built
    fr = tables["Flight_References"]
    codes = set(fr["CodeAP_Dep"]) | set(fr["CodeAP_Arr"])
    assert {"NCL", "FAO", "IST", "GDN", "WRO", "OTP", "LJU", "BRI"} <= codes
    assert not {"NTL", "ZFA", "NCS"} & codes  # Newcastle (Australie), Faro (Canada)
    assert fr[["CodeAP_Dep", "CodeAP_Arr"]].notna().all().all()


def test_pays_complets(built):
    tables, _, _ = built
    countries = tables["Countries"].set_index("CodeCo")["NameCo"]
    assert countries["NA"] == "Namibia"  # 'NA' ne doit pas devenir une valeur manquante
    assert {"SS", "RS", "ME", "XK"} <= set(countries.index)
    assert "XX" not in countries.index


def test_mesures_de_vol(built):
    tables, _, _ = built
    m = tables["Flight_Metrics"]
    assert len(m) == len(tables["Flight_References"])
    assert (m["DistanceKm"] > 0).all()
    clean = m[m["ScheduleAnomaly"] == 0]
    assert (clean["ScheduledMinutes"] > 0).all()
    assert m["ScheduleAnomaly"].mean() < 0.05
