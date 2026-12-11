import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium", app_title="Trust the Kitchen: building the database")


@app.cell
def _():
    import duckdb
    import marimo as mo

    return duckdb, mo


@app.cell
def _(mo):
    mo.md("""
    # Building the Trust the Kitchen database

    This notebook builds `db/database.duckdb` from `db/data/inspections.parquet`
    (downloaded by `db/fetch_inspections.py` from NYC Open Data).

    - Build it from the repository root: `uv run python db/build.py`
    - See the tables, keys and row counts: `uv run marimo edit db/build.py`

    The diagram of the tables (ERD) is in `README.md`.
    """)
    return


@app.cell
def _(duckdb, mo):
    database = mo.notebook_dir() / "database.duckdb"
    source = mo.notebook_dir() / "data" / "inspections.parquet"

    def ask(sql):
        """Open the database read-only, run one query and return the result as a table."""
        with duckdb.connect(str(database), read_only=True) as _con:
            return _con.execute(sql).pl()

    return ask, database, source


@app.cell
def _(mo):
    mo.md("""
    ## The Tables

    Four tables. Every primary key (`PRIMARY KEY`) and foreign key (`REFERENCES`) is declared,
    so DuckDB refuses a row that breaks them.

    - **restaurants**: one row per restaurant, keyed by the city's restaurant ID `camis`.
    - **inspections**: one row per inspection. Each one points to a restaurant.
    - **violation_types**: one row per violation code, with a plain category such as "Pests".
    - **violations**: one row per violation cited. Each one points to an inspection and a violation type.
    """)
    return


@app.cell
def _():
    CATEGORIES = [
        "Pests",
        "Food temperature",
        "Staff hygiene",
        "Cleaning and sanitizing",
        "Food protection",
        "Facility and equipment",
        "Permits and paperwork",
        "Other",
    ]

    TABLES_SQL = f"""
        CREATE TABLE restaurants (
            camis             VARCHAR PRIMARY KEY,
            name              VARCHAR NOT NULL,
            boro              VARCHAR,
            zipcode           VARCHAR,
            cuisine           VARCHAR,
            latest_inspection DATE,
            latest_score      INTEGER CHECK (latest_score >= 0),
            latest_grade      VARCHAR CHECK (latest_grade IN ('A', 'B', 'C', 'N', 'P', 'Z'))
        );

        CREATE TABLE violation_types (
            violation_code        VARCHAR PRIMARY KEY,
            violation_description VARCHAR,
            category              VARCHAR NOT NULL CHECK (category IN {tuple(CATEGORIES)})
        );

        CREATE TABLE inspections (
            inspection_id   INTEGER PRIMARY KEY,
            camis           VARCHAR NOT NULL REFERENCES restaurants (camis),
            inspection_date DATE NOT NULL,
            inspection_type VARCHAR NOT NULL,
            action          VARCHAR,
            score           INTEGER CHECK (score >= 0),
            grade           VARCHAR CHECK (grade IN ('A', 'B', 'C', 'N', 'P', 'Z')),
            UNIQUE (camis, inspection_date, inspection_type)
        );

        CREATE TABLE violations (
            violation_id   INTEGER PRIMARY KEY,
            inspection_id  INTEGER NOT NULL REFERENCES inspections (inspection_id),
            violation_code VARCHAR NOT NULL REFERENCES violation_types (violation_code),
            critical_flag  VARCHAR CHECK (critical_flag IN ('Critical', 'Not Critical', 'Not Applicable'))
        );
    """
    return CATEGORIES, TABLES_SQL


@app.cell
def _(mo):
    mo.md("""
    ## Categories

    Each violation code gets one plain category, decided from words in its official description.
    The hand-picked overrides are checked first, then the keyword rules in order; the first match wins.
    """)
    return


