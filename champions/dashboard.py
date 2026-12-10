
"""Champion Dashboard interface."""

import re
import streamlit as st

from champions.access import (
    add_effective_institution,
    filter_champion_data
)


# v1.0.4 - Render the Champion Dashboard
def render_champion_dashboard(
    selected,
    participants_df,
    user,
    assigned_institutions=None
):
    st.title("Champions Dashboard")
    # st.subheader(selected["name"])
    
    # v1.0.7 - Display privacy notice on Champion Dashboard
    st.info(
        """
        **Important: Privacy**

        In compliance with the Protection of Personal Information Act (PoPIA)
        No. 4 of 2013, please read the CHPC's
        [Privacy Notice](https://wiki.chpc.ac.za/workshops:privacy).
        """
    )


    # v2.3.0 - Admins and Coordinators see all institutions.
    if user["role"] in ("admin", "coordinator"):
        prepared = add_effective_institution(
            participants_df
        )

    else:
        prepared = filter_champion_data(
            participants_df,
            assigned_institutions or []
        )

    # v1.0.4 - Get institutions available to the current user
    institutions = sorted(
        institution
        for institution in prepared[
            "effective_institution"
        ].unique()
        if institution
    )

    if not institutions:
        st.info(
            "No student records are available for "
            "your assigned institutions."
        )
        return

    # v1.0.4 - Select an institution within the user's access scope
    selected_institution = st.selectbox(
        "Institution",
        institutions,
        key="champion_institution"
    )

    # v1.0.4 - Filter records for the selected institution
    view = prepared[
        prepared["effective_institution"]
        == selected_institution
    ].copy()

    # v1.0.6 - Restrict Champions to completed registrations only
    if user.get("role") == "champion":
        if "Status" in view.columns:
            view = view[
                view["Status"]
                .astype(str)
                .str.strip()
                .str.lower()
                == "complete"
            ].copy()

    # v1.0.4 - Display student metrics
    st.metric(
        "Students",
        len(view)
    )

    st.subheader("Student registrations")

    # v1.0.6 - Hide internal assessment fields from Champions
    hidden_columns = [
        "effective_institution",
        "Years of Study",
        "Review Status",
        "Score"
    ]

    display_data = view.drop(
        columns=hidden_columns,
        errors="ignore"
    )

    st.dataframe(
        display_data,
        width='stretch',
        hide_index=True
    )

    # v1.0.4 - Export the selected institution's student records
    institution_slug = re.sub(
        r"[^a-zA-Z0-9_-]+",
        "_",
        selected_institution
    ).strip("_")

    st.download_button(
        "⬇ Download student data (CSV)",
        display_data.to_csv(
            index=False
        ).encode("utf-8-sig"),
        file_name=(
            f"event_{selected['event_id']}_"
            f"{institution_slug}_students.csv"
        ),
        mime="text/csv"
    )
