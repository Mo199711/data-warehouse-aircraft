"""Construit l'entrepôt, le datamart et toutes les analyses ; écrit results/."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src import analysis, etl, warehouse
from src.schedule import features, robust_fit

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
DB = ROOT / "entrepot_aircraft.sqlite"


def bar_labels(ax, values):
    for y, v in enumerate(values):
        ax.text(v, y, f" {v}", va="center", fontsize=9)


def dashboard(countries, hubs, flights, models, path):
    fig, axes = plt.subplots(2, 2, figsize=(15, 10.5))
    c = countries.head(12).iloc[::-1]
    ax = axes[0, 0]
    ax.barh(c["pays"], c["vols_semaine"], color="#2b6cb0")
    ax.set_title("Pays d'arrivée : vols programmés par semaine (top 12)")
    ax.set_xlabel("vols par semaine")
    ax.set_xlim(0, c["vols_semaine"].max() * 1.12)
    bar_labels(ax, c["vols_semaine"])

    ax = axes[0, 1]
    colors = {"AMS": "#dd6b20", "CDG": "#2b6cb0", "ORY": "#38a169"}
    for hub, g in hubs.groupby("hub"):
        ax.plot(g["num"], g["vols"], marker="o", lw=2, label=hub, color=colors.get(hub))
    ax.set_xticks(range(1, 8), [d[:3] for d in analysis.DAYS])
    ax.set_ylim(0, hubs["vols"].max() * 1.15)
    ax.set_title("Départs par jour de la semaine depuis les trois hubs")
    ax.set_ylabel("vols")
    ax.legend(title="aéroport", loc="lower left")
    ax.grid(alpha=0.3)

    ax = axes[1, 0]
    ok = flights[flights["ScheduleAnomaly"] == 0]
    bad = flights[flights["ScheduleAnomaly"] == 1]
    utc = ok[ok["TimeReference"] == "commun"]
    for east, col, lab in [(1, "#2b6cb0", "vers l'est"), (0, "#dd6b20", "vers l'ouest")]:
        g = ok[(ok["Eastbound"] == east) & (ok["TimeReference"] == "local")]
        ax.scatter(g["DistanceKm"], g["ScheduledMinutes"] / 60, s=6, alpha=0.25, color=col, label=lab)
    ax.scatter(utc["DistanceKm"], utc["ScheduledMinutes"] / 60, s=10, alpha=0.5, color="#6b46c1",
               label=f"horaires lus dans un fuseau commun ({len(utc)} vols)")
    ax.scatter(bad["DistanceKm"], bad["ScheduledMinutes"] / 60, s=22, marker="x", color="#c53030",
               label=f"horaires incohérents ({len(bad)} vols)")
    model = robust_fit(features(ok["DistanceKm"], ok["Eastbound"]), ok["ScheduledMinutes"].to_numpy(float))
    x = np.linspace(0, flights["DistanceKm"].max(), 50)
    for east, col in [(1, "#2b6cb0"), (0, "#dd6b20")]:
        ax.plot(x, model.predict(features(x, np.full_like(x, east))) / 60, color=col, lw=2)
    ax.set_ylim(-2, 26)
    ax.set_xlabel("distance orthodromique (km)")
    ax.set_ylabel("durée programmée (h)")
    ax.set_title("Durée programmée selon la distance (heures converties en UTC)")
    ax.legend(loc="upper left", markerscale=2, fontsize=9)
    ax.grid(alpha=0.3)

    m = models.head(10).iloc[::-1]
    ax = axes[1, 1]
    ax.barh(m["modele"], m["vols_semaine"], color="#4a5568")
    ax.set_title("Modèles d'avion les plus programmés")
    ax.set_xlabel("vols par semaine")
    ax.set_xlim(0, m["vols_semaine"].max() * 1.12)
    bar_labels(ax, m["vols_semaine"])
    fig.suptitle("Datamart Aircraft : programme de vols de la saison d'hiver 2019 (W19)", fontsize=15)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    log = []
    tables = etl.build_warehouse_tables(log)
    con = warehouse.build(tables, DB)
    pd.DataFrame(log).to_csv(RESULTS / "qualite_donnees.csv", index=False)

    volumes = pd.DataFrame(
        [(t, con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
         for t in warehouse.LOAD_ORDER + ["V_Operated_Flight_References", "F_Flights"]],
        columns=["table", "lignes"])
    volumes.to_csv(RESULTS / "volumetrie_tables.csv", index=False)

    summary = analysis.kpi_summary(con)
    summary.to_csv(RESULTS / "indicateurs_generaux.csv", index=False)
    countries = analysis.kpi_destination_countries(con)
    countries.to_csv(RESULTS / "pays_arrivee.csv", index=False)
    models = analysis.kpi_aircraft_models(con)
    models.to_csv(RESULTS / "modeles_avion.csv", index=False)
    hubs = analysis.kpi_hubs_by_day(con)
    hubs.to_csv(RESULTS / "vols_par_jour_hubs.csv", index=False)

    flights = analysis.flight_table(con)
    reference = analysis.time_reference_summary(flights)
    reference.to_csv(RESULTS / "horaires_fuseau_commun.csv", index=False)
    flights[flights["ScheduleAnomaly"] == 1].drop(columns=["ScheduleAnomaly"]).to_csv(
        RESULTS / "anomalies_horaires.csv", index=False)

    clean = flights[flights["ScheduleAnomaly"] == 0]
    scores, coefs = analysis.duration_models(clean)
    scores.round(3).to_csv(RESULTS / "modeles_duree.csv", index=False)
    pd.Series(coefs).round(2).to_csv(RESULTS / "modele_duree_coefficients.csv", header=["valeur"])

    dashboard(countries, hubs, flights, models, RESULTS / "tableau_de_bord.png")
    con.close()

    pd.set_option("display.width", 220)
    print(pd.DataFrame(log).to_string(index=False))
    print(volumes.to_string(index=False))
    print(summary.T.to_string(header=False))
    print(countries.head(12).to_string(index=False))
    print(models.head(10).to_string(index=False))
    print(hubs.pivot(index="num", columns="hub", values="vols").to_string())
    print(reference.head(10).to_string(index=False))
    print(f"vols mesurés : {len(flights)}, fuseau commun : {(flights.TimeReference == 'commun').sum()}, "
          f"anomalies : {flights.ScheduleAnomaly.sum()} sur {flights.loc[flights.ScheduleAnomaly == 1, 'route'].nunique()} liaisons")
    print(scores.round(2).to_string(index=False))
    print({k: round(float(v), 2) for k, v in coefs.items()})


if __name__ == "__main__":
    main()