@app.cell
def _():
    CATEGORY_RULES = [
        # "rats" not "rat": "rat" is inside "temperature" and "operating".
        ("Pests", ["mice", "rats", "roach", "flies", "pest", "vermin", "rodent", "insect"]),
        ("Food temperature", ["°f", "temperature", "hot ", "cold ", "thaw", "cooled", "cooling", "reheat"]),
        # "hands" and "hand wash", not "hand": "hand" is inside "handling".
        ("Staff hygiene", ["hands", "hand wash", "handwash", "bare hand", "glove", "personal cleanliness",
                           "tobacco", "eating, or drinking", "hair"]),
        ("Cleaning and sanitizing", ["sanitiz", "wiping cloth", "washed", "not kept clean", "clean"]),
        ("Food protection", ["contaminat", "adulterat", "unwholesome", "not protected", "approved source", "raw"]),
        ("Facility and equipment", ["plumbing", "floor", "wall", "ceiling", "lighting", "ventilation",
                                    "garbage", "refuse", "sewage", "toilet", "equipment", "thermometer"]),
        ("Permits and paperwork", ["permit", "certificate", "signage", " sign ", "posted", "calorie", "grade card",
                                   "document", "record", "license", "smoke-free", "compensation"]),
    ]

    # Codes the keyword rules got wrong, chosen by hand from each official description.
    # - The first build put 29 codes in "Other".
    # - Four codes landed in "Pests" because they mention pesticide or pests, but are not pests seen
    #   in the restaurant: 04E and 08C (chemicals), 08B (garbage bins), 28-06 (missing contract).
    CODE_OVERRIDES = {
        "Food protection": ["03A", "03D", "03F", "03I", "04E", "04I", "04P", "06I", "08C", "09A", "28-07"],
        "Facility and equipment": ["04O", "05B", "08B", "09D", "28-01"],
        "Permits and paperwork": ["06G", "07A", "15-01", "15-22", "16-01", "16-11", "18-13", "28-06",
                                  "19-01", "19-02", "19-04", "19-05",
                                  "20-01", "20-02", "20-03", "20-07", "20-08"],
    }

    def category_sql():
        """Write CODE_OVERRIDES, then CATEGORY_RULES, as one SQL CASE expression."""
        lines = ["CASE"]
        for category, codes in CODE_OVERRIDES.items():
            quoted = []
            for code in codes:
                quoted.append(f"'{code}'")
            lines.append(f"  WHEN violation_code IN ({', '.join(quoted)}) THEN '{category}'")
        for category, words in CATEGORY_RULES:
            conditions = []
            for word in words:
                conditions.append(f"lower(violation_description) LIKE '%{word}%'")
            lines.append(f"  WHEN {' OR '.join(conditions)} THEN '{category}'")
        lines.append("  ELSE 'Other'")
        lines.append("END")
        return "\n".join(lines)

    return (category_sql,)


@app.cell
def _(mo):
    mo.md("""
    ## The Data

    The build cell deletes the old database, creates the four tables, then fills them from the
    downloaded file. Tables are filled in key order: restaurants and violation types first,
    then the inspections that point to them, then the violations that point to those.
    """)
    return


@app.cell
def _(TABLES_SQL, category_sql, database, duckdb, source):
    if database.exists():
        database.unlink()

    with duckdb.connect(str(database)) as _con:
        _con.execute(TABLES_SQL)

        # A temporary working copy of the download, with dates and numbers converted.
        # It is not saved in the database.
        _con.execute(f"""
            CREATE TEMP TABLE raw AS
            SELECT
                camis,
                dba,
                boro,
                zipcode,
                cuisine_description,
                CAST(inspection_date AS TIMESTAMP)::DATE AS inspection_date,
                COALESCE(inspection_type, 'Unknown') AS inspection_type,
                action,
                TRY_CAST(score AS INTEGER) AS score,
                grade,
                violation_code,
                violation_description,
                critical_flag
            FROM read_parquet('{source.as_posix()}')
            WHERE inspection_date IS NOT NULL
              AND CAST(inspection_date AS TIMESTAMP) > TIMESTAMP '1901-01-01'
        """)

        # One row per inspection (restaurant + date + type), numbered 1, 2, 3, ...
        _con.execute("""
            CREATE TEMP TABLE inspection_rows AS
            SELECT
                DENSE_RANK() OVER (ORDER BY camis, inspection_date, inspection_type) AS inspection_id,
                camis,
                inspection_date,
                inspection_type,
                action,
                score,
                grade
            FROM (
                SELECT
                    camis,
                    inspection_date,
                    inspection_type,
                    MAX(action) AS action,
                    MAX(score) AS score,
                    MAX(grade) AS grade
                FROM raw
                GROUP BY camis, inspection_date, inspection_type
            )
        """)

        _con.execute("""
            INSERT INTO restaurants
            SELECT
                r.camis,
                r.name,
                r.boro,
                r.zipcode,
                r.cuisine,
                s.latest_inspection,
                s.latest_score,
                s.latest_grade
            FROM (
                SELECT
                    camis,
                    arg_max(dba, inspection_date) AS name,
                    arg_max(boro, inspection_date) AS boro,
                    arg_max(zipcode, inspection_date) AS zipcode,
                    arg_max(cuisine_description, inspection_date) AS cuisine
                FROM raw
                GROUP BY camis
            ) AS r
                        LEFT JOIN (
                -- Each restaurant's latest scored inspection. The date, score and grade all come
                -- from that one inspection, so a score is never shown next to an older grade.
                SELECT
                    camis,
                    inspection_date AS latest_inspection,
                    score AS latest_score,
                    grade AS latest_grade
                FROM (
                    SELECT
                        camis,
                        inspection_date,
                        score,
                        grade,
                        ROW_NUMBER() OVER (
                            PARTITION BY camis
                            ORDER BY inspection_date DESC, inspection_id DESC
                        ) AS newest_first
                    FROM inspection_rows
                    WHERE score IS NOT NULL
                )
                WHERE newest_first = 1
            ) AS s ON s.camis = r.camis
        """)
        _con.execute(f"""
            INSERT INTO violation_types
            SELECT
                violation_code,
                violation_description,
                {category_sql()} AS category
            FROM (
                SELECT violation_code, mode(violation_description) AS violation_description
                FROM raw
                WHERE violation_code IS NOT NULL
                GROUP BY violation_code
            )
        """)

        _con.execute("INSERT INTO inspections SELECT * FROM inspection_rows")

        _con.execute("""
            INSERT INTO violations
            SELECT
                ROW_NUMBER() OVER (ORDER BY i.inspection_id, r.violation_code) AS violation_id,
                i.inspection_id,
                r.violation_code,
                r.critical_flag
            FROM raw AS r
            JOIN inspection_rows AS i
              ON i.camis = r.camis
             AND i.inspection_date = r.inspection_date
             AND i.inspection_type = r.inspection_type
            WHERE r.violation_code IS NOT NULL
        """)

        # Row counts before and after the join that builds the violations table.
        raw_rows = _con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
        rows_with_code = _con.execute("SELECT COUNT(*) FROM raw WHERE violation_code IS NOT NULL").fetchone()[0]
        violation_rows = _con.execute("SELECT COUNT(*) FROM violations").fetchone()[0]

    print(f"raw rows loaded:           {raw_rows:>9,}")
    print(f"raw rows with a violation: {rows_with_code:>9,}  (before the join)")
    print(f"violations table rows:     {violation_rows:>9,}  (after the join; should match)")
    print(f"Built {database}")
    built = True
    return (built,)


