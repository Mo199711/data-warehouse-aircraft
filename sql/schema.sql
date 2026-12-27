-- Schéma relationnel de l'entrepôt, en SQL standard : écrit pour MariaDB 10.2+
-- (InnoDB) et exécuté tel quel par SQLite dans ce dépôt.
-- Les clés étrangères sont déclarées au niveau de la table : MariaDB ignore
-- une clause REFERENCES placée sur la colonne.
-- Le dictionnaire de données impose LandingTime > TakeOffTime, ce qui est faux
-- pour les vols de nuit (arrivée le lendemain) : cette contrainte n'est pas posée.

CREATE TABLE Countries (
    CodeCo  CHAR(2)      NOT NULL,
    NameCo  VARCHAR(50)  NOT NULL,
    PRIMARY KEY (CodeCo),
    CHECK (LENGTH(CodeCo) = 2 AND CodeCo = UPPER(CodeCo))
);

CREATE TABLE Cities (
    CodeCi  INTEGER      NOT NULL,
    NameCi  VARCHAR(70)  NOT NULL,
    CodeCo  CHAR(2)      NOT NULL,
    PRIMARY KEY (CodeCi),
    UNIQUE (NameCi, CodeCo),
    FOREIGN KEY (CodeCo) REFERENCES Countries (CodeCo)
);

CREATE TABLE Airports (
    CodeAP  CHAR(3)      NOT NULL,
    NameAP  VARCHAR(100) NOT NULL,
    CodeCi  INTEGER      NOT NULL,
    PRIMARY KEY (CodeAP),
    CHECK (LENGTH(CodeAP) = 3),
    FOREIGN KEY (CodeCi) REFERENCES Cities (CodeCi)
);

CREATE TABLE Aircraft_Models (
    CodeAM  VARCHAR(10)  NOT NULL,
    NameAM  VARCHAR(255) NOT NULL,
    PRIMARY KEY (CodeAM),
    UNIQUE (NameAM)
);

CREATE TABLE Companies (
    CodeC   VARCHAR(6)   NOT NULL,
    NameC   VARCHAR(255) NOT NULL,
    PRIMARY KEY (CodeC),
    UNIQUE (NameC)
);

CREATE TABLE Roles (
    CodeR   INTEGER      NOT NULL,
    NameR   VARCHAR(255) NOT NULL,
    PRIMARY KEY (CodeR),
    UNIQUE (NameR)
);

CREATE TABLE Flight_References (
    CodeFR            INTEGER     NOT NULL,
    NumVol            INTEGER     NOT NULL,
    TakeOffDayOfWeek  INTEGER     NOT NULL,
    LandingDayOfWeek  INTEGER     NOT NULL,
    TakeOffTime       TIME        NOT NULL,
    LandingTime       TIME        NOT NULL,
    CodeAP_Dep        CHAR(3)     NOT NULL,
    CodeAP_Arr        CHAR(3)     NOT NULL,
    CodeAM            VARCHAR(10) NOT NULL,
    PRIMARY KEY (CodeFR),
    CHECK (CodeFR BETWEEN 10000000 AND 99999999),
    CHECK (TakeOffDayOfWeek BETWEEN 1 AND 7),
    CHECK (LandingDayOfWeek BETWEEN 1 AND 7),
    CHECK (CodeAP_Dep <> CodeAP_Arr),
    FOREIGN KEY (CodeAP_Dep) REFERENCES Airports (CodeAP),
    FOREIGN KEY (CodeAP_Arr) REFERENCES Airports (CodeAP),
    FOREIGN KEY (CodeAM) REFERENCES Aircraft_Models (CodeAM)
);

-- Une compagnie par rôle et par vol : la clé est (CodeFR, CodeR).
CREATE TABLE Companies_FR_Roles (
    CodeFR  INTEGER     NOT NULL,
    CodeC   VARCHAR(6)  NOT NULL,
    CodeR   INTEGER     NOT NULL,
    PRIMARY KEY (CodeFR, CodeR),
    FOREIGN KEY (CodeFR) REFERENCES Flight_References (CodeFR),
    FOREIGN KEY (CodeC) REFERENCES Companies (CodeC),
    FOREIGN KEY (CodeR) REFERENCES Roles (CodeR)
);

-- Enrichissement (partie 4) : coordonnées et fuseau horaire des aéroports desservis.
CREATE TABLE Airport_Geo (
    CodeAP     CHAR(3)          NOT NULL,
    Latitude   DOUBLE PRECISION NOT NULL,
    Longitude  DOUBLE PRECISION NOT NULL,
    TimeZone   VARCHAR(64)      NOT NULL,
    PRIMARY KEY (CodeAP),
    CHECK (Latitude BETWEEN -90 AND 90),
    CHECK (Longitude BETWEEN -180 AND 180),
    FOREIGN KEY (CodeAP) REFERENCES Airports (CodeAP)
);

-- Mesures calculées pour chaque vol : distance orthodromique, sens est/ouest et
-- durée programmée. TimeReference indique comment les horaires ont été lus :
-- 'local' (cas général) ou 'commun' (liaisons dont les horaires ne sont cohérents
-- que lus dans un même fuseau au départ et à l'arrivée, voir src/schedule.py).
CREATE TABLE Flight_Metrics (
    CodeFR            INTEGER          NOT NULL,
    DistanceKm        DOUBLE PRECISION NOT NULL,
    Eastbound         INTEGER          NOT NULL,
    TimeReference     VARCHAR(6)       NOT NULL,
    ScheduledMinutes  INTEGER,
    ScheduleAnomaly   INTEGER          NOT NULL,
    PRIMARY KEY (CodeFR),
    CHECK (Eastbound IN (0, 1)),
    CHECK (TimeReference IN ('local', 'commun')),
    CHECK (ScheduleAnomaly IN (0, 1)),
    FOREIGN KEY (CodeFR) REFERENCES Flight_References (CodeFR)
);
