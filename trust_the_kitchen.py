import marimo

__generated_with = "0.25.1"
app = marimo.App(width="medium", app_title="Trust the Kitchen NYC")


@app.cell
def _():
    import json
    import os
    import re
    from datetime import date, timedelta

    import altair as alt
    import duckdb
    import marimo as mo
    import polars as pl
    import requests

    return alt, date, duckdb, json, mo, os, pl, re, requests, timedelta


@app.cell
def _(duckdb, mo):
    DB_PATH = mo.notebook_dir() / "db" / "database.duckdb"
    con = duckdb.connect(str(DB_PATH), read_only=True)
    return (con,)


@app.cell
def _(con):
    def load_choices(con):
        """The valid boroughs, cuisines, categories and ZIP codes, read from the database."""
        boroughs = []
        for row in con.execute("SELECT DISTINCT boro FROM restaurants WHERE boro IS NOT NULL AND boro <> '0' ORDER BY 1").fetchall():
            boroughs.append(row[0])
        cuisines = []
        for row in con.execute("SELECT DISTINCT cuisine FROM restaurants WHERE cuisine IS NOT NULL ORDER BY 1").fetchall():
            cuisines.append(row[0])
        categories = []
        for row in con.execute("SELECT DISTINCT category FROM violation_types ORDER BY 1").fetchall():
            categories.append(row[0])
        zipcodes = []
        for row in con.execute("SELECT DISTINCT zipcode FROM restaurants WHERE zipcode IS NOT NULL ORDER BY 1").fetchall():
            zipcodes.append(row[0])
        return boroughs, cuisines, categories, zipcodes

    boroughs, cuisines, categories, zipcodes = load_choices(con)
    return boroughs, categories, cuisines, zipcodes


@app.cell
def _(json, os, re, requests):
    OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

    def ask_model(system_prompt, user_text):
        """Send one question to the model through OpenRouter and return its text answer."""
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set.")
        model = os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash-1017")
        response = requests.post(
            OPENROUTER_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_text},
                ],
            },
            timeout=60,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    def parse_json(text):
        """Pull the JSON object out of the model's answer, even if it wrapped it in ``` fences."""
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match is None:
            raise ValueError("The model did not return JSON.")
        return json.loads(match.group(0))

    return ask_model, parse_json


@app.cell
def _(ask_model, parse_json):
    def read_request(sentence, boroughs, cuisines, categories, zipcodes):
        """AI step 1: turn the person's sentence into search filters.

        The model may only choose from the values that exist in the database.
        Anything it returns that is not in those lists is dropped.
        """
        system_prompt = (
            "You turn a request about where to eat in New York City into search filters. "
            "Answer with one JSON object and nothing else, with these keys:\n"
            f'"borough": one of {boroughs}, or "Any".\n'
            f'"cuisine": one of {cuisines}, or "Any". Pick the closest label.\n'
            '"zipcodes": a list of 5-digit NYC ZIP codes that cover the neighborhood the person named, '
            "or [] if they named no neighborhood.\n"
            f'"avoid": a list of problem categories to exclude, chosen from {categories}. '
            'Map everyday words: mice, rats, roaches, bugs -> "Pests"; dirty -> "Cleaning and sanitizing"; '
            'food left out, not cold -> "Food temperature". Use [] if they named none.\n'
            '"months": how many months back to look, a whole number from 1 to 36. Use 24 if not said.'
        )
        answer = parse_json(ask_model(system_prompt, sentence))

        # Check every value against the database before using it.
        filters = {"borough": "Any", "cuisine": "Any", "zipcodes": [], "avoid": [], "months": 24, "dropped": []}
        if answer.get("borough") in boroughs:
            filters["borough"] = answer["borough"]
        if answer.get("cuisine") in cuisines:
            filters["cuisine"] = answer["cuisine"]
        for z in answer.get("zipcodes", []):
            if str(z) in zipcodes:
                filters["zipcodes"].append(str(z))
            else:
                filters["dropped"].append(f"ZIP {z}")
        for c in answer.get("avoid", []):
            if c in categories:
                filters["avoid"].append(c)
            else:
                filters["dropped"].append(f"category {c}")
        try:
            months = int(answer.get("months", 24))
            if 1 <= months <= 36:
                filters["months"] = months
        except (TypeError, ValueError):
            pass
        filters["raw_answer"] = answer
        return filters

    def explain_history(name, history_rows):
        """AI step 2: explain one restaurant's inspection history in plain English."""
        system_prompt = (
            "You explain New York City restaurant inspection records to a diner in 2 or 3 short sentences. "
            "In NYC a lower score is better: 0-13 is an A, 14-27 a B, 28 or more a C. "
            "Use only the facts in the records. Do not guess about anything not shown."
        )
        lines = [f"Restaurant: {name}"]
        for row in history_rows:
            lines.append(
                f"{row['inspection_date']} | score {row['score']} | grade {row['grade']} | "
                f"{row['category']}: {row['violation_description']}"
            )
        return ask_model(system_prompt, "\n".join(lines))

    return explain_history, read_request


