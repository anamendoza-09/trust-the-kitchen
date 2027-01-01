
# trust-the-kitchen

## The Plan

The Problem. Apps like Google Maps and Beli tell you where the food is good. They don't tell you in much detail whether the kitchen is clean. New York City inspects every restaurant and publishes the results, but the records are hard to read: one row per violation, with codes and long inspector wording.

Who will use it. Anyone deciding where to eat in New York City, whether they live there or are visiting. The person outside this course who will try it is Jose Salazar, a often New York visitor.

What they type and what they see. They type a sentence such as "Sushi in the East Village, nothing with mice or roaches in the last two years." They see the filters the app read from that sentence (which they can adjust), a table and bar chart of matching restaurants with no violations of those kinds, ranked by their latest inspection score and letter grade, and a chart of the problems inspectors found most often for that cuisine and area. They can pick one restaurant to see its inspection history.

Real data. The real data is the NYC Department of Health's Restaurant Inspection Results from NYC Open Data (https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j). It has one row for each violation cited at each inspection. A Python script downloads the last three years through the dataset's API.

Tables and how they connect. The answer comes from four tables built from that download: restaurants (one row per restaurant), inspections (one row per inspection, linked to restaurants by the restaurant ID camis), violations (one row per violation, linked to inspections by inspection_id) and violation_types (one row per violation code, linked to violations by violation_code, with a plain category such as "Pests"). The main query joins all four to find restaurants in the chosen area and cuisine that had no violations in the categories the user wants to avoid.

The AI step. A model reads the user's sentence and turns it into the search filters: borough, ZIP codes for the neighborhood named, a cuisine from the dataset's list, the problem categories to avoid and how far back to look. People say "mice" or "near Union Square", while the data uses violation codes, cuisine labels and ZIP codes, so the model translates between them. The app checks every value the model returns against the database and drops anything that isn't there. A second AI call explains one restaurant's inspection history in two or three plain sentences.

## How to use it

