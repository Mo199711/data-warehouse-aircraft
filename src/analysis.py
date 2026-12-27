"""Analyses sur le datamart : indicateurs, contrôle des horaires, modèle de durée."""
from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import GroupKFold, cross_validate

from .schedule import features
from .warehouse import query

DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


# ---------------------------------------------------------------- indicateurs

def kpi_hubs_by_day(con: sqlite3.Connection, hubs=("AMS", "CDG", "ORY")) -> pd.DataFrame:
    sql = f"""
        SELECT f.CodeAP_Dep AS hub, d.NameDay AS jour, f.TakeOffDayOfWeek AS num, COUNT(*) AS vols
        FROM F_Flights f JOIN D_Days d ON d.DayOfWeek = f.TakeOffDayOfWeek
        WHERE f.CodeAP_Dep IN ({','.join(repr(h) for h in hubs)})
        GROUP BY 1, 2, 3 ORDER BY 1, 3"""
    return query(con, sql)


def kpi_destination_countries(con: sqlite3.Connection, origin_country: str | None = None) -> pd.DataFrame:
    where = f"WHERE dep.CodeCo = '{origin_country}'" if origin_country else ""
    sql = f"""
        SELECT arr.NameCo AS pays, COUNT(*) AS vols_semaine,
               COUNT(DISTINCT f.CodeAP_Dep || f.CodeAP_Arr) AS liaisons,
               ROUND(AVG(f.DistanceKm)) AS distance_moy_km
        FROM F_Flights f
        JOIN D_Airports dep ON dep.CodeAP = f.CodeAP_Dep
        JOIN D_Airports arr ON arr.CodeAP = f.CodeAP_Arr
        {where}
        GROUP BY arr.NameCo ORDER BY vols_semaine DESC"""
    return query(con, sql)


def kpi_aircraft_models(con: sqlite3.Connection) -> pd.DataFrame:
    sql = """
        SELECT m.NameAM AS modele, COUNT(*) AS vols_semaine,
               ROUND(AVG(f.DistanceKm)) AS distance_moy_km,
               ROUND(SUM(f.DistanceKm)) AS km_semaine
        FROM F_Flights f JOIN D_Aircraft_Models m ON m.CodeAM = f.CodeAM
        GROUP BY m.NameAM ORDER BY vols_semaine DESC"""
    return query(con, sql)


def kpi_summary(con: sqlite3.Connection) -> pd.DataFrame:
    sql = """
        SELECT COUNT(*) AS vols_semaine,
               COUNT(DISTINCT CodeAP_Dep || CodeAP_Arr) AS liaisons,
               COUNT(DISTINCT CodeAP_Dep) AS aeroports_depart,
               COUNT(DISTINCT CodeAP_Arr) AS aeroports_arrivee,
               COUNT(DISTINCT CodeC_Operating) AS compagnies_operantes,
               ROUND(100.0 * AVG(IsCodeshare), 1) AS pct_partage_de_code,
               ROUND(AVG(DistanceKm)) AS distance_moy_km
        FROM F_Flights"""
    return query(con, sql)


# ---------------------------------------------------------------- horaires

def flight_table(con: sqlite3.Connection) -> pd.DataFrame:
    sql = """
        SELECT f.CodeFR, f.NumVol, f.CodeAP_Dep, f.CodeAP_Arr, f.CodeAM, c.NameC AS operateur,
               f.TakeOffDayOfWeek, f.LandingDayOfWeek, fr.TakeOffTime, fr.LandingTime,
               f.DistanceKm, f.Eastbound, f.TimeReference, f.ScheduledMinutes, f.ScheduleAnomaly
        FROM F_Flights f
        JOIN Flight_References fr ON fr.CodeFR = f.CodeFR
        JOIN Companies c ON c.CodeC = f.CodeC_Operating
        WHERE f.ScheduledMinutes IS NOT NULL"""
    df = query(con, sql)
    df["route"] = df["CodeAP_Dep"] + "-" + df["CodeAP_Arr"]
    return df


def time_reference_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Où se trouvent les vols lus dans un fuseau commun : par opérateur et tranche de numéro."""
    tranche = pd.cut(df["NumVol"], [0, 499, 999, 1999, 4999, 9999],
                     labels=["1-499", "500-999", "1000-1999", "2000-4999", "5000-9999"])
    g = df.assign(tranche=tranche, commun=df["TimeReference"].eq("commun"))
    out = g.groupby(["operateur", "tranche"], observed=True).agg(
        vols=("CodeFR", "size"), vols_fuseau_commun=("commun", "sum"),
        anomalies=("ScheduleAnomaly", "sum")).reset_index()
    return out[out["vols_fuseau_commun"] > 0].sort_values("vols_fuseau_commun", ascending=False)


def duration_models(df: pd.DataFrame, n_splits: int = 5) -> tuple[pd.DataFrame, dict]:
    """Compare des modèles de durée programmée, en validation croisée groupée par liaison.

    Le regroupement par liaison évite qu'un même trajet (programmé jusqu'à 7 fois
    par semaine) se retrouve à la fois dans l'apprentissage et dans le test.
    """
    X = features(df["DistanceKm"], df["Eastbound"])
    Xm = np.column_stack([X, pd.factorize(df["CodeAM"])[0]])
    y = df["ScheduledMinutes"].to_numpy(dtype=float)
    groups = df["route"].to_numpy()
    cv = GroupKFold(n_splits=n_splits)
    models = {
        "moyenne (référence)": (DummyRegressor(), X),
        "linéaire : distance": (LinearRegression(), X[:, :1]),
        "linéaire : distance et sens est/ouest": (LinearRegression(), X),
        "gradient boosting : distance, sens, modèle d'avion": (
            HistGradientBoostingRegressor(categorical_features=[2], random_state=0), Xm),
    }
    rows = []
    for name, (model, data) in models.items():
        s = cross_validate(model, data, y, groups=groups, cv=cv,
                           scoring=("neg_mean_absolute_error", "r2"))
        rows.append({"modele": name, "mae_min": -s["test_neg_mean_absolute_error"].mean(),
                     "mae_ecart_type": s["test_neg_mean_absolute_error"].std(),
                     "r2": s["test_r2"].mean()})
    lin = LinearRegression().fit(X, y)
    coefs = {"constante_min": lin.intercept_, "min_par_1000km": lin.coef_[0],
             "effet_est_min_par_1000km": lin.coef_[1]}
    return pd.DataFrame(rows), coefs
