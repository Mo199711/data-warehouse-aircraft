"""Construit data/airports_geo.csv : coordonnées et fuseau horaire des aéroports.

Source : OurAirports (https://ourairports.com/data/), données dans le domaine public.
Le fuseau horaire IANA est déduit des coordonnées avec timezonefinder.
Ce script n'est utile que pour régénérer le fichier, déjà versionné dans le dépôt.

    pip install timezonefinder
    python scripts/fetch_airports_geo.py
"""
from pathlib import Path

import pandas as pd
from timezonefinder import TimezoneFinder

URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    codes = set(
        pd.read_csv(ROOT / "data" / "raw" / "aeroports.csv", header=None,
                    keep_default_na=False, encoding="utf-8")[0]
    )
    allrows = pd.read_csv(URL, keep_default_na=False, usecols=[
        "iata_code", "type", "scheduled_service", "iso_country",
        "latitude_deg", "longitude_deg", "keywords"])
    oa = allrows[allrows["iata_code"].isin(codes)].drop_duplicates("iata_code")
    # Codes fermés ou renommés (TXL Berlin-Tegel, TSE devenu NQZ) : OurAirports
    # les garde dans le champ keywords.
    missing = codes - set(oa["iata_code"])
    kw = allrows.assign(code=allrows["keywords"].str.split(r",\s*")).explode("code")
    kw = kw[kw["code"].isin(missing)].drop_duplicates("code")
    oa = pd.concat([oa, kw.assign(iata_code=kw["code"])])[allrows.columns]
    tf = TimezoneFinder()
    oa["tz"] = [tf.timezone_at(lng=lon, lat=lat)
                for lat, lon in zip(oa["latitude_deg"], oa["longitude_deg"])]
    out = oa.rename(columns={"iata_code": "CodeAP", "latitude_deg": "lat",
                             "longitude_deg": "lon"})
    out = out[["CodeAP", "iso_country", "type", "scheduled_service", "lat", "lon", "tz"]]
    out = out.sort_values("CodeAP")
    out.to_csv(ROOT / "data" / "airports_geo.csv", index=False, float_format="%.5f")
    print(f"{len(out)} aéroports écrits sur {len(codes)} codes demandés")


if __name__ == "__main__":
    main()
