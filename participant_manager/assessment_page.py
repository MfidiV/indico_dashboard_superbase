
import time

import pandas as pd
import streamlit as st

from . import assessment as asm
from . import indico_actions as ia
from . import fetch_data as fd


def show_batch_result(label, result):
    n_ok = sum(
        item["ok"]
        for item in result["results"]
    )

    failed = [
        item
        for item in result["results"]
        if not item["ok"]
    ]

    message = (
        f"{label}: {n_ok} of "
        f"{result['total']} succeeded."
    )

    (
        st.success
        if not failed and not result["stopped"]
        else st.warning
    )(message)

    if result["stopped"]:
        st.error(
            f"{label} stopped early after repeated failures; "
            "the remaining participants were not touched."
        )

    if failed:
        st.dataframe(
            pd.DataFrame(failed),
            hide_index=True,
            width='stretch'
        )


def render_assessment_page(selected, participants_df, user):
    """
    Render the assessment CSV review and Indico decision workflow.

    v2.3.0:
    Admins and Coordinators can review assessment results.
    Only Admins can execute Indico approval/rejection decisions.
    """

    # v2.3.0 - Allow Admin and Coordinator access to assessment review.
    role = user.get("role")

    if role not in ("admin", "coordinator"):
        st.error(
            "You do not have permission to access assessment results."
        )
        return

    is_admin = role == "admin"

    # v2.3.0 - Prevent a non-Admin from using a previously stored decision plan.
    if not is_admin:
        st.session_state.pop("assess_plan", None)

    st.caption(
        f"Event {selected['event_id']} · "
        f"Form {selected['form_id']}"
    )

    st.write(
        "Upload the assessment results Excel file. Participants are matched by email: "
        "a score at or above the pass mark is approved, a lower score is rejected. "
        "Only pending participants are changed, and participants who are not "
        "in the Excel file are left alone. This uses every participant of the event, "
        "not just the filtered ones."
    )

    # ---------------- fixed pass mark ----------------

    pass_mark = asm.PASS_MARK

    # ---------------- previous processing result ----------------

    prev = st.session_state.get("assess_result")

    if prev:

        if prev.get("approve"):
            show_batch_result(
                "Approve",
                prev["approve"]
            )

        if prev.get("reject"):
            show_batch_result(
                "Reject",
                prev["reject"]
            )

        if prev.get("skipped_reject"):
            st.error(
                "Approvals stopped early, so the rejections "
                "were not run."
            )

        if st.button(
            "Dismiss",
            key="assess_dismiss"
        ):
            del st.session_state["assess_result"]
            st.rerun()

    # ---------------- upload assessment Excel file ----------------

    up = st.file_uploader(
        "Assessment results Excel file",
        type=["xlsx", "xls"],
        key="assess_file"
    )

    results_df = None

    if up is not None:
        try:
            results_df = asm.read_excel(
                up.getvalue()
            )
        except Exception as e:
            st.error(
                f"Could not read the Excel file: {e}"
            )

    # ---------------- evaluate assessment results ----------------

    if results_df is not None:

        cols = list(results_df.columns)

        e_guess, p_guess = asm.guess_columns(
            results_df
        )

        s1, s2 = st.columns(2)

        email_col = s1.selectbox(
            "Email column",
            cols,
            key="assess_email_col",
            index=(
                cols.index(e_guess)
                if e_guess in cols
                else 0
            )
        )

        points_col = s2.selectbox(
            "Points column",
            cols,
            key="assess_points_col",
            index=(
                cols.index(p_guess)
                if p_guess in cols
                else 0
            )
        )

        if email_col == points_col:

            st.error(
                "Choose different columns for email and points."
            )

        else:

            plan = asm.evaluate(
                results_df,
                email_col,
                points_col,
                participants_df,
                pass_mark
            )

            # ---------------- summary metrics ----------------

            # v1.0.1 - Include undergraduate review count
            m1, m2, m3, m4, m5, m6 = st.columns(6)

            m1.metric("To approve", len(plan["approve"]))
            m2.metric("To reject", len(plan["reject"]))
            m3.metric("Under review", len(plan["under_review"]))
            m4.metric("Already processed", len(plan["processed"]))
            m5.metric("Email not found", len(plan["unmatched"]))
            m6.metric("Invalid score", len(plan["invalid"]))

            if plan["duplicates"]:
                st.info(
                    f"{plan['duplicates']} duplicate email(s) "
                    "in the Excel file; the highest score is used."
                )

            # ---------------- review results ----------------

            # v1.0.1 - Add separate undergraduate review tab
            tabs = st.tabs([
                "Approve",
                "Reject",
                "Under Review",
                "Already processed",
                "Email not found",
                "Invalid score"
            ])

            for tab, name_ in zip(
                tabs,
                [
                    "approve",
                    "reject",
                    "under_review",
                    "processed",
                    "unmatched",
                    "invalid"
                ]
            ):
                with tab:
                    st.dataframe(
                        plan[name_],
                        hide_index=True,
                        width='stretch'
                    )

            # ---------------- prepare decisions ----------------

            n_act = (
                len(plan["approve"])
                + len(plan["reject"])
            )

            # v2.3.0 - Only Admins can prepare Indico decisions.
            if is_admin and st.button(
                f"Apply decisions ({n_act})",
                type="primary",
                disabled=n_act == 0,
                key="assess_apply"
            ):

                st.session_state.assess_plan = {
                    "approve": plan["approve"]["ID"].tolist(),
                    "reject": plan["reject"]["ID"].tolist(),
                    "pass_mark": pass_mark,
                    "nonce": int(time.time() * 1000),
                }

    # ---------------- confirmation ----------------

    # v2.3.0 - Only Admins can access the confirmation workflow.
    ap = st.session_state.get("assess_plan")

    if ap and is_admin:

        n_app = len(ap["approve"])
        n_rej = len(ap["reject"])

        total = n_app + n_rej

        with st.container(border=True):

            st.warning(
                f"You are about to **approve {n_app}** and "
                f"**reject {n_rej}** participant(s) "
                f"(pass mark {ap['pass_mark']:g}) "
                f"in *{selected['name']}*. "
                "This changes their status in Indico and "
                "Indico may email each of them."
            )

            typed = st.text_input(
                f"Type {total} and press Enter to confirm",
                key=f"assess_typed_{ap['nonce']}"
            )

            c1, c2, _ = st.columns([1, 1, 4])

            if c1.button(
                "Confirm",
                type="primary",
                key="assess_confirm",
                disabled=typed.strip() != str(total)
            ):

                bar = st.progress(
                    0.0,
                    text="Working..."
                )

                def make_progress(offset):
                    return lambda i, t_: bar.progress(
                        (offset + i) / total,
                        text=f"{offset + i}/{total}"
                    )

                out = {
                    "approve": None,
                    "reject": None
                }

                # ---------------- approve participants ----------------

                if ap["approve"]:

                    out["approve"] = ia.bulk_change(
                        selected,
                        ap["approve"],
                        "approve",
                        user["username"],
                        progress=make_progress(0),
                        role=user["role"]
                    )

                # If approvals stop early, do not continue
                # with rejections.
                if (
                    out["approve"]
                    and out["approve"]["stopped"]
                ):

                    out["skipped_reject"] = True

                # ---------------- reject participants ----------------

                elif ap["reject"]:

                    out["reject"] = ia.bulk_change(
                        selected,
                        ap["reject"],
                        "reject",
                        user["username"],
                        progress=make_progress(n_app),
                        role=user["role"]
                    )

                # Save results for display.
                st.session_state.assess_result = out

                del st.session_state["assess_plan"]

                st.cache_data.clear()
                st.rerun()

            if c2.button(
                "Cancel",
                key="assess_cancel"
            ):

                del st.session_state["assess_plan"]
                st.rerun()