@app.cell
def _(mo):
    mo.md("""
    ## The Keys

    Every key DuckDB holds for these tables, read back from the finished database.
    """)
    return


@app.cell
def _(ask, built):
    keys = None
    if built:
        keys = ask("""
            SELECT table_name, constraint_type, constraint_column_names AS columns, constraint_text AS rule
            FROM duckdb_constraints()
            WHERE constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY', 'UNIQUE')
            ORDER BY table_name, constraint_type DESC
        """)
    keys
    return


@app.cell
def _(mo):
    mo.md("""
    ## Row Counts
    """)
    return


@app.cell
def _(ask, built):
    row_counts = None
    if built:
        row_counts = ask("""
            SELECT 'restaurants' AS table_name, COUNT(*) AS row_count FROM restaurants
            UNION ALL SELECT 'inspections', COUNT(*) FROM inspections
            UNION ALL SELECT 'violations', COUNT(*) FROM violations
            UNION ALL SELECT 'violation_types', COUNT(*) FROM violation_types
        """)
    row_counts
    return


@app.cell
def _(mo):
    mo.md("""
    ## A Look at the Data

    Violation codes per category. Check the "Other" and "Pests" codes by hand.
    """)
    return


@app.cell
def _(ask, built):
    codes_per_category = None
    if built:
        codes_per_category = ask("""
            SELECT category, COUNT(*) AS codes
            FROM violation_types
            GROUP BY category
            ORDER BY codes DESC
        """)
    codes_per_category
    return


@app.cell
def _(ask, built):
    codes_to_check = None
    if built:
        codes_to_check = ask("""
            SELECT category, violation_code, violation_description
            FROM violation_types
            WHERE category IN ('Other', 'Pests')
            ORDER BY category, violation_code
        """)
    codes_to_check
    return


@app.cell
def _(mo):
    mo.md("""
    ## A Row It Refuses

    A violation that points to an inspection that does not exist (ID 0). The foreign key
    should make DuckDB refuse it. It is tried in a transaction that is rolled back,
    so nothing is saved either way.
    """)
    return


@app.cell
def _(built, database, duckdb):
    refused_message = None
    if built:
        with duckdb.connect(str(database)) as _con:
            _con.execute("BEGIN TRANSACTION")
            try:
                _con.execute("INSERT INTO violations VALUES (0, 0, '04L', 'Critical')")
                refused_message = "Not refused: the foreign key did not work."
            except duckdb.Error as error:
                refused_message = f"Refused: {error}"
            _con.execute("ROLLBACK")
    print(refused_message)
    refused_message
    return


if __name__ == "__main__":
    app.run()