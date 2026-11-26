
"""Prepare and filter participant data for Champion access."""

# v1.0.4 - Standardise institution names used for Champion assignments
INSTITUTION_ALIASES = {
    "Sol Plaatjie University": "Sol Plaatje University",
    "Sol Plaatje University": "Sol Plaatje University",
    "CPUT": "Cape Peninsula University of Technology",
    "Cape Peninsula University of Technology": "Cape Peninsula University of Technology",
}


# v1.0.4 - Normalise an institution name
def normalise_institution(value):
    institution = str(value).strip()
    return INSTITUTION_ALIASES.get(institution, institution)


# v1.0.4 - Determine the effective institution for each participant
def add_effective_institution(df):
    result = df.copy()

    preferred = (
        result["Preferred designated location"]
        .fillna("")
        .astype(str)
        .str.strip()
        .apply(normalise_institution)
    )

    university = (
        result["University/Institute"]
        .fillna("")
        .astype(str)
        .str.strip()
        .apply(normalise_institution)
    )

    result["effective_institution"] = preferred.where(
        preferred != "",
        university,
    )

    return result


# v1.0.4 - Filter participants to institutions assigned to a Champion
def filter_champion_data(df, allowed_institutions):
    prepared = add_effective_institution(df)

    allowed = {
        normalise_institution(institution)
        for institution in allowed_institutions
        if str(institution).strip()
    }

    return prepared[
        prepared["effective_institution"].isin(allowed)
    ].copy()
