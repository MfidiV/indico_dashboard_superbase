import pandas as pd
import streamlit as st
import re
import requests #test

from pathlib import Path

from authentication.login_page import render_logout
from authentication.routing import get_current_user, route_user

from participant_manager import fetch_data as fd
from participant_manager import indico_actions as ia

# v1.0.4 - Import modular Champion Dashboard functionality
from champions import assignments as ca
from champions.dashboard import render_champion_dashboard

# v1.0.5 - Import dedicated Champion management page
from champions.management import render_champion_management

# v2.1.0 - Import Champion account administration
from champions.accounts import render_accounts_page


# Centred layout for the login screens (matches the test dashboard),
# wide layout once the user is signed in.
_authenticated = st.session_state.get("stage") == "authenticated"

st.set_page_config(
    page_title="Participant Dashboard",
    layout="wide" if _authenticated else "centered",
)


@st.cache_data(show_spinner=False, ttl=300)
def load_df(event_id: int, form_id: int) -> pd.DataFrame | None:
    # Cached for five minutes; every sync, approval and assessment
    # action calls st.cache_data.clear() so changes appear immediately.
    rows = fd.load_participant_rows(
        {"event_id": event_id, "form_id": form_id}
    )

    if not rows:
        return None

    return (
        pd.DataFrame(rows)
        .reindex(columns=fd.COLUMNS)
        .fillna("")
        .astype(str)
    )


def get_event_df(event):
    return load_df(
        int(event["event_id"]),
        int(event["form_id"])
    )


def get_app_version():
    changelog = Path(__file__).parent / "CHANGELOG.md"

    try:
        content = changelog.read_text(encoding="utf-8")

        match = re.search(
            r"^## \[(\d+\.\d+\.\d+)\]",
            content,
            re.MULTILINE
        )

        return match.group(1) if match else "dev"

    except FileNotFoundError:
        return "dev"


def sync_with_progress(event, full=False):
    """
    Run an Indico sync and display registration-level progress.

    The progress callback is called by fetch_data.fetch_rows()
    after each registration has been processed.
    """

    progress_bar = st.progress(
        0.0,
        text="Connecting to Indico..."
    )

    progress_caption = st.empty()

    def update_progress(current, total):

        if total == 0:
            progress_bar.progress(
                1.0,
                text="No registrations found."
            )

            progress_caption.caption(
                "There are no registrations to process."
            )

            return

        percentage = current / total

        progress_bar.progress(
            percentage,
            text=(
                f"Processing registrations: "
                f"{current:,} / {total:,}"
            )
        )

        progress_caption.caption(
            f"{current:,} of {total:,} registrations processed."
        )

    result = fd.sync_event(
        event,
        full=full,
        progress_callback=update_progress
    )

    progress_bar.empty()
    progress_caption.empty()

    return result


APP_VERSION = get_app_version()


# ---------------- authentication ----------------

# v1.0.4 - Use shared authentication and role routing
user = get_current_user()
route_user(user)

# v2.3.0 - Separate Admin, Coordinator and Champion permissions.
role = user["role"]
is_admin = role == "admin"
is_coordinator = role == "coordinator"
is_staff = is_admin or is_coordinator

events = fd.load_events()


# ---------------- sidebar ----------------

