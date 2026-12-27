"""Calculs géographiques et horaires."""
from __future__ import annotations

import numpy as np
import pandas as pd

EARTH_RADIUS_KM = 6371.0088
# Semaine de référence au milieu de la saison IATA d'hiver 2019 (W19 : 27/10/2019 au 28/03/2020)
REFERENCE_MONDAY = pd.Timestamp("2020-01-13")


def haversine_km(lat1, lon1, lat2, lon2):
    """Distance orthodromique en km. Les angles sont en degrés et convertis en radians."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(v, dtype=float)) for v in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def eastbound(lat1, lon1, lat2, lon2):
    """True si le cap initial a une composante vers l'est."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(v, dtype=float)) for v in (lat1, lon1, lat2, lon2))
    return np.sin(lon2 - lon1) * np.cos(lat2) > 0


def _to_utc(local: pd.Series, tz: pd.Series) -> pd.Series:
    out = pd.Series(pd.NaT, index=local.index, dtype="datetime64[ns, UTC]")
    for zone, idx in local.groupby(tz).groups.items():
        out.loc[idx] = local.loc[idx].dt.tz_localize(zone, ambiguous="NaT",
                                                     nonexistent="NaT").dt.tz_convert("UTC")
    return out


def scheduled_minutes(takeoff_day, takeoff_time, landing_day, landing_time, tz_dep, tz_arr,
                      monday: pd.Timestamp = REFERENCE_MONDAY) -> pd.Series:
    """Durée programmée en minutes, à partir d'heures LOCALES et des fuseaux.

    Le jour d'arrivée est pris dans la même semaine ou la suivante
    (décalage (jour_arrivée - jour_départ) modulo 7).
    """
    takeoff_day = pd.Series(takeoff_day).astype(int).reset_index(drop=True)
    landing_day = pd.Series(landing_day).astype(int).reset_index(drop=True)
    dep_local = (monday + pd.to_timedelta(takeoff_day - 1, unit="D")
                 + pd.to_timedelta(pd.Series(takeoff_time).reset_index(drop=True) + ":00"))
    offset = (landing_day - takeoff_day) % 7
    arr_local = (dep_local.dt.normalize() + pd.to_timedelta(offset, unit="D")
                 + pd.to_timedelta(pd.Series(landing_time).reset_index(drop=True) + ":00"))
    n = len(takeoff_day)
    tz_dep = pd.Series([tz_dep] * n) if isinstance(tz_dep, str) else pd.Series(tz_dep).reset_index(drop=True)
    tz_arr = pd.Series([tz_arr] * n) if isinstance(tz_arr, str) else pd.Series(tz_arr).reset_index(drop=True)
    dep = _to_utc(dep_local, tz_dep)
    arr = _to_utc(arr_local, tz_arr)
    return (arr - dep).dt.total_seconds() / 60
