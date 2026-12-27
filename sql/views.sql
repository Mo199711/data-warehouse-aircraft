-- Vue demandée par l'énoncé : une référence de vol avec sa seule compagnie opérante.
CREATE VIEW V_Operated_Flight_References AS
SELECT fr.CodeFR, fr.NumVol, fr.TakeOffDayOfWeek, fr.LandingDayOfWeek,
       fr.TakeOffTime, fr.LandingTime, fr.CodeAP_Dep, fr.CodeAP_Arr, fr.CodeAM, cfr.CodeC
FROM Flight_References fr
JOIN Companies_FR_Roles cfr ON cfr.CodeFR = fr.CodeFR
JOIN Roles r ON r.CodeR = cfr.CodeR AND r.NameR = 'Operating';

-- ------------------------------------------------------------------
-- Datamart en étoile : une table de faits (un vol programmé par ligne)
-- et ses dimensions, exposées sous forme de vues.
-- ------------------------------------------------------------------
CREATE VIEW D_Airports AS
SELECT a.CodeAP, a.NameAP, ci.NameCi, co.CodeCo, co.NameCo, g.Latitude, g.Longitude, g.TimeZone
FROM Airports a
JOIN Cities ci ON ci.CodeCi = a.CodeCi
JOIN Countries co ON co.CodeCo = ci.CodeCo
LEFT JOIN Airport_Geo g ON g.CodeAP = a.CodeAP;

CREATE VIEW D_Aircraft_Models AS SELECT CodeAM, NameAM FROM Aircraft_Models;

CREATE VIEW D_Companies AS SELECT CodeC, NameC FROM Companies;

CREATE VIEW D_Days AS
          SELECT 1 AS DayOfWeek, 'lundi' AS NameDay
UNION ALL SELECT 2, 'mardi'
UNION ALL SELECT 3, 'mercredi'
UNION ALL SELECT 4, 'jeudi'
UNION ALL SELECT 5, 'vendredi'
UNION ALL SELECT 6, 'samedi'
UNION ALL SELECT 7, 'dimanche';

CREATE VIEW F_Flights AS
SELECT fr.CodeFR, fr.NumVol, fr.TakeOffDayOfWeek, fr.LandingDayOfWeek,
       fr.CodeAP_Dep, fr.CodeAP_Arr, fr.CodeAM,
       op.CodeC AS CodeC_Operating, mk.CodeC AS CodeC_Marketing, ow.CodeC AS CodeC_Owner,
       CASE WHEN mk.CodeC IS NULL THEN 0 ELSE 1 END AS IsCodeshare,
       m.DistanceKm, m.Eastbound, m.TimeReference, m.ScheduledMinutes, m.ScheduleAnomaly
FROM Flight_References fr
JOIN Companies_FR_Roles op ON op.CodeFR = fr.CodeFR AND op.CodeR = 1
LEFT JOIN Companies_FR_Roles mk ON mk.CodeFR = fr.CodeFR AND mk.CodeR = 2
LEFT JOIN Companies_FR_Roles ow ON ow.CodeFR = fr.CodeFR AND ow.CodeR = 3
LEFT JOIN Flight_Metrics m ON m.CodeFR = fr.CodeFR;