with st.sidebar:

    st.markdown(
        f"**{user['username']}** · {user['role']}"
    )

    # v1.0.2 - Use shared logout handler
    render_logout()

    # v2.1.0 - Main navigation and Manage Champions submenu
    st.divider()
    st.subheader("Navigation")

    # v2.3.0 - Admins and Coordinators have staff navigation.
    main_pages = (
        [
            "Participants",
            "Process assessment results",
            "Champions Dashboard"
        ]
        if is_staff
        else [
            "Champions Dashboard"
        ]
    )

    # v2.3.0 - Coordinators can manage assignments, but not accounts.
    manage_pages = []

    if is_staff:
        manage_pages.append("Champion Assignments")

    if is_admin:
        manage_pages.append("Accounts")

    # v2.1.0 - Keep the selected page valid for the current role
    valid_pages = list(main_pages)
    valid_pages.extend(manage_pages)

    if st.session_state.get("app_page") not in valid_pages:
        st.session_state["app_page"] = main_pages[0]

    page = st.session_state.get(
        "app_page",
        main_pages[0]
    )

    # v2.1.0 - Keep main navigation radio selection in sync
    main_page_selection = (
        page
        if page in main_pages
        else main_pages[0]
    )

    if (
        st.session_state.get("main_page_choice")
        != main_page_selection
    ):
        st.session_state["main_page_choice"] = main_page_selection

    # v2.3.0 - Keep Manage Champions radio selection valid for each role.
    if is_staff:

        manage_page_selection = (
            page
            if page in manage_pages
            else manage_pages[0]
        )

        if (
            st.session_state.get("manage_champions_choice")
            != manage_page_selection
        ):
            st.session_state["manage_champions_choice"] = (
                manage_page_selection
            )

    def select_main_page():
        st.session_state["app_page"] = (
            st.session_state["main_page_choice"]
        )

    def select_manage_page():
        st.session_state["app_page"] = (
            st.session_state["manage_champions_choice"]
        )

    # v2.1.0 - Main navigation radio buttons
    st.radio(
        "Select page",
        main_pages,
        key="main_page_choice",
        on_change=select_main_page,
        label_visibility="collapsed"
    )

    # v2.3.0 - Keep the existing radio-button submenu.
    # Coordinators see Champion Assignments only.
    if is_staff:

        with st.expander(
            "Manage Champions",
            expanded=page in manage_pages
        ):

            st.radio(
                "Manage Champions",
                manage_pages,
                key="manage_champions_choice",
                on_change=select_manage_page,
                label_visibility="collapsed"
            )

    # v2.1.0 - Get the currently selected page
    page = st.session_state.get(
        "app_page",
        main_pages[0]
    )

    # ---------------- event selection ----------------

    st.divider()
    st.subheader("Events")

    # v2.3.0 - Coordinators can access all events.
    # Champions remain restricted to their assigned events.
    available_events = (
        events
        if is_staff
        else ca.events_for_champion(
            events,
            user["username"]
        )
    )

    selected = None

    if available_events:

        # v1.0.4 - Keep the event selection stable across reruns
        event_options = {
            f"{event['event_id']}_{event['form_id']}": event
            for event in available_events
        }

        event_keys = list(event_options)

        # v1.0.5 - Keep the selected event valid when event options change
        if (
            st.session_state.get("selected_event")
            not in event_keys
        ):
            st.session_state["selected_event"] = event_keys[0]

        selected_event_key = st.radio(
            "Select an event",
            event_keys,
            format_func=lambda key: event_options[key]["name"],
            key="selected_event",
            label_visibility="collapsed"
        )

        selected = event_options[selected_event_key]

    else:
        st.caption(
            "No events have been assigned to you."
            if not is_staff
            else "No events yet."
        )

    # ---------------- add event ----------------

    # v2.3.0 - Admins and Coordinators can add and remove events.
    if is_staff:

        with st.expander(
            "➕ Add event",
            expanded=not events
        ):

            with st.form(
                "add_event",
                clear_on_submit=True
            ):

                name = st.text_input(
                    "Display name (optional)"
                )

                event_id = st.number_input(
                    "Event code (Indico event ID)",
                    min_value=1,
                    step=1,
                    value=None
                )

                form_id = st.number_input(
                    "Registration form ID",
                    min_value=1,
                    step=1,
                    value=None
                )

                submitted = st.form_submit_button(
                    "Add and fetch data",
                    width='stretch'
                )

            if submitted:

                if not event_id or not form_id:

                    st.error(
                        "Event code and form ID are required."
                    )

                elif any(
                    e["event_id"] == event_id
                    and e["form_id"] == form_id
                    for e in events
                ):

                    st.warning(
                        "That event / form is already added."
                    )

                else:

                    ev = {
                        "name": name.strip()
                        or f"Event {int(event_id)}",
                        "event_id": int(event_id),
                        "form_id": int(form_id),
                    }

                    events.append(ev)
                    fd.save_events(events)

                    with st.spinner(
                        "Fetching participants from Indico..."
                    ):

                        result = fd.sync_event(ev)

                    if result.get("error"):

                        st.error(
                            "Event saved, but the first fetch "
                            f"failed: {result['error']}"
                        )

                    else:

                        st.success(
                            f"Fetched {result['count']} participants."
                        )

                    st.cache_data.clear()
                    st.rerun()

        if selected and st.button(
            "🗑 Remove selected event"
        ):

            events = [
                event
                for event in events
                if event != selected
            ]

            fd.save_events(events)
            st.rerun()

    # v2.3.0 - Show version for all roles.
    st.caption(
        f"Indico Dashboard · v{APP_VERSION}"
    )

    if is_admin:
        try:
            response = requests.get("https://api.ipify.org", timeout=10)
            st.write("Streamlit outbound IP:", response.text)
        except requests.RequestException as e:
            st.error(f"Could not determine outbound IP: {e}")


