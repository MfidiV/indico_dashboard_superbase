
"""Admin page for managing Champion institution assignments."""

import pandas as pd
import streamlit as st

from authentication import auth
from champions import assignments as ca
from champions.access import add_effective_institution


# v1.0.5 - Render the dedicated Champion management page
def render_champion_management(event, participants_df):

    st.title("Chammpions Assignment")

    st.caption(
        f"{event['name']} · "
        f"Event {event['event_id']} · "
        f"Form {event['form_id']}"
    )

    st.divider()

    # v1.0.5 - Load all registered Champion accounts
    users = auth.load_users()

    champions = sorted(
        username
        for username, details in users.items()
        if details.get("role") == "champion"
    )

    if not champions:
        st.info(
            "No Champion accounts have been created yet."
        )
        return

    # v1.0.5 - Show existing assignments for the selected event
    st.subheader("Current Champion assignments")

    assignment_rows = []

    for champion in champions:

        institutions = ca.get_champion_institutions(
            event,
            champion
        )

        assignment_rows.append({
            "Champion": champion,
            "Assigned institutions": (
                ", ".join(institutions)
                if institutions
                else "No institutions assigned"
            ),
            "Number of institutions": len(institutions)
        })

    st.dataframe(
        pd.DataFrame(assignment_rows),
        hide_index=True,
        use_container_width=True
    )

    st.divider()

    # v1.0.5 - Display institution assignment controls
    st.subheader("Assign institutions")

    if participants_df is None:

        st.warning(
            "Participant data is not available for this event. "
            "Institution assignments cannot be updated."
        )

        return

    prepared_df = add_effective_institution(
        participants_df
    )

    institution_options = sorted(
        institution
        for institution in prepared_df[
            "effective_institution"
        ].unique()
        if institution
    )

    if not institution_options:

        st.warning(
            "No institutions were found in the event registrations."
        )

        return

    # v1.0.5 - Select a Champion account
    selected_champion = st.selectbox(
        "Select Champion",
        champions,
        key="manage_champion_account"
    )

    current_assignments = ca.get_champion_institutions(
        event,
        selected_champion
    )

    # v1.0.5 - Retain assignments even if an institution
    # is no longer present in the current registration data
    available_options = sorted(
        set(institution_options + current_assignments)
    )

    selected_institutions = st.multiselect(
        "Assigned institutions",
        available_options,
        default=current_assignments,
        key=(
            f"manage_champion_institutions_"
            f"{event['event_id']}_"
            f"{event['form_id']}_"
            f"{selected_champion}"
        ),
        help=(
            "A Champion can be assigned to multiple institutions. "
            "Clear all selections to remove their assignments "
            "for this event."
        )
    )

    # v1.0.5 - Save event-specific Champion assignments
    if st.button(
        "Save assignments",
        type="primary",
        use_container_width=True
    ):

        ca.set_champion_institutions(
            event,
            selected_champion,
            selected_institutions
        )

        st.success(
            f"Assignments updated for {selected_champion}."
        )

        st.rerun()