@app.cell
def _(mo):
    mo.md("""
    # Trust the Kitchen NYC
    ### We dish the dirt, so you don't eat it.
    Google and Beli tell you if the food is good. We tell you if the kitchen is clean, using every
        NYC health inspection from the last three years.

    1. **Tell us what you are craving** in the box below, such as the food, the neighborhood, and the problems
           you want to avoid. Then press **Find restaurants**.
        2. **Compare the restaurants** on the chart. **Pick from the cleanest spots. ** Each dot is one restaurant's latest inspection score:
           Lower is cleaner, and the shading shows the grade (A, B, or C) that score earns.
        3. **Click a dot** to see that restaurant's full inspection history, then press
           **Explain its record** for a plain-English summary.
    """)
    return


@app.cell
def _(mo):
    request_box = mo.ui.text_area(
        placeholder="Sushi in the East Village, nothing with mice or roaches in the last two years.",
        full_width=True,
    )
    ask_button = mo.ui.run_button(label="Find restaurants")
    mo.vstack([request_box, ask_button])
    return ask_button, request_box


@app.cell
def _(
    ask_button,
    boroughs,
    categories,
    cuisines,
    mo,
    read_request,
    request_box,
    zipcodes,
):
    ai_filters = {"borough": "Any", "cuisine": "Any", "zipcodes": [], "avoid": ["Pests"], "months": 24, "dropped": []}
    ai_message = mo.md("Type a request and press **Find restaurants**, or set the filters by hand below.")
    if ask_button.value and request_box.value.strip():
        try:
            ai_filters = read_request(request_box.value, boroughs, cuisines, categories, zipcodes)
            note = ""
            if ai_filters["dropped"]:
                note = f" (Ignored values not in the data: {', '.join(ai_filters['dropped'])}.)"
            ai_message = mo.md(f"**Here's how I read your request.** Adjust anything below.{note}")
        except Exception as error:
            ai_message = mo.callout(mo.md(f"The AI step failed ({error}). Set the filters by hand."), kind="warn")
    ai_message
    return (ai_filters,)


@app.cell
def _(ai_filters, boroughs, categories, cuisines, mo):
    borough_choice = mo.ui.dropdown(["Any"] + boroughs, value=ai_filters["borough"], label="Borough")
    cuisine_choice = mo.ui.dropdown(["Any"] + cuisines, value=ai_filters["cuisine"], label="Cuisine")
    zip_choice = mo.ui.text(value=", ".join(ai_filters["zipcodes"]), label="ZIP codes (comma-separated, optional)")
    avoid_choice = mo.ui.multiselect(categories, value=ai_filters["avoid"], label="Avoid restaurants cited for")
    months_choice = mo.ui.slider(1, 36, value=ai_filters["months"], label="Months to look back", show_value=True)
    mo.vstack([mo.hstack([borough_choice, cuisine_choice]), zip_choice, avoid_choice, months_choice])
    return (
        avoid_choice,
        borough_choice,
        cuisine_choice,
        months_choice,
        zip_choice,
    )


@app.cell
def _(
    avoid_choice,
    borough_choice,
    cuisine_choice,
    date,
    months_choice,
    timedelta,
    zip_choice,
):
    # Turn the person's choices into plain Python values for the query parameters.
    chosen_zips = []
    for _part in zip_choice.value.split(","):
        if _part.strip():
            chosen_zips.append(_part.strip())
    since = date.today() - timedelta(days=30 * months_choice.value)
    params = {
        "borough": borough_choice.value,
        "cuisine": cuisine_choice.value,
        "zipcodes": chosen_zips,
        "avoid": list(avoid_choice.value),
        "since": since,
    }
    return (params,)


