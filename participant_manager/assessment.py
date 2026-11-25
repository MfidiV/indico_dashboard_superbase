"""Assessment CSV parsing, participant matching and decision preparation."""
import io
import re

import pandas as pd

PASS_MARK = 23
EMAIL_COLUMN = "Email address you registered with for CSS"
POINTS_COLUMN = "Total points"
SHOW_COLUMNS = ["ID", "Name", "Email Address","Degree","Years of Study", "Score", "Status","Review Status"]


def read_excel(file_bytes):
    from io import BytesIO

    return pd.read_excel(
        BytesIO(file_bytes),
        engine="openpyxl"
    )

def _norm_header(h: str) -> str:
    return re.sub(r"\s+", " ", h.strip().lower())


def guess_columns(df: pd.DataFrame):
    """Best guess of (email column, points column); either may be None."""
    cols = list(df.columns)
    norm = {c: _norm_header(c) for c in cols}

    def first(pred):
        return next((c for c in cols if pred(norm[c])), None)

    email = (
        first(lambda h: h == EMAIL_COLUMN.lower())
        or first(lambda h: "email" in h and "registered" in h)
        or first(lambda h: "email" in h)
    )
    points = (
        first(lambda h: h == POINTS_COLUMN.lower())
        or first(lambda h: "total" in h and "point" in h)
        or first(lambda h: "point" in h or "score" in h)
    )
    return email, points


def norm_email(value) -> str:
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"\s+", "", str(value)).lower()


def parse_score(value):
    """'25', '25.5', '25,5' or '25 / 30' -> number; anything else -> None."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    m = re.search(r"[-+]?\d+(?:[.,]\d+)?", str(value))
    return float(m.group().replace(",", ".")) if m else None

# v1.0.3 - Map Indico year-of-study options
def parse_study_year(value):
    """Convert Indico year-of-study options into numeric values."""

    if value is None or pd.isna(value):
        return None

    value = str(value).strip().lower()

    year_mapping = {
        "1st": 1,
        "2nd": 2,
        "3rd": 3,
        "4th": 4,
        "5th and above": 5,
        "completed": 6,
    }

    return year_mapping.get(value)

# v1.0.3 - Evaluate participants using degree and year of study
def evaluate(results, email_col, points_col, participants, pass_mark=PASS_MARK):
    """Compare assessment results with all participants for an event."""

    res = pd.DataFrame({
        "Email": results[email_col].map(norm_email),
        "Score": results[points_col].map(parse_score),
        "Raw": results[points_col],
    })

    res = res[res["Email"] != ""]

    valid = res.dropna(subset=["Score"])
    best = valid.groupby("Email", as_index=False)["Score"].max()

    duplicates = len(valid) - len(best)

    invalid = res[
        res["Score"].isna()
        & ~res["Email"].isin(best["Email"])
    ]

    p = participants.copy()

    # v1.0.3 - Support older participant CSV files
    for column in ["Degree", "Years of Study", "Review Status", "Score"]:
        if column not in p.columns:
            p[column] = ""

    p = p.drop(columns=["Score"])

    p["_email"] = p["Email Address"].map(norm_email)

    matched = p.merge(
        best,
        left_on="_email",
        right_on="Email",
        how="inner"
    )

    unmatched = best[~best["Email"].isin(p["_email"])]

    pending = matched["Status"].str.lower() == "pending"
    passed = matched["Score"] >= pass_mark

    # v1.0.3 - Identify undergraduate students
    undergraduate = (
        matched["Degree"]
        .fillna("")
        .str.contains("undergraduate", case=False, na=False)
    )

    # v1.0.3 - Identify year of study
    study_year = matched["Years of Study"].map(
        parse_study_year
    )

    # v1.0.3 - Identify first and second year students
    first_or_second_year = study_year.isin([1, 2])

    # v1.0.3 - Identify missing or unrecognised undergraduate study years
    invalid_study_year = undergraduate & study_year.isna()

    # v1.0.3 - Apply assessment decisions
    approve = pending & passed & (
        ~undergraduate | (
            ~first_or_second_year & ~invalid_study_year
        )
    )

    reject = pending & (
        ~passed | (undergraduate & first_or_second_year)
    )

    under_review = pending & passed & invalid_study_year

    processed = ~pending

    # v1.0.3 - Prepare scores and review status
    updates = matched[
        ["ID", "Score", "Review Status"]
    ].copy()

    updates.loc[under_review, "Review Status"] = "Under Review"

    # v1.0.3 - Prepare displayed results
    display_columns = [
        column for column in SHOW_COLUMNS
        if column in matched.columns
    ]

    return {
        "approve": matched[approve][display_columns],
        "reject": matched[reject][display_columns],
        "under_review": matched[under_review][display_columns],
        "processed": matched[processed][display_columns],
        "unmatched": unmatched[["Email", "Score"]],
        "invalid": invalid[["Email", "Raw"]],
        "duplicates": duplicates,
        "updates": updates,
    }