# ---------------- Champion Accounts page ----------------

# v2.1.0 - Accounts management does not require an event selection
if page == "Accounts":

    # v2.3.0 - Champion account administration remains Admin-only.
    if not is_admin:
        st.error(
            "You do not have permission to access this page."
        )
        st.stop()

    render_accounts_page()
    st.stop()


# ---------------- event selection check ----------------

# v1.0.4 - Display a role-appropriate message when no event is available
if not selected:

    st.title(
        "Participant Dashboard"
        if is_staff
        else "Champions Dashboard"
    )

    st.info(
        "Add an event from the left panel to get started."
        if is_staff
        else "No events have been assigned to you yet. "
             "Please contact an administrator."
    )

    st.stop()


# ---------------- Champion Assignments page ----------------

# v2.1.0 - Render Champion Assignments
if page == "Champion Assignments":

    # v2.3.0 - Admins and Coordinators can manage assignments.
    if not is_staff:
        st.error(
            "You do not have permission to access this page."
        )
        st.stop()

    df = get_event_df(selected)

    render_champion_management(
        selected,
        df
    )

    st.stop()


# ---------------- Champions Dashboard ----------------

# v1.0.4 - Render Champion Dashboard using the selected event
if page == "Champions Dashboard":

    df = get_event_df(selected)

    if df is None:

        st.info(
            "No participant data is available for this event."
        )

        st.stop()

    # v2.3.0 - Admins and Coordinators see all institutions.
    # Champions remain restricted to assigned institutions.
    if is_staff:

        assigned_institutions = None

    else:

        assigned_institutions = (
            ca.get_champion_institutions(
                selected,
                user["username"]
            )
        )

    render_champion_dashboard(
        selected,
        df,
        user,
        assigned_institutions
    )

    st.stop()


# ---------------- assessment page ----------------

if page == "Process assessment results":

    from participant_manager.assessment_page import (
        render_assessment_page
    )

    st.title("Process assessment results")
    st.subheader(selected["name"])

    df = get_event_df(selected)

    if df is None:

        st.info(
            "No participant data is available yet. "
            "Refresh the event data and try again."
        )

        st.stop()

    # v2.3.0 - The assessment page enforces Admin-only decisions.
    render_assessment_page(
        selected,
        df,
        user
    )

    st.stop()


# ---------------- participants page ----------------

# v2.3.0 - Only staff roles can access the Participants page.
if not is_staff:
    st.error(
        "You do not have permission to access this page."
    )
    st.stop()

st.title(selected["name"])

key = (
    f"{selected['event_id']}_{selected['form_id']}"
)

status = fd.load_status().get(key, {})

top = st.columns([4, 1, 1])

