"""Mesures de vol : distance, durée programmée et contrôle de cohérence des horaires.

Les horaires de la source sont annoncés en heure locale. La durée réelle se
calcule donc en convertissant chaque heure en UTC avec le fuseau de l'aéroport
(la version d'origine soustrayait directement les heures locales).

Contrôle : la durée programmée d'un vol dépend surtout de la distance. Une
régression robuste (Huber) durée ~ distance + distance x sens est/ouest sert de
référence. Pour chaque liaison, on compare deux lectures des horaires :
heures locales de chaque aéroport (lecture annoncée) et heures exprimées dans
un fuseau commun aux deux aéroports (UTC ou heure du hub : la durée est la
même). Une liaison passe en lecture « commun » seulement si cette lecture
colle au modèle (écart médian <= 60 min) et divise au moins par deux l'écart
de la lecture locale. Les vols qui restent
incohérents sont signalés, pas corrigés.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import HuberRegressor

from .geo import eastbound, haversine_km, scheduled_minutes

TOLERANCE_MIN = 60.0


def features(distance_km, east) -> np.ndarray:
    d = np.asarray(distance_km, dtype=float) / 1000
    return np.column_stack([d, d * np.asarray(east, dtype=float)])


def robust_fit(X: np.ndarray, y: np.ndarray) -> HuberRegressor:
    ok = y > 0
    return HuberRegressor(max_iter=500).fit(X[ok], y[ok])


def compute_metrics(fr: pd.DataFrame, airport_geo: pd.DataFrame, log: list | None = None) -> pd.DataFrame:
    g = airport_geo.set_index("CodeAP")
    fr = fr[fr["CodeAP_Dep"].isin(g.index) & fr["CodeAP_Arr"].isin(g.index)].reset_index(drop=True)
    dep, arr = g.loc[fr["CodeAP_Dep"]], g.loc[fr["CodeAP_Arr"]]
    coords = (dep["Latitude"].to_numpy(), dep["Longitude"].to_numpy(),
              arr["Latitude"].to_numpy(), arr["Longitude"].to_numpy())
    times = (fr["TakeOffDayOfWeek"], fr["TakeOffTime"].str[:5], fr["LandingDayOfWeek"], fr["LandingTime"].str[:5])
    out = pd.DataFrame({
        "CodeFR": fr["CodeFR"].to_numpy(),
        "route": (fr["CodeAP_Dep"] + "-" + fr["CodeAP_Arr"]).to_numpy(),
        "DistanceKm": haversine_km(*coords).round(1),
        "Eastbound": eastbound(*coords).astype(int),
        "MinutesLocal": scheduled_minutes(*times, dep["TimeZone"], arr["TimeZone"]).to_numpy(),
        "MinutesUtc": scheduled_minutes(*times, "UTC", "UTC").to_numpy(),
    })
    X = features(out["DistanceKm"], out["Eastbound"])

    first = robust_fit(X, out["MinutesLocal"].to_numpy())
    pred = first.predict(X)
    err = pd.DataFrame({"route": out["route"], "local": (out["MinutesLocal"] - pred).abs(),
                        "utc": (out["MinutesUtc"] - pred).abs()})
    med = err.groupby("route")[["local", "utc"]].median()
    utc_routes = med.index[(med["utc"] <= TOLERANCE_MIN) & (med["utc"] < 0.5 * med["local"])]
    out["TimeReference"] = np.where(out["route"].isin(utc_routes), "commun", "local")
    minutes = np.where(out["TimeReference"] == "commun", out["MinutesUtc"], out["MinutesLocal"])
    out["ScheduledMinutes"] = pd.array(np.round(minutes), dtype="Int64")

    model = robust_fit(X, minutes)
    resid = minutes - model.predict(X)
    ok = minutes > 0
    mad = np.median(np.abs(resid[ok] - np.median(resid[ok])))
    threshold = max(5 * 1.4826 * mad, TOLERANCE_MIN)
    out["ScheduleAnomaly"] = ((~ok) | (np.abs(resid) > threshold)).astype(int)
    out.attrs.update(threshold=threshold, model=model, utc_routes=len(utc_routes))

    if log is not None:
        log.append({"etape": "mesures", "controle": "vols dont les horaires ne sont cohérents que lus dans un fuseau commun",
                    "lignes": int((out["TimeReference"] == "commun").sum()),
                    "action": f"{len(utc_routes)} liaisons relues dans un fuseau commun"})
        log.append({"etape": "mesures", "controle": "durée nulle, négative ou incohérente avec la distance",
                    "lignes": int(out["ScheduleAnomaly"].sum()),
                    "action": f"signalés (écart au modèle > {threshold:.0f} min), exclus des analyses de durée"})
    return out