**Open the app:** (https://trust-the-kitchen.onrender.com)

Trust the Kitchen tells you whether a New York City restaurant's kitchen is clean before you go. Type what you're craving and what you want to avoid, for example "Sushi in the East Village, nothing with mice or roaches in the last two years", and press **Find restaurants**. You'll see the cleanest matching restaurants ranked by their latest health inspection score (lower is cleaner); click any dot to see that restaurant's full inspection history and a plain-English summary.

To run it on your own computer instead: `uv sync`, then `uv run python db/build.py`, then `uv run marimo run trust_the_kitchen.py`.

**Walkthrough video:** TODO-VIDEO-LINK

## The person who tried it

TODO (in your own words): who Jose Salazar is, what he typed and clicked, what he asked or got stuck on, and what you changed afterward. Jose Salazar, an often visitor of New York typed "Carribean food in Manhattan with no mice", and got an error message, no options showed uo for him until he edited the dropdowns manually. After his feedback, I went and edited the AI portion to make sure it was reading all possisble requests that it could receive, and after that fix, he was able to type it again and received food options. He then later tried  "Mexican food in Manhattan with no roaches pls" he received various option (top 25) and clicked on the dot he was interested in learning more about, and got to read the restaurant's insepction history.

## How I know these numbers are right

The bar chart "What inspectors found most often here" counts violations per category with a SQL join across all four tables. The [check cell](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L520-L570) recounts the same numbers a second way: it reads the downloaded file `db/data/inspections.parquet` row by row in a plain Python `for` loop, keeps the rows that match the same filters (borough, cuisine, ZIP codes and date), looks up each violation code's category and adds one to that category's count. It then puts the Python count and the SQL count side by side for every category, with a `match` column, and shows **All counts agree** only if every category matches. Because the Python count starts from the rows of the raw download, not from the database's `inspections` and `violations` tables, it would catch a join in the query or in `db/build.py` that lost or doubled rows. The check reruns every time the filters change.

## Your SQL join and your AI step

**The join:** [the search query](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L251-L305). My search query finds the restaurants in the area and cuisine the person chose that have not had the problems they want to avoid. It works in two steps. First, an inner query joins inspections to violations on inspection_id, and violations to violation_types on violation_code, to list every restaurant that was cited for an avoided category, such as "Pests", since the chosen date. Then the outer query takes the restaurants table, keeps the ones in the chosen borough, cuisine and ZIP codes, and removes every restaurant on that list with NOT IN. What's left is ranked by the latest inspection score, lowest first, with the most recent inspection first when scores tie, and the top 25 are shown. I need the join because the information lives in different tables: the problem categories are in violation_types, the dates are in inspections, the restaurant details are in restaurants, and violations connects them. Without it, I could only show restaurants with a good score, not ones with "no mice in the last two years." Every value the person chooses goes into the query as a ? parameter, so nothing they type can change the SQL itself.

**The AI step:** [reading the request](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L88-L150), [sending it to the model](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L52-L85) and [using the answer](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L182-L206)
The AI turns the sentence the person types into the search filters. People write things like "sushi in the East Village, nothing with mice," but my data uses ZIP codes, cuisine labels such as "Japanese" and categories such as "Pests," so without this step they would need to know how the data is written. The app sends the sentence to a model through OpenRouter, along with the exact lists of boroughs, cuisines and categories in my database, and asks for one JSON answer with the borough, cuisine, ZIP codes, problems to avoid and months to look back. I don't use the answer blindly: the app checks every value against the database, drops anything that isn't there and tells the person which values it ignored. It then fills in the filters and says "Here's how I read your request," so the person can see what the model understood and change it before searching. If the model fails, the app says so and the person can set the filters by hand. A second AI step, Explain its record, takes one restaurant's inspection history and summarizes it in two or three plain sentences, using only the facts in the records.

## The verification question

The first version of db/build.py, written with my coding agent, built each restaurant's latest score and latest grade separately: it took the score from the newest inspection that had a score, and the grade from the newest inspection that had a grade. When I opened the database to look at the restaurants table, I saw Sushi You Garden with a latest score of 54 and a grade of A. That can't be right, because in New York City an A means 0 to 13 points, so the score and the grade were coming from two different inspections. I counted how many restaurants had the same problem: 2,167 showed an A next to a score above 13. I changed build.py so the date, score and grade all come from the same inspection, the restaurant's latest scored one (commit 00a5828). After the fix, 0 restaurants show an A with a score above 13, and 3,577 restaurants now show no grade, because their latest inspection was scored but not graded yet. Before, they had been showing an older grade. In the app those now say "No grade at this inspection" instead of a letter that didn't match the score. [take latest score and grade from the same inspection](https://github.com/anamendoza-09/trust-the-kitchen/commit/00a5828).

## Going further

I made the results chart clickable. The chart shows the best-scoring restaurants as dots on a score scale shaded by grade zone (A, B, C). Clicking a dot selects that restaurant, the other dots turn grey, and its full inspection history appears right below the chart: every inspection, its score and grade, and each violation cited. The **Explain its record** button then sends that history to the model for a two- or three-sentence summary. This replaced a dropdown menu, so the person goes straight from "this one looks good" to "show me why."

How it works: in the [chart cell](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L308-L394) the dots get a click selection (`alt.selection_point`) that records the clicked restaurant's ID (`camis`), and the chart is wrapped in `mo.ui.altair_chart` so marimo passes the click to Python. The [next cell](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L396-L419) reads the clicked ID, and the [history cell](https://github.com/anamendoza-09/trust-the-kitchen/blob/abfc60e/trust_the_kitchen.py#L421-L443) runs a query for that one restaurant, with the ID passed as a `?` parameter.

## The Database

`db/build.py` builds `db/database.duckdb` from `db/data/inspections.parquet`, which `db/fetch_inspections.py` downloads from [NYC Open Data](https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j). Downloaded on TODO-DOWNLOAD-DATE. The database file is not in this repository; build it with `uv run python db/build.py`. To see the tables, their keys, their row counts and a row the keys refuse, open the build notebook with `uv run marimo edit db/build.py`. Downloaded 12-11-2026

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