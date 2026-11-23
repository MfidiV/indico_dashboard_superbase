"""Assessment CSV parsing, participant matching and decision preparation."""
import io
import re

import pandas as pd

PASS_MARK = 23
EMAIL_COLUMN = "Email address you registered with for CSS"
POINTS_COLUMN = "Total points"
SHOW_COLUMNS = ["ID", "Name", "Email Address", "Score", "Status"]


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
    invalid = res[res["Score"].isna() & ~res["Email"].isin(best["Email"])]

    p = participants.copy()
    p["_email"] = p["Email Address"].map(norm_email)
    matched = p.merge(best, left_on="_email", right_on="Email", how="inner")
    unmatched = best[~best["Email"].isin(p["_email"])]

    pending = matched["Status"] == "pending"
    passed = matched["Score"] >= pass_mark
    return {
        "approve": matched[pending & passed][SHOW_COLUMNS],
        "reject": matched[pending & ~passed][SHOW_COLUMNS],
        "processed": matched[~pending][SHOW_COLUMNS],
        "unmatched": unmatched[["Email", "Score"]],
        "invalid": invalid[["Email", "Raw"]],
        "duplicates": duplicates,
    }
