
import pandas as pd
import streamlit as st
import re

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


# ---------------- data loading ----------------

@st.cache_data(show_spinner=False)
def load_df(path: str, mtime: float) -> pd.DataFrame:
    # mtime is part of the cache key, so a fresh cron run
    # invalidates the cache automatically.
    return pd.read_csv(
        path,
        dtype=str,
        encoding="utf-8-sig"
    ).fillna("")


def get_event_df(event):
    path = fd.data_path(
        event["event_id"],
        event["form_id"]
    )

    if not path.exists():
        return None

    return load_df(
        str(path),
        path.stat().st_mtime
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


APP_VERSION = get_app_version()


# ---------------- authentication ----------------

# v1.0.4 - Use shared authentication and role routing
user = get_current_user()
route_user(user)

is_admin = user["role"] == "admin"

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

    main_pages = (
        [
            "Participants",
            "Process assessment results",
            "Champions Dashboard"
        ]
        if is_admin
        else [
            "Champions Dashboard"
        ]
    )

    # v2.1.0 - Keep the selected page valid for the current role
    valid_pages = list(main_pages)

    if is_admin:
        valid_pages.extend([
            "Champion Assignments",
            "Accounts"
        ])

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

    # v2.1.0 - Keep Manage Champions radio selection in sync
    if is_admin:

        manage_page_selection = (
            page
            if page in [
                "Champion Assignments",
                "Accounts"
            ]
            else "Champion Assignments"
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

    # v2.1.0 - Manage Champions submenu (Admin only)
    if is_admin:

        with st.expander(
            "Manage Champions",
            expanded=page in [
                "Champion Assignments",
                "Accounts"
            ]
        ):

            st.radio(
                "Manage Champions",
                [
                    "Champion Assignments",
                    "Accounts"
                ],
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

    # v1.0.4 - Restrict Champions to events assigned to them
    available_events = (
        events
        if is_admin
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
            if not is_admin
            else "No events yet."
        )

    # ---------------- add event ----------------

    if is_admin:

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
                    use_container_width=True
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

        st.caption(
            f"Indico Dashboard · v{APP_VERSION}"
        )


# ---------------- Champion Accounts page ----------------

# v2.1.0 - Accounts management does not require an event selection
if page == "Accounts":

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
        if is_admin
        else "Champions Dashboard"
    )

    st.info(
        "Add an event from the left panel to get started."
        if is_admin
        else "No events have been assigned to you yet. "
             "Please contact an administrator."
    )

    st.stop()


# ---------------- Champion Assignments page ----------------

# v2.1.0 - Render Champion Assignments
if page == "Champion Assignments":

    if not is_admin:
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

    if is_admin:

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

    render_assessment_page(
        selected,
        df,
        user
    )

    st.stop()


# ---------------- participants page ----------------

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


if is_admin:

    with top[1]:

        if st.button(
            "🔄 Refresh",
            use_container_width=True,
            help="Only fetches new registrants"
        ):

            with st.spinner(
                "Fetching new registrants..."
            ):

                fd.sync_event(selected)

            st.cache_data.clear()
            st.rerun()

    with top[2]:

        if st.button(
            "♻️ Full refresh",
            use_container_width=True,
            help="Re-fetches every registrant"
        ):

            with st.spinner(
                "Re-fetching everyone (this can take a while)..."
            ):

                fd.sync_event(
                    selected,
                    full=True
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


# ---------------- bulk actions (admin) ----------------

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
                use_container_width=True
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
    # #     use_container_width=True
    # # ):

    #     st.session_state.bulk = {
    #         "action": "approve",
    #         "ids": targets["ID"].tolist()
    #     }

    if b2.button(
        "❌ Reject",
        disabled=targets.empty,
        use_container_width=True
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
                use_container_width=True,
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
                    )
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
    use_container_width=True,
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