@app.cell
def _(con, params):
    # THE JOIN. restaurants -> inspections -> violations -> violation_types.
    # The subquery finds every restaurant cited for an avoided category in the window;
    # the outer query keeps the restaurants in the chosen area that are NOT in that list.
    # Ranking: lowest score first. When scores tie, the most recent inspection comes first,
    # because a clean result from last month says more than one from two years ago.
    # The grade letters N, Z and P are turned into the city's words for them.
    FIND_SQL = """
        SELECT
            ROW_NUMBER() OVER (
                                ORDER BY
                        CASE WHEN r.latest_grade IN ('A', 'B', 'C') THEN 0 ELSE 1 END,
                        r.latest_score ASC NULLS LAST,
                        r.latest_inspection DESC,
                        r.name
            ) AS rank,
            r.camis,
            r.name,
            r.zipcode,
            r.cuisine,
            r.latest_score,
            CASE COALESCE(r.latest_grade, 'none')
                WHEN 'N' THEN 'Not yet graded'
                WHEN 'Z' THEN 'Grade pending'
                WHEN 'P' THEN 'Grade pending (reopened after a closure)'
                WHEN 'none' THEN 'No grade at this inspection'
                ELSE r.latest_grade
            END AS latest_grade,
            r.latest_inspection
        FROM restaurants AS r
        WHERE (? = 'Any' OR r.boro = ?)
          AND (? = 'Any' OR r.cuisine = ?)
          AND (len(?) = 0 OR list_contains(?, r.zipcode))
          AND r.latest_inspection >= ?
          AND r.camis NOT IN (
              SELECT i.camis
              FROM inspections AS i
              JOIN violations AS v ON v.inspection_id = i.inspection_id
              JOIN violation_types AS t ON t.violation_code = v.violation_code
              WHERE i.inspection_date >= ?
                AND list_contains(?, t.category)
          )
        ORDER BY rank
        LIMIT 25
    """

    def find_restaurants(con, p):
        values = [
            p["borough"], p["borough"],
            p["cuisine"], p["cuisine"],
            p["zipcodes"], p["zipcodes"],
            p["since"],
            p["since"], p["avoid"],
        ]
        return con.execute(FIND_SQL, values).pl()

    results = find_restaurants(con, params)
    return (results,)


@app.cell
def _(alt, mo, pl, results):
    results_chart = None
    if results.height == 0:
        results_view = mo.callout(mo.md("No restaurants match. Try a wider area, another cuisine or fewer problems to avoid."), kind="info")
    else:
        # The x-axis runs from 0 to a little past the worst score shown, and at least to 40 so all three zones show.
        worst = results["latest_score"].max()
        if worst is None:
            worst = 0
        axis_end = max(40, worst + 5)

        # The city's grade zones: 0-13 is an A, 14-27 a B, 28 or more a C.
        zones = [
            {"start": 0, "end": 13.5, "label": "A  (0–13)", "middle": 6.75},
            {"start": 13.5, "end": 27.5, "label": "B  (14–27)", "middle": 20.5},
            {"start": 27.5, "end": axis_end, "label": "C  (28+)", "middle": (27.5 + axis_end) / 2},
        ]
        zone_colors = alt.Scale(domain=["A  (0–13)", "B  (14–27)", "C  (28+)"], range=["#c8e6c9", "#fff3c4", "#ffcdd2"])
        x_scale = alt.Scale(domain=[0, axis_end], nice=False)

        # Layer 1: shaded zones behind the dots.
        bands = (
            alt.Chart(alt.Data(values=zones))
            .mark_rect(opacity=0.7)
            .encode(
                x=alt.X("start:Q", scale=x_scale, title="Latest inspection score (lower = fewer problems found)"),
                x2="end:Q",
                color=alt.Color("label:N", scale=zone_colors, legend=None),
            )
        )
        # Layer 2: the grade letter written at the top of each zone.
        band_labels = (
            alt.Chart(alt.Data(values=zones))
            .mark_text(baseline="bottom", dy=-4, fontWeight="bold", color="#555")
            .encode(x=alt.X("middle:Q", scale=x_scale), y=alt.value(0), text="label:N")
        )
        # A click on a dot selects that restaurant. "clicked" is the name the next cell reads it by,
        # and fields=["camis"] makes the click report the restaurant's ID.
        click = alt.selection_point(name="clicked", fields=["camis"], on="click")

        # Layer 3: one dot per restaurant, best score at the top.
        # The clicked dot stays dark and the others turn light grey; before any click, all are dark.
        # Each row is labeled "1. NAME", "2. NAME", ... so two restaurants with the same name
        # get their own rows, and the order on the chart is the same as the table's.
        chart_rows = results.with_columns(
            (pl.col("rank").cast(pl.String) + pl.lit(". ") + pl.col("name")).alias("label")
        )
        dots = (
            alt.Chart(chart_rows)
            .mark_circle(size=140, opacity=1, cursor="pointer")
            .add_params(click)
            .encode(
                color=alt.condition(click, alt.value("#263238"), alt.value("#b0bec5")),
                x=alt.X("latest_score:Q", scale=x_scale),
                y=alt.Y("label:N", sort=alt.EncodingSortField("rank", order="ascending"), title=None),
                tooltip=[
                    alt.Tooltip("name:N", title="Restaurant"),
                    alt.Tooltip("zipcode:N", title="ZIP"),
                    alt.Tooltip("cuisine:N", title="Cuisine"),
                    alt.Tooltip("latest_score:Q", title="Latest score"),
                    alt.Tooltip("latest_grade:N", title="Grade"),
                    alt.Tooltip("latest_inspection:T", title="Inspected on"),
                ],
            )
        )
        chart = (bands + band_labels + dots).properties(
            height=max(120, 22 * results.height),
            title=alt.Title(
                f"The {results.height} best-scoring restaurants with none of the problems you chose to avoid",
                subtitle=[
                    "Each dot is one restaurant's latest inspection score. Lower is better; the shading shows the grade that score earns.",
                    "Click a dot to see that restaurant's inspection history below.",
                ],
            ),
        )
        # mo.ui.altair_chart makes the chart clickable and lets other cells read the click.
        # chart_selection=False and legend_selection=False stop marimo adding its own selections,
        # so the click above is the only one.
        results_chart = mo.ui.altair_chart(chart, chart_selection=False, legend_selection=False)
        results_view = mo.vstack([
            results_chart,
            mo.ui.table(results.drop("camis"), selection=None, page_size=10),
        ])
    results_view
    return (results_chart,)


