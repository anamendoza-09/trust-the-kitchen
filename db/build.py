"""Build db/database.duckdb from db/data/inspections.parquet.

Run from the repository root, after db/fetch_inspections.py:
    uv run python db/build.py
"""

from pathlib import Path

import duckdb

DB_FOLDER = Path(__file__).parent
SOURCE = DB_FOLDER / "data" / "inspections.parquet"
DATABASE = DB_FOLDER / "database.duckdb"

# Each violation code gets one plain category, decided from words in its official description.
# The rules are checked in this order, and the first one that matches wins.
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


# Codes the keyword rules got wrong, chosen by hand from each official description. Checked first.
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


def create_raw(con):
    """Load the downloaded file and convert text columns to dates and numbers."""
    con.execute(f"""
        CREATE TABLE raw AS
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
        FROM read_parquet('{SOURCE.as_posix()}')
        WHERE inspection_date IS NOT NULL
          AND CAST(inspection_date AS TIMESTAMP) > TIMESTAMP '1901-01-01'
    """)


def create_inspections(con):
    """One row per inspection: a restaurant, a date and an inspection type."""
    con.execute("""
        CREATE TABLE inspections AS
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
    con.execute("ALTER TABLE inspections ADD PRIMARY KEY (inspection_id)")


def create_restaurants(con):
    """One row per restaurant, with its latest name, cuisine and latest scored inspection."""
    con.execute("""
        CREATE TABLE restaurants AS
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
            SELECT
                camis,
                MAX(inspection_date) AS latest_inspection,
                arg_max(score, inspection_date) AS latest_score,
                arg_max(grade, inspection_date) FILTER (WHERE grade IS NOT NULL) AS latest_grade
            FROM inspections
            WHERE score IS NOT NULL
            GROUP BY camis
        ) AS s ON s.camis = r.camis
    """)
    con.execute("ALTER TABLE restaurants ADD PRIMARY KEY (camis)")


def create_violation_types(con):
    """One row per violation code, with its description and plain category."""
    con.execute(f"""
        CREATE TABLE violation_types AS
        SELECT
            violation_code,
            violation_description,
            {category_sql()} AS category
        FROM (
            SELECT
                violation_code,
                mode(violation_description) AS violation_description
            FROM raw
            WHERE violation_code IS NOT NULL
            GROUP BY violation_code
        )
    """)
    con.execute("ALTER TABLE violation_types ADD PRIMARY KEY (violation_code)")


def create_violations(con):
    """One row per violation cited, linked to its inspection."""
    con.execute("""
        CREATE TABLE violations AS
        SELECT
            i.inspection_id,
            r.violation_code,
            r.critical_flag
        FROM raw AS r
        JOIN inspections AS i
          ON i.camis = r.camis
         AND i.inspection_date = r.inspection_date
         AND i.inspection_type = r.inspection_type
        WHERE r.violation_code IS NOT NULL
    """)


def count(con, sql):
    return con.execute(sql).fetchone()[0]


def main():
    if DATABASE.exists():
        DATABASE.unlink()
    con = duckdb.connect(str(DATABASE))

    create_raw(con)
    print(f"raw rows loaded:            {count(con, 'SELECT COUNT(*) FROM raw'):>9,}")

    create_inspections(con)
    create_restaurants(con)
    create_violation_types(con)

    rows_with_code = count(con, "SELECT COUNT(*) FROM raw WHERE violation_code IS NOT NULL")
    create_violations(con)
    print(f"raw rows with a violation:  {rows_with_code:>9,}  (before the join)")
    print(f"violations table rows:      {count(con, 'SELECT COUNT(*) FROM violations'):>9,}  (after the join; should match)")

    print(f"restaurants:                {count(con, 'SELECT COUNT(*) FROM restaurants'):>9,}")
    print(f"inspections:                {count(con, 'SELECT COUNT(*) FROM inspections'):>9,}")
    print(f"violation types:            {count(con, 'SELECT COUNT(*) FROM violation_types'):>9,}")

    print("\nViolation codes per category (check the 'Other' ones by hand):")
    for category, n in con.execute(
        "SELECT category, COUNT(*) FROM violation_types GROUP BY category ORDER BY 2 DESC"
    ).fetchall():
        print(f"  {category:<25} {n}")
    for code, description in con.execute(
        "SELECT violation_code, violation_description FROM violation_types WHERE category = 'Other' ORDER BY 1"
    ).fetchall():
        print(f"  Other: {code}  {str(description)[:90]}")

    print("\nCodes in Pests (check that each one really is about pests):")
    for code, description in con.execute(
        "SELECT violation_code, violation_description FROM violation_types WHERE category = 'Pests' ORDER BY 1"
    ).fetchall():
        print(f"  Pests: {code}  {str(description)[:90]}")

    con.execute("DROP TABLE raw")
    con.close()
    print(f"\nBuilt {DATABASE}")


if __name__ == "__main__":
    main()