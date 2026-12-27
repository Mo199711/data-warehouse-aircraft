"""Extraction, contrôle qualité et mise en forme des données sources.

Chaque fonction renvoie des DataFrames au format exact des tables de
l'entrepôt (voir sql/schema.sql) et consigne ses corrections dans un
journal de qualité (liste de dictionnaires).
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .geo import haversine_km
from .schedule import compute_metrics

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
GEO = ROOT / "data" / "airports_geo.csv"

ROLES = {1: "Operating", 2: "Marketing", 3: "Owner"}

# Codes ISO 3166-1 alpha-2 utilisés par les villes et les aéroports mais absents
# de la table des pays fournie (XK, Kosovo, est un code provisoire usuel).
MISSING_COUNTRIES = {
    "BL": "Saint Barthélemy", "BQ": "Bonaire, Sint Eustatius and Saba",
    "CW": "Curaçao", "GG": "Guernsey", "JE": "Jersey", "ME": "Montenegro",
    "MF": "Saint Martin (French part)", "RS": "Serbia", "SS": "South Sudan",
    "SX": "Sint Maarten (Dutch part)", "XK": "Kosovo",
}

FLIGHT_COLUMNS = {
    "Saison": "Saison", "Compagnie Operating": "Operating",
    "Numéro de vol": "NumVol", "Compagnie Marketing": "Marketing",
    "Numéro de vol Marketing": "NumVolMarketing",
    "Aéroport de départ": "NameAP_Dep", "Aéroport d'arrivée": "NameAP_Arr",
    "Jour de départ en Local": "TakeOffDayOfWeek",
    "Jour d'arrivée  en Local": "LandingDayOfWeek",
    "Heure de départ en Local": "TakeOffTime",
    "Heure d'arrivée en Local": "LandingTime",
    "Date de début de période": "DebutPeriode", "Date de fin  de période": "FinPeriode",
    "Compagnie propriétaire": "Owner", "Type Avion": "NameAM",
}

TYPE_RANK = {"large_airport": 0, "medium_airport": 1, "small_airport": 2}


def note(log: list, etape: str, controle: str, lignes: int, action: str) -> None:
    log.append({"etape": etape, "controle": controle, "lignes": int(lignes), "action": action})


def clean_city_name(names: pd.Series) -> pd.Series:
    """Coupe le nom au premier '(', ',' ou '/' puis retire les espaces.

    Reprend la règle du trigger d'origine, en ajoutant le TRIM qui manquait :
    'Buenos Aires (EZE)' devenait 'Buenos Aires ' et ne trouvait pas sa ville.
    """
    return names.astype(str).str.split(r"[(,/]", n=1, regex=True).str[0].str.strip()


# ---------------------------------------------------------------- référentiels

def load_countries(log: list, path: Path = RAW / "pays.csv") -> pd.DataFrame:
    # keep_default_na=False : sinon 'NA' (Namibie) devient une valeur manquante
    raw = pd.read_csv(path, keep_default_na=False, dtype=str, encoding="utf-8")
    countries = raw[["CodeCo", "NameCo"]].copy()
    bad = ~countries["CodeCo"].str.fullmatch(r"[A-Z]{2}")
    note(log, "pays", "code pays hors format 2 majuscules", bad.sum(), "rejet")
    countries = countries[~bad]
    extra = pd.DataFrame({"CodeCo": list(MISSING_COUNTRIES), "NameCo": list(MISSING_COUNTRIES.values())})
    extra = extra[~extra["CodeCo"].isin(countries["CodeCo"])]
    note(log, "pays", "codes ISO utilisés mais absents de la table", len(extra),
         "ajout du pays réel (au lieu d'un pays fictif 'XX')")
    return pd.concat([countries, extra]).sort_values("CodeCo").reset_index(drop=True)


def load_cities(countries: pd.DataFrame, log: list, path: Path = RAW / "villes.csv") -> pd.DataFrame:
    cities = pd.read_csv(path, keep_default_na=False, dtype=str, encoding="utf-8")
    cities["NameCi"] = cities["NameCi"].str.strip()
    dup = cities.duplicated(["NameCi", "CodeCo"])
    note(log, "villes", "doublons (nom, pays)", dup.sum(), "suppression")
    cities = cities[~dup]
    orphan = ~cities["CodeCo"].isin(countries["CodeCo"])
    note(log, "villes", "pays inconnu", orphan.sum(), "rejet")
    cities = cities[~orphan].sort_values(["CodeCo", "NameCi"]).reset_index(drop=True)
    cities.insert(0, "CodeCi", np.arange(1, len(cities) + 1))
    return cities[["CodeCi", "NameCi", "CodeCo"]]


def load_geo(path: Path = GEO) -> pd.DataFrame:
    geo = pd.read_csv(path, keep_default_na=False)
    geo["rank"] = geo["type"].map(TYPE_RANK).fillna(3) + np.where(geo["scheduled_service"] == "yes", 0, 10)
    return geo.set_index("CodeAP")


def load_airports(cities: pd.DataFrame, countries: pd.DataFrame, geo: pd.DataFrame, log: list,
                  path: Path = RAW / "aeroports.csv") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Renvoie (aéroports, villes complétées)."""
    ap = pd.read_csv(path, header=None, names=["CodeAP", "NameAP", "CodeCo", "NameCi"],
                     keep_default_na=False, dtype=str, encoding="utf-8")
    ap["NameAP"] = ap["NameAP"].str.strip()

    # Codes IATA en double : on garde la ligne dont le pays correspond à OurAirports
    dup = ap["CodeAP"].duplicated(keep=False)
    ap["geo_country"] = ap["CodeAP"].map(geo["iso_country"])
    ap["ok_country"] = (ap["CodeCo"] == ap["geo_country"]).astype(int)
    n_dup = ap.loc[dup, "CodeAP"].nunique()
    ap = ap.sort_values(["CodeAP", "ok_country"], ascending=[True, False], kind="stable")
    ap = ap.drop_duplicates("CodeAP").sort_index()
    note(log, "aéroports", "codes IATA en double (clé primaire violée)", n_dup,
         "une ligne gardée par code, celle dont le pays concorde avec OurAirports")

    bad = ~ap["CodeCo"].isin(countries["CodeCo"])
    note(log, "aéroports", "pays inconnu", bad.sum(), "rejet")
    ap = ap[~bad].copy()

    ap["city"] = clean_city_name(ap["NameCi"])
    empty = ap["city"] == ""
    ap.loc[empty, "city"] = ap.loc[empty, "NameAP"]
    note(log, "aéroports", "nom de ville vide", empty.sum(), "nom de l'aéroport utilisé comme ville")

    key = cities.set_index(["NameCi", "CodeCo"])["CodeCi"]
    idx = pd.MultiIndex.from_arrays([ap["city"], ap["CodeCo"]])
    ap["CodeCi"] = key.reindex(idx).to_numpy()
    raw_idx = pd.MultiIndex.from_arrays([ap["NameCi"].str.strip(), ap["CodeCo"]])
    ap["CodeCi"] = ap["CodeCi"].fillna(pd.Series(key.reindex(raw_idx).to_numpy(), index=ap.index))

    missing = ap[ap["CodeCi"].isna()][["city", "CodeCo"]].drop_duplicates()
    note(log, "aéroports", "ville absente de la table des villes", ap["CodeCi"].isna().sum(),
         f"création de {len(missing)} villes (le trigger d'origine supprimait l'aéroport)")
    if len(missing):
        start = int(cities["CodeCi"].max()) + 1
        new = pd.DataFrame({"CodeCi": np.arange(start, start + len(missing)),
                            "NameCi": missing["city"].to_numpy(), "CodeCo": missing["CodeCo"].to_numpy()})
        cities = pd.concat([cities, new], ignore_index=True)
        key = cities.set_index(["NameCi", "CodeCo"])["CodeCi"]
        idx = pd.MultiIndex.from_arrays([ap["city"], ap["CodeCo"]])
        ap["CodeCi"] = ap["CodeCi"].fillna(pd.Series(key.reindex(idx).to_numpy(), index=ap.index))
    ap["CodeCi"] = ap["CodeCi"].astype(int)
    return ap[["CodeAP", "NameAP", "CodeCi"]].reset_index(drop=True), cities