with top[0]:

    caption = (
        f"Event {selected['event_id']} · "
        f"Form {selected['form_id']}"
    )

    if status.get("time"):

        caption += (
            f" · last sync "
            f"{status['time'].replace('T', ' ')} UTC"
        )

        if "new" in status:
            caption += f" ({status['new']} new)"

    st.caption(caption)

    if status.get("error"):

        st.warning(
            "Last sync failed (showing previous data): "
            f"{status['error']}"
        )

    if status.get("failed"):

        st.warning(
            f"{status['failed']} registrations could not "
            "be fetched in the last sync."
        )


# v2.3.0 - Admins and Coordinators can refresh event data.
with top[1]:

    if st.button(
        "🔄 Refresh",
        width='stretch',
        help="Only fetches new registrants"
    ):

        result = sync_with_progress(
            selected,
            full=False
        )

        if result.get("error"):
            st.error(
                f"Refresh failed: {result['error']}"
            )

        else:
            st.success(
                f"Refresh complete. "
                f"{result.get('new', 0)} new registration(s), "
                f"{result.get('refreshed', 0)} refreshed, "
                f"{result.get('failed', 0)} failed."
            )

        st.cache_data.clear()
        st.rerun()


with top[2]:

    if st.button(
        "♻️ Full refresh",
        width='stretch',
        help="Re-fetches every registrant"
    ):

        result = sync_with_progress(
            selected,
            full=True
        )

        if result.get("error"):
            st.error(
                f"Full refresh failed: {result['error']}"
            )

        else:
            st.success(
                f"Full refresh complete. "
                f"{result.get('count', 0)} registrations saved, "
                f"{result.get('failed', 0)} failed."
            )

        st.cache_data.clear()
        st.rerun()


df = get_event_df(selected)

if df is None:

    st.info(
        "No data yet. It will appear after the next sync."
    )

    st.stop()


# ---------------- filters ----------------

YEAR_ORDER = [
    "1st",
    "2nd",
    "3rd",
    "4th",
    "5th and Above",
    "Completed"
]


def split_years(value: str):
    return [
        year.strip()
        for year in value.split(";")
        if year.strip()
    ]


f1, f2, f3 = st.columns(3)

locations = sorted(
    x for x in df["Preferred designated location"].unique()
    if x
)

degrees = sorted(
    x for x in df["Degree"].unique()
    if x
)

sel_loc = f1.multiselect(
    "Preferred designated location",
    locations,
    placeholder="All locations"
)

sel_deg = f2.multiselect(
    "Degree",
    degrees,
    placeholder="All degrees"
)

years = sorted(
    {
        year
        for value in df["Years of Study"]
        for year in split_years(value)
    },
    key=lambda year: (
        YEAR_ORDER.index(year)
        if year in YEAR_ORDER
        else len(YEAR_ORDER)
    )
)

sel_years = f3.multiselect(
    "Years of Study",
    years,
    placeholder="All years"
)


view = df

if sel_loc:

    view = view[
        view["Preferred designated location"].isin(sel_loc)
    ]

if sel_deg:

    view = view[
        view["Degree"].isin(sel_deg)
    ]

if sel_years:

    # Multi-choice field: match if ANY selected year
    # is in the participant's list.
    view = view[
        view["Years of Study"].apply(
            lambda value: any(
                year in sel_years
                for year in split_years(value)
            )
        )
    ]


# ---------------- bulk actions (admin only) ----------------

