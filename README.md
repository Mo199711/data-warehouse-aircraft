# Entrepôt de données et datamart d'un programme de vols (Aircraft)

![tests](https://github.com/Mo199711/data-warehouse-aircraft/actions/workflows/tests.yml/badge.svg)

Un consortium de compagnies aériennes veut suivre ses références de vols : quel avion, quelle compagnie, entre quels aéroports, quel jour et à quelle heure. Ce projet construit l'entrepôt relationnel, le charge à partir de fichiers CSV de qualité inégale, expose un datamart en étoile sous forme de vues SQL, puis l'exploite : indicateurs, contrôle de cohérence des horaires et modèle de durée de vol.

> Projet réalisé en équipe dans le cadre du Master Ingénierie et Science des Données (ISM-AG), Université Toulouse Jean-Jaurès, module *Démarche Business Intelligence avancée*. La version d'origine reposait sur MariaDB, des triggers SQL, un notebook pandas et Power BI. Elle est ici entièrement réécrite en Python et SQL standard, corrigée et complétée.

## Les données

| Fichier | Contenu | Lignes |
|---|---|---:|
| [`data/raw/vols_w19.csv`](data/raw/vols_w19.csv) | programme hebdomadaire de la saison IATA d'hiver 2019 (W19) | 16 517 |
| [`data/raw/aeroports.csv`](data/raw/aeroports.csv) | code IATA, nom, pays et ville des aéroports | 8 656 |
| [`data/raw/villes.csv`](data/raw/villes.csv) | villes et code pays | 8 042 |
| [`data/raw/pays.csv`](data/raw/pays.csv) | pays (codes ISO à 2 et 3 lettres) | 241 |
| [`data/airports_geo.csv`](data/airports_geo.csv) | coordonnées et fuseau horaire (enrichissement) | 8 602 |

Le programme de vols vient de l'extrait fourni pour le cours, tiré du jeu public *Programme simplifié par saison IATA* d'Air France KLM (transport.data.gouv.fr). Dans cet extrait, les noms de compagnies ne correspondent pas aux vraies compagnies (on y lit par exemple « Sky Bahamas » sur un Mexico Paris) : les analyses ne portent donc pas sur l'identité des compagnies. Les coordonnées viennent d'[OurAirports](https://ourairports.com/data/) (domaine public) et le fuseau horaire en est déduit ; `scripts/fetch_airports_geo.py` régénère ce fichier.

## Modèle de données

Schéma relationnel demandé ([`sql/schema.sql`](sql/schema.sql)), avec les contraintes du dictionnaire de données traduites en `PRIMARY KEY`, `FOREIGN KEY` et `CHECK` :

```
Countries (CodeCo, NameCo)
Cities (CodeCi, NameCi, CodeCo#)
Airports (CodeAP, NameAP, CodeCi#)
Aircraft_Models (CodeAM, NameAM)
Companies (CodeC, NameC)
Roles (CodeR, NameR)                      Operating, Marketing, Owner
Flight_References (CodeFR, NumVol, TakeOffDayOfWeek, LandingDayOfWeek, TakeOffTime,
                   LandingTime, CodeAP_Dep#, CodeAP_Arr#, CodeAM#)
Companies_FR_Roles (CodeFR#, CodeR#, CodeC#)
Airport_Geo (CodeAP#, Latitude, Longitude, TimeZone)                 enrichissement
Flight_Metrics (CodeFR#, DistanceKm, Eastbound, TimeReference,
                ScheduledMinutes, ScheduleAnomaly)                    mesures calculées
```

Les vues ([`sql/views.sql`](sql/views.sql)) forment le datamart : `V_Operated_Flight_References` (la vue demandée, un vol et sa compagnie opérante), une table de faits `F_Flights` (un vol programmé par ligne, avec ses trois compagnies, sa distance et sa durée) et les dimensions `D_Airports`, `D_Aircraft_Models`, `D_Companies`, `D_Days`. Le SQL est écrit pour MariaDB 10.2 et plus ; dans ce dépôt il est exécuté par SQLite (inclus dans Python), ce qui permet de tout reconstruire sans serveur.

## Méthode

1. **Extraction et contrôle qualité** ([`src/etl.py`](src/etl.py)). Chaque anomalie détectée est comptée et consignée dans [`results/qualite_donnees.csv`](results/qualite_donnees.csv).
2. **Rattachement des aéroports.** Le fichier des vols ne donne que des noms d'aéroports. Les noms abîmés par l'encodage (`?stanbul Airport`) sont retrouvés par motif ; les noms portés par plusieurs aéroports sont arbitrés par le statut OurAirports (vols réguliers, grand aéroport), puis par la proximité des destinations associées.
3. **Mesures** ([`src/schedule.py`](src/schedule.py)). Distance orthodromique (formule de haversine) et durée programmée : les heures sont locales, chaque heure est donc convertie en UTC avec le fuseau de son aéroport avant la soustraction.
4. **Contrôle des horaires.** Une régression robuste de Huber relie la durée à la distance et au sens du vol (est ou ouest). Pour chaque liaison, on compare la lecture des horaires en heure locale et leur lecture dans un fuseau commun aux deux extrémités. La seconde n'est retenue que si elle colle au modèle (écart médian d'au plus 60 min) et divise au moins par deux l'écart de la première. Les vols qui restent à plus de 60 min du modèle sont signalés, pas corrigés.
5. **Modèle de durée** ([`src/analysis.py`](src/analysis.py)). Validation croisée en 5 plis **groupée par liaison**, pour qu'un même trajet programmé plusieurs fois par semaine ne serve pas à la fois à l'apprentissage et au test.

## Résultats

![Tableau de bord](results/tableau_de_bord.png)

**Volumétrie.** Après nettoyage, l'entrepôt contient **16 497 vols programmés par semaine** sur **1 248 liaisons**, 312 aéroports desservis, 41 modèles d'avion et 41 compagnies opérantes ; 49,8 % des vols sont vendus en partage de code (rôle Marketing renseigné).

**Activité.** Amsterdam (3 006 départs par semaine) et Paris Charles de Gaulle (2 980) dominent, devant Orly (1 262). Le samedi est le jour le plus creux sur les trois hubs, mais à des degrés très différents par rapport à la moyenne du lundi au vendredi : **28 % de départs en moins à Orly**, 13 % à Amsterdam et 5 % seulement à Charles de Gaulle. Hors France et Pays-Bas, les premiers pays d'arrivée sont le Royaume-Uni (656 vols), l'Allemagne (582) et l'Espagne (545).

**Horaires.** 1 682 vols (130 liaisons) n'ont une durée cohérente que si leurs heures de départ et d'arrivée sont lues dans un même fuseau : la colonne « heure locale » de la source ne l'est pas pour eux. 1 566 de ces vols relèvent d'un seul opérateur, principalement sur ses long-courriers (numéros 500 à 999 : 671 vols sur 1 005). Après cette relecture, **552 vols (3,3 %) sur 97 liaisons** restent incohérents (durée nulle ou négative, ou écart de plus d'une heure) et sont listés dans [`results/anomalies_horaires.csv`](results/anomalies_horaires.csv) pour correction à la source.

**Durée de vol** (validation croisée groupée, vols cohérents) :

| Modèle | Erreur absolue moyenne | R² |
|---|---:|---:|
| Moyenne (référence) | 125,0 min | 0,00 |
| Linéaire : distance | 11,0 min | 0,991 |
| **Linéaire : distance et sens est/ouest** | **8,6 min** | **0,996** |
| Gradient boosting : distance, sens, modèle d'avion | 8,3 min | 0,995 |

Le modèle linéaire suffit : une durée fixe de **44 min** (roulage, montée, approche) plus **75,8 min par 1 000 km**, et un vol vers l'est gagne **8 min par 1 000 km**, soit environ 48 min sur un transatlantique de 6 000 km. C'est l'effet des vents d'ouest dominants (courant-jet). Le modèle d'avion n'apporte presque rien une fois la distance connue.

Tous les tableaux sont dans [`results/`](results/).

## Améliorations par rapport à la version du cours

* **Identifiants de vol décalés** : le notebook numérotait les vols à partir de 1 dans `Flight_References` et à partir de 0 dans `Companies_FR_Roles` ; chaque vol recevait donc les compagnies du vol précédent. Un seul identifiant (8 chiffres, comme le prévoit le dictionnaire) est désormais partagé par les deux tables, et un test le vérifie sur le premier vol.
* **290 vols sans aéroport** : six noms d'aéroport abîmés par l'encodage (Istanbul, Gdańsk, Wrocław, Bucarest, Ljubljana, Bari) n'étaient pas trouvés, et l'échec d'un seul côté effaçait aussi l'autre extrémité. Les six noms sont maintenant retrouvés, aucun vol n'est perdu.
* **Aéroports homonymes** : le premier aéroport portant le nom était retenu, si bien que les 96 vols pour Newcastle pointaient vers l'Australie (NTL) et les 84 vols pour Faro vers le Canada (ZFA). Ils pointent désormais vers NCL et FAO.
* **Trigger de rattachement des villes** : la coupe du nom (`Buenos Aires (EZE)`) laissait un espace final, ce qui faisait échouer la recherche de 120 aéroports ; l'aéroport était alors ignoré sans message. Le nom est maintenant nettoyé (`TRIM`) et les 16 aéroports restants sans ville créent leur ville au lieu de disparaître.
* **Pays manquants** : 11 codes ISO utilisés (Serbie, Monténégro, Soudan du Sud, Curaçao, Kosovo…) étaient remplacés par un pays fictif `XX` et le pays réel était collé au nom de la ville. Ils sont ajoutés avec leur vrai nom. La Namibie (`NA`) est protégée contre sa lecture comme valeur manquante.
* **Clés primaires respectées** : 27 codes IATA en double dans le fichier des aéroports, et 20 lignes de vols strictement identiques, sont dédoublonnés.
* **Contrainte erronée du dictionnaire** : `LandingTime > TakeOffTime` est fausse pour les vols de nuit (1 542 vols arrivent un autre jour) ; elle n'est pas posée.
* **Distances** : le rapport d'origine notait que la formule de distance de Power BI donnait des valeurs fausses, corrigées à la main dans Excel. La distance est ici calculée par haversine dans le code et testée.
* **Durées en UTC** et **détection des horaires incohérents**, absentes de la version d'origine ; la partie apprentissage automatique, non réalisée à l'origine, est traitée avec scikit-learn.
* L'estimation de CO₂ proportionnelle à la distance de la version d'origine n'est pas reprise faute de données de consommation fiables par modèle d'avion.
* Power BI est remplacé par des vues SQL et un tableau de bord matplotlib reproductible ; code modulaire, tests automatisés et intégration continue.

## Lancer le projet

```bash
pip install -r requirements.txt
python main.py      # construit entrepot_aircraft.sqlite et écrit results/
pytest -q           # fonctions de base, intégrité référentielle, corrections
```

La base `entrepot_aircraft.sqlite` produite peut s'ouvrir avec n'importe quel client SQLite (ou être branchée à un outil de BI) pour interroger les vues du datamart.

## Structure

```
data/raw/                     fichiers sources (vols, aéroports, villes, pays)
data/airports_geo.csv         coordonnées et fuseaux horaires (OurAirports)
scripts/fetch_airports_geo.py régénère data/airports_geo.csv
sql/schema.sql                schéma relationnel et contraintes
sql/views.sql                 vue demandée et datamart en étoile
src/etl.py                    extraction, nettoyage, rattachement des aéroports
src/geo.py                    distance haversine, conversion des heures locales en UTC
src/schedule.py               mesures de vol et contrôle des horaires
src/warehouse.py              création et chargement de la base
src/analysis.py               indicateurs et modèles de durée
main.py                       exécution complète, tableaux et figure
tests/test_warehouse.py       tests
results/                      tableaux CSV et tableau de bord
```

## Outils

Python, SQL (MariaDB, SQLite), pandas, scikit-learn, matplotlib, pytest, GitHub Actions.

## Auteur

Mondir Ibrahimi, Data Scientist. [GitHub](https://github.com/Mo199711)