# ---------------------------------------------------------------- vols

def load_flights(log: list, path: Path = RAW / "vols_w19.csv") -> pd.DataFrame:
    # Les compagnies marketing absentes sont codées '#N/A' (erreur Excel) dans la source
    flights = pd.read_csv(path, sep=";", dtype=str, keep_default_na=False,
                          na_values=["", "#N/A"], encoding="utf-8")
    flights = flights.rename(columns=FLIGHT_COLUMNS)
    note(log, "vols", "compagnie marketing codée '#N/A'", flights["Marketing"].isna().sum(),
         "rôle Marketing non renseigné (vol sans partage de code)")
    dup = flights.duplicated()
    note(log, "vols", "lignes strictement identiques", dup.sum(), "suppression")
    flights = flights[~dup].reset_index(drop=True)
    for c in ["NumVol", "TakeOffDayOfWeek", "LandingDayOfWeek"]:
        flights[c] = flights[c].astype(int)
    for c in ["Operating", "Marketing", "Owner", "NameAM", "NameAP_Dep", "NameAP_Arr"]:
        flights[c] = flights[c].str.strip()
    return flights


def resolve_airport_names(flights: pd.DataFrame, airports: pd.DataFrame, geo: pd.DataFrame,
                          log: list) -> dict:
    """Associe chaque nom d'aéroport des vols à un code IATA.

    Le fichier des vols ne contient que des noms. L'original prenait le premier
    aéroport portant ce nom ; or 6 noms utilisés sont partagés par plusieurs
    aéroports (Newcastle renvoyait vers l'Australie au lieu du Royaume-Uni).
    Règle retenue : vols réguliers et grands aéroports d'abord (OurAirports),
    puis, à égalité, l'aéroport le plus proche des destinations associées.
    Les noms abîmés par l'encodage ('?stanbul') sont retrouvés par motif.
    """
    by_name = airports.groupby("NameAP")["CodeAP"].apply(list).to_dict()
    names = pd.unique(pd.concat([flights["NameAP_Dep"], flights["NameAP_Arr"]]))
    candidates, repaired = {}, 0
    for name in names:
        cand = by_name.get(name)
        if cand is None and "?" in name:
            pattern = re.compile("^" + re.escape(name).replace(r"\?", ".") + "$")
            cand = [c for n, codes in by_name.items() if pattern.match(n) for c in codes]
            repaired += bool(cand)
        candidates[name] = cand or []
    note(log, "vols", "noms d'aéroport abîmés par l'encodage ('?')", repaired, "retrouvés par motif")

    resolved = {n: c[0] for n, c in candidates.items() if len(c) == 1}
    ambiguous = {n: c for n, c in candidates.items() if len(c) > 1}
    for name, cand in ambiguous.items():
        rank = geo["rank"].reindex(cand).fillna(99)
        best = list(rank[rank == rank.min()].index)
        if len(best) > 1:
            others = pd.concat([flights.loc[flights["NameAP_Dep"] == name, "NameAP_Arr"],
                                flights.loc[flights["NameAP_Arr"] == name, "NameAP_Dep"]])
            others = [resolved[o] for o in others.unique() if o in resolved and resolved[o] in geo.index]
            if others:
                g = geo.loc[others]
                dist = {c: np.median(haversine_km(geo.at[c, "lat"], geo.at[c, "lon"], g["lat"], g["lon"]))
                        for c in best if c in geo.index}
                best = [min(dist, key=dist.get)] if dist else best
        resolved[name] = best[0]
    note(log, "vols", "noms d'aéroport partagés par plusieurs codes", len(ambiguous),
         "arbitrage OurAirports puis proximité (au lieu du premier trouvé)")
    unresolved = [n for n, c in candidates.items() if not c]
    note(log, "vols", "noms d'aéroport introuvables", len(unresolved), "vols rejetés")
    return resolved