# v2.3.0 - Coordinators cannot execute bulk approval/rejection.
if is_admin:

    st.subheader("Bulk actions")

    result = st.session_state.get("bulk_result")

    if result:

        n_ok = sum(
            r["ok"]
            for r in result["results"]
        )

        failed = [
            r for r in result["results"]
            if not r["ok"]
        ]

        msg = (
            f"{result['action'].title()}: "
            f"{n_ok} of {result['total']} succeeded."
        )

        (
            st.success
            if not failed and not result["stopped"]
            else st.warning
        )(msg)

        if result["stopped"]:

            st.error(
                "Stopped early after repeated failures. "
                "The remaining participants were not touched."
            )

        if failed:

            st.dataframe(
                pd.DataFrame(failed),
                hide_index=True,
                width='stretch'
            )

        if st.button("Dismiss"):

            del st.session_state["bulk_result"]
            st.rerun()

    targets = view[
        view["Status"] == "pending"
    ]

    skipped = len(view) - len(targets)

    st.caption(
        f"{len(targets)} pending participant(s) "
        "in the current filter will be affected"
        + (
            f" ({skipped} that are not pending are skipped)."
            if skipped
            else "."
        )
    )

    b1, b2, _ = st.columns([1, 1, 4])

    # Hide the approve button for now, since we don't have a use case for it yet here.
    # # if b1.button(
    # #     "✅ Approve",
    # #     disabled=targets.empty,
    # #     width='stretch'
    # # ):

    #     st.session_state.bulk = {
    #         "action": "approve",
    #         "ids": targets["ID"].tolist()
    #     }

    if b2.button(
        "❌ Reject",
        disabled=targets.empty,
        width='stretch'
    ):

        st.session_state.bulk = {
            "action": "reject",
            "ids": targets["ID"].tolist()
        }

    bulk = st.session_state.get("bulk")

    if bulk:

        n = len(bulk["ids"])
        verb = bulk["action"]

        with st.container(border=True):

            st.warning(
                f"You are about to **{verb} {n} participant(s)** "
                f"in *{selected['name']}*. "
                "This changes their status in Indico and "
                "Indico may email them."
            )

            people = df[
                df["ID"].isin(bulk["ids"])
            ][
                [
                    "ID",
                    "Name",
                    "Degree",
                    "Years of Study",
                    "Preferred designated location"
                ]
            ]

            st.dataframe(
                people,
                hide_index=True,
                width='stretch',
                height=200
            )

            typed = st.text_input(
                f"Type {n} and press Enter to confirm"
            )

            c1, c2, _ = st.columns([1, 1, 4])

            if c1.button(
                f"Confirm {verb}",
                type="primary",
                disabled=typed.strip() != str(n)
            ):

                bar = st.progress(
                    0.0,
                    text="Working..."
                )

                res = ia.bulk_change(
                    selected,
                    bulk["ids"],
                    verb,
                    user["username"],
                    progress=lambda i, total: bar.progress(
                        i / total,
                        text=f"{i}/{total}"
                    ),
                    # v2.3.0 - Explicitly pass the authenticated role.
                    role=user["role"]
                )

                res["action"] = verb

                st.session_state.bulk_result = res

                del st.session_state["bulk"]

                st.cache_data.clear()
                st.rerun()

            if c2.button("Cancel"):

                del st.session_state["bulk"]
                st.rerun()


# ---------------- metrics ----------------

m = st.columns(4)

m[0].metric(
    "Participants",
    len(view),
    delta=f"of {len(df)} total",
    delta_color="off"
)

m[1].metric(
    "Locations",
    view["Preferred designated location"]
    .replace("", pd.NA)
    .nunique()
)

m[2].metric(
    "Complete",
    int((view["Status"] == "complete").sum())
)

m[3].metric(
    "Pending",
    int((view["Status"] == "pending").sum())
)


# ---------------- charts ----------------

c1, c2 = st.columns(2)

with c1:

    st.markdown(
        "**By preferred designated location**"
    )

    st.bar_chart(
        view["Preferred designated location"]
        .replace("", "(none)")
        .value_counts()
    )

with c2:

    st.markdown("**By degree**")

    st.bar_chart(
        view["Degree"]
        .replace("", "(none)")
        .value_counts()
    )


# ---------------- table ----------------

st.subheader("Participants")

st.dataframe(
    view,
    width='stretch',
    hide_index=True
)

st.download_button(
    "⬇ Download filtered data (CSV)",
    view.to_csv(index=False).encode("utf-8-sig"),
    file_name=(
        f"event_{selected['event_id']}_participants.csv"
    ),
    mime="text/csv"
)