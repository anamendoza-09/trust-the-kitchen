# trust-the-kitchen

## The Plan

The Problem. Apps like Google Maps and Beli tell you where the food is good. They don't tell you in much detail whether the kitchen is clean. New York City inspects every restaurant and publishes the results, but the records are hard to read: one row per violation, with codes like 04L and long inspector wording.

Who will use it. Anyone deciding where to eat in New York City, whether they live there or are visiting. The person outside this course who will try it is Jose Salazar, a friend who often visits New York.

What they type and what they see. They type a sentence such as "Sushi in the East Village, nothing with mice or roaches in the last two years." They see the filters the app read from that sentence (which they can adjust), a table and bar chart of matching restaurants with no violations of those kinds, ranked by their latest inspection score and letter grade, and a chart of the problems inspectors found most often for that cuisine and area. They can pick one restaurant to see its inspection history.

Real data. The real data is the NYC Department of Health's Restaurant Inspection Results from NYC Open Data (https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j). It has one row for each violation cited at each inspection. A Python script downloads the last three years through the dataset's API.

Tables and how they connect. The answer comes from four tables built from that download: restaurants (one row per restaurant), inspections (one row per inspection, linked to restaurants by the restaurant ID camis), violations (one row per violation, linked to inspections by inspection_id) and violation_types (one row per violation code, linked to violations by violation_code, with a plain category such as "Pests"). The main query joins all four to find restaurants in the chosen area and cuisine that had no violations in the categories the user wants to avoid.

The AI step. A model reads the user's sentence and turns it into the search filters: borough, ZIP codes for the neighborhood named, a cuisine from the dataset's list, the problem categories to avoid and how far back to look. People say "mice" or "near Union Square", while the data uses violation codes, cuisine labels and ZIP codes, so the model translates between them. The app checks every value the model returns against the database and drops anything that isn't there. A second AI call explains one restaurant's inspection history in two or three plain sentences.

## The Database

`db/build.py` builds `db/database.duckdb` from `db/data/inspections.parquet`. The database file is not in this repository; build it with `uv run python db/build.py`. To see the tables, their keys, their row counts and a row the keys refuse, open the build notebook with `uv run marimo edit db/build.py`.

```mermaid
erDiagram
    restaurants ||--o{ inspections : "is inspected in"
    inspections ||--o{ violations : "cites"
    violation_types ||--o{ violations : "classifies"

    restaurants {
        VARCHAR camis PK
        VARCHAR name
        VARCHAR boro
        VARCHAR zipcode
        VARCHAR cuisine
        DATE latest_inspection
        INTEGER latest_score
        VARCHAR latest_grade
    }
    inspections {
        INTEGER inspection_id PK
        VARCHAR camis FK
        DATE inspection_date
        VARCHAR inspection_type
        VARCHAR action
        INTEGER score
        VARCHAR grade
    }
    violations {
        INTEGER violation_id PK
        INTEGER inspection_id FK
        VARCHAR violation_code FK
        VARCHAR critical_flag
    }
    violation_types {
        VARCHAR violation_code PK
        VARCHAR violation_description
        VARCHAR category
    }
```

What one row means:

- **restaurants**: one restaurant, identified by the city's restaurant ID (`camis`).
- **inspections**: one inspection of one restaurant on one date, of one inspection type.
- **violations**: one violation an inspector cited at one inspection.
- **violation_types**: one violation code, with its official description and the plain category this project gives it.

## How to use it

1. Open this folder in a terminal.
2. `uv sync`
3. `uv run marimo run <your-notebook>.py`, with the path to your notebook in place of `<your-notebook>.py`, angle brackets included.