@app.cell
def _(mo, results, results_chart):
    # Which restaurant the person clicked in the chart. Both stay None until they click a dot.
    picked_camis = None
    picked_name = None
    if results_chart is not None:
        # selections looks like {"clicked": {"camis": ["50103070"], ...}} after a click,
        # and has no "camis" before a click or after clicking empty space.
        clicked = results_chart.selections.get("clicked", {})
        clicked_ids = clicked.get("camis", [])
        if len(clicked_ids) > 0:
            picked_camis = str(clicked_ids[0])
            for _row in results.iter_rows(named=True):
                if _row["camis"] == picked_camis:
                    picked_name = f"{_row['name']} ({_row['zipcode']})"

    explain_button = mo.ui.run_button(label="Explain its record")
    if picked_name is not None:
        pick_view = mo.hstack([mo.md(f"### {picked_name}"), explain_button], justify="start", align="center")
    else:
        pick_view = mo.md("")
    pick_view
    return explain_button, picked_camis, picked_name


@app.cell
def _(con, picked_camis):
    HISTORY_SQL = """
        SELECT i.inspection_date, i.inspection_type, i.score,
               CASE COALESCE(i.grade, 'none')
                   WHEN 'N' THEN 'Not yet graded'
                   WHEN 'Z' THEN 'Grade pending'
                   WHEN 'P' THEN 'Grade pending (reopened after a closure)'
                   WHEN 'none' THEN 'No grade at this inspection'
                   ELSE i.grade
               END AS grade,
               t.category, t.violation_description
        FROM inspections AS i
        LEFT JOIN violations AS v ON v.inspection_id = i.inspection_id
        LEFT JOIN violation_types AS t ON t.violation_code = v.violation_code
        WHERE i.camis = ?
        ORDER BY i.inspection_date DESC
    """
    history = None
    if picked_camis is not None:
        history = con.execute(HISTORY_SQL, [picked_camis]).pl()
    return (history,)


@app.cell
def _(explain_button, explain_history, history, mo, picked_name):
    if history is None:
        history_view = mo.md("")
    else:
        explanation = mo.md("Press **Explain its record** for a plain-English summary.")
        if explain_button.value:
            try:
                explanation = mo.callout(mo.md(explain_history(picked_name, history.to_dicts())), kind="success")
            except Exception as error:
                explanation = mo.callout(mo.md(f"The AI step failed ({error})."), kind="warn")
        history_view = mo.vstack([explanation, mo.ui.table(history, selection=None, page_size=10)])
    history_view
    return