def build_warehouse_tables(log: list | None = None) -> dict[str, pd.DataFrame]:
    """Charge toutes les sources et renvoie les tables de l'entrepôt."""
    log = [] if log is None else log
    geo = load_geo()
    countries = load_countries(log)
    cities = load_cities(countries, log)
    airports, cities = load_airports(cities, countries, geo, log)
    flights = load_flights(log)

    codes = resolve_airport_names(flights, airports, geo, log)
    flights["CodeAP_Dep"] = flights["NameAP_Dep"].map(codes)
    flights["CodeAP_Arr"] = flights["NameAP_Arr"].map(codes)
    lost = flights[["CodeAP_Dep", "CodeAP_Arr"]].isna().any(axis=1)
    flights = flights[~lost].reset_index(drop=True)
    same = flights["CodeAP_Dep"] == flights["CodeAP_Arr"]
    note(log, "vols", "départ et arrivée identiques", same.sum(), "rejet")
    flights = flights[~same].reset_index(drop=True)

    models = pd.DataFrame({"NameAM": sorted(flights["NameAM"].unique())})
    models.insert(0, "CodeAM", [f"AM{i:03d}" for i in range(1, len(models) + 1)])
    names = pd.concat([flights["Operating"], flights["Marketing"], flights["Owner"]]).dropna()
    companies = pd.DataFrame({"NameC": sorted(names.unique())})
    companies.insert(0, "CodeC", [f"C{i:03d}" for i in range(1, len(companies) + 1)])
    roles = pd.DataFrame({"CodeR": list(ROLES), "NameR": list(ROLES.values())})

    # Un seul identifiant par vol, partagé par les deux tables (l'original
    # numérotait à partir de 1 d'un côté et de 0 de l'autre : décalage d'un vol).
    flights["CodeFR"] = 10_000_001 + np.arange(len(flights))
    flights["CodeAM"] = flights["NameAM"].map(models.set_index("NameAM")["CodeAM"])
    fr = flights[["CodeFR", "NumVol", "TakeOffDayOfWeek", "LandingDayOfWeek", "TakeOffTime",
                  "LandingTime", "CodeAP_Dep", "CodeAP_Arr", "CodeAM"]].copy()
    fr["TakeOffTime"] = fr["TakeOffTime"] + ":00"
    fr["LandingTime"] = fr["LandingTime"] + ":00"

    code_c = companies.set_index("NameC")["CodeC"]
    links = []
    for code_r, role in ROLES.items():
        part = flights[["CodeFR", role]].dropna()
        links.append(pd.DataFrame({"CodeFR": part["CodeFR"], "CodeC": part[role].map(code_c), "CodeR": code_r}))
    fr_roles = pd.concat(links, ignore_index=True).sort_values(["CodeFR", "CodeR"]).reset_index(drop=True)

    used = pd.unique(pd.concat([fr["CodeAP_Dep"], fr["CodeAP_Arr"]]))
    g = geo.reindex(used).dropna(subset=["lat"])
    airport_geo = pd.DataFrame({"CodeAP": g.index, "Latitude": g["lat"].to_numpy(),
                                "Longitude": g["lon"].to_numpy(), "TimeZone": g["tz"].to_numpy()})
    note(log, "enrichissement", "aéroports desservis sans coordonnées", len(used) - len(g), "aucune")
    metrics = compute_metrics(fr, airport_geo, log)
    return {"Countries": countries, "Cities": cities, "Airports": airports,
            "Aircraft_Models": models, "Companies": companies, "Roles": roles,
            "Flight_References": fr, "Companies_FR_Roles": fr_roles, "Airport_Geo": airport_geo,
            "Flight_Metrics": metrics}