@app.cell
def _(con, params):
    # Second join: what inspectors cite most often in this area and cuisine.
    CATEGORY_SQL = """
        SELECT t.category, COUNT(*) AS violations
        FROM restaurants AS r
        JOIN inspections AS i ON i.camis = r.camis
        JOIN violations AS v ON v.inspection_id = i.inspection_id
        JOIN violation_types AS t ON t.violation_code = v.violation_code
        WHERE (? = 'Any' OR r.boro = ?)
          AND (? = 'Any' OR r.cuisine = ?)
          AND (len(?) = 0 OR list_contains(?, r.zipcode))
          AND i.inspection_date >= ?
        GROUP BY t.category
        ORDER BY violations DESC
    """

    def category_counts(con, p):
        values = [p["borough"], p["borough"], p["cuisine"], p["cuisine"], p["zipcodes"], p["zipcodes"], p["since"]]
        return con.execute(CATEGORY_SQL, values).pl()

    by_category = category_counts(con, params)
    return (by_category,)


@app.cell
def _(alt, by_category, mo):
    if by_category.height == 0:
        category_view = mo.md("")
    else:
        category_view = (
            alt.Chart(by_category)
            .mark_bar(color="#5c6bc0")
            .encode(
                x=alt.X("violations:Q", title="Violations cited"),
                y=alt.Y("category:N", sort="-x", title=None),
                tooltip=["category", "violations"],
            )
            .properties(title="What inspectors found most often here (all restaurants, same filters)")
        )
    category_view
    return


@app.cell
def _(mo):
    mo.md("""
    ---
    Source: NYC Department of Health and Mental Hygiene,
    [Restaurant Inspection Results](https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j),
    NYC Open Data. Categories are assigned from each violation's official description.

    ## Check: do the numbers agree?
    The cell below recounts the category chart above in plain Python, straight from the downloaded file,
    and compares it with the SQL result.
    """)
    return


@app.cell
def _(by_category, con, mo, params, pl):
    def python_category_counts(p):
        """Recount violations per category with a plain loop over the source file."""
        code_to_category = {}
        for code, category in con.execute("SELECT violation_code, category FROM violation_types").fetchall():
            code_to_category[code] = category

        # Each restaurant's latest borough, ZIP and cuisine, the same way build.py chooses them.
        place = {}
        for camis, boro, zipcode, cuisine in con.execute("SELECT camis, boro, zipcode, cuisine FROM restaurants").fetchall():
            place[camis] = (boro, zipcode, cuisine)

        source = mo.notebook_dir() / "db" / "data" / "inspections.parquet"
        raw = pl.read_parquet(source, columns=["camis", "inspection_date", "violation_code"])

        counts = {}
        for row in raw.iter_rows(named=True):
            if row["violation_code"] is None or row["inspection_date"] is None:
                continue
            if row["inspection_date"][:10] < str(p["since"]):
                continue
            boro, zipcode, cuisine = place[row["camis"]]
            if p["borough"] != "Any" and boro != p["borough"]:
                continue
            if p["cuisine"] != "Any" and cuisine != p["cuisine"]:
                continue
            if p["zipcodes"] and zipcode not in p["zipcodes"]:
                continue
            category = code_to_category[row["violation_code"]]
            counts[category] = counts.get(category, 0) + 1
        return counts

    python_counts = python_category_counts(params)
    sql_counts = {}
    for _row in by_category.iter_rows(named=True):
        sql_counts[_row["category"]] = _row["violations"]

    check_rows = []
    all_match = True
    for _category in sorted(set(python_counts) | set(sql_counts)):
        _same = python_counts.get(_category, 0) == sql_counts.get(_category, 0)
        if not _same:
            all_match = False
        check_rows.append({"category": _category, "python": python_counts.get(_category, 0), "sql": sql_counts.get(_category, 0), "match": _same})

    mo.vstack([
        mo.callout(mo.md("**All counts agree.**" if all_match else "**Counts differ — investigate.**"), kind="success" if all_match else "danger"),
        mo.ui.table(pl.DataFrame(check_rows), selection=None),
    ])
    return


if __name__ == "__main__":
    app.run()
