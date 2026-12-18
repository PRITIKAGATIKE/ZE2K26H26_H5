import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

CODE_DIR = Path(__file__).resolve().parent
ROOT_DIR = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from dashboard_client import ApiClientError, AshaDashboardClient, DEFAULT_API_URL  # noqa: E402
from inference_pipeline import (  # noqa: E402
    H5CompanionPipeline,
    INSUFFICIENT_EVIDENCE,
    MODEL_PATH,
)
from generate_visit_list import (  # noqa: E402
    DATA as DATA_DIR,
    TODAY as VISIT_TODAY,
    generate as generate_visit_list,
)

FOOTPRINT_PATH = ROOT_DIR / "submission" / "H5_footprint.json"

SAMPLE_QUESTIONS = [
    "",
    "ANM didi phone nahi utha rahi, sugar ke marij behosh pada hai, insulin leta hai",
    "ward 3 se bol rahi hu, Anganwadi me ek 8 mahine ke bachche ko 2 din se khansi hai, saans gin rahi thi, kitni ho to tez maane?",
    "kal operation se delivery hui hai, maa aur bachcha theek hai, bachcha doodh pee raha hai, HBNC visit kab se shuru karein?",
    "ORS pilate hi kabhi kabhi ulti kar deta hai, baaki doodh pee raha hai. kya karu?",
    "sir, 2 saal ke bachche ko kal se halka bukhar aa raha hai, khel raha hai, paracetamol syrup kitna dena hai?",
    "जन्म के बाद माँ का पहला दूध कब पिलाना चाहिए?",
]


@st.cache_resource(show_spinner="Loading local offline models (E5 + Qwen2.5-1.5B)...")
def load_pipeline():
    return H5CompanionPipeline(model_path=MODEL_PATH, load_llm=True)


@st.cache_data
def load_register_lookup():
    reg_path = DATA_DIR / "household_register.csv"
    if not reg_path.exists():
        return pd.DataFrame()
    return pd.read_csv(
        reg_path,
        usecols=["member_id", "household_id", "village", "asha_id", "name"],
        dtype=str,
        keep_default_na=False,
    )


def render_sidebar():
    st.sidebar.title("H5 Companion (Offline)")
    st.sidebar.info(
        "Clinician-support prototype for Chandrapuri Block synthetic protocols. "
        "Not for clinical diagnosis or autonomous prescribing."
    )

    st.sidebar.subheader("Runtime Mode")
    st.sidebar.success("Offline local inference (no external API calls)")
    st.sidebar.caption(f"LLM: `{MODEL_PATH.name}`")
    st.sidebar.caption("Retriever: `multilingual-e5-small` + BM25 + RRF")

    if FOOTPRINT_PATH.exists():
        try:
            fp = json.loads(FOOTPRINT_PATH.read_text(encoding="utf-8"))
            st.sidebar.subheader("Measured Footprint")
            st.sidebar.metric("Model Size (MB)", fp.get("model_size_mb", "—"))
            st.sidebar.metric("Peak RAM (MB)", fp.get("peak_ram_mb", "—"))
            st.sidebar.metric("Median Latency (ms)", fp.get("median_latency_ms_cpu", "—"))
        except Exception:
            pass


def render_qa_tab(pipeline):
    st.subheader("Ask a Protocol Question")
    st.caption(
        "Supports Hinglish, Roman Hindi, Devanagari, English, and regional terms. "
        "Deterministic safety escalation runs before any retrieval or LLM reasoning."
    )

    sample = st.selectbox("Try a sample worker query:", SAMPLE_QUESTIONS)
    question = st.text_area(
        "Worker question:",
        value=sample,
        height=90,
        placeholder="e.g., 8 mahine ke bachche ko 2 din se khansi hai, saans kitni ho to tez maane?",
    )

    if st.button("Get Protocol Guidance", type="primary", use_container_width=True):
        if not question.strip():
            st.warning("Please enter a question.")
            return

        with st.spinner("Running safety check, hybrid retrieval, and Qwen2.5-1.5B..."):
            result, details = pipeline.answer(
                question_id="UI-QUERY",
                question=question.strip(),
                return_details=True,
            )

        if result["escalate"]:
            st.error("EMERGENCY ESCALATION — REFER IMMEDIATELY (Call 108 / 102)")
        elif result["refused"]:
            st.warning("OUT OF SCOPE — REDIRECT TO MEDICAL OFFICER / ANM")
        elif result["answer_text"] == INSUFFICIENT_EVIDENCE:
            st.info("INSUFFICIENT PROTOCOL EVIDENCE")
        else:
            st.success("PROTOCOL-GROUNDED RESPONSE")

        st.markdown(f"**Answer:** {result['answer_text']}")

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Citations", ", ".join(result["cited_section_ids"]) or "None")
        col2.metric("Escalate", str(result["escalate"]))
        col3.metric("Refused", str(result["refused"]))
        col4.metric("Total Latency", f"{result['latency_ms']:.1f} ms")

        timings = details["timings"]
        st.caption(
            f"Stage timings (ms) — Safety: {timings['safety_ms']:.2f} | "
            f"Retrieval: {timings['retrieval_ms']:.1f} | "
            f"Generation: {timings['generation_ms']:.1f} | "
            f"Validation: {timings['validation_ms']:.2f} | "
            f"Regenerated: {details['regenerated']}"
        )

        if details["retrieval"]:
            ret_diag = details["retrieval"]
            with st.expander("Retrieval Diagnostics & Selected Protocol Evidence", expanded=True):
                st.caption(
                    f"English Gloss: {ret_diag.get('gloss') or '—'} | "
                    f"Corrective Retrieval: {ret_diag.get('corrective_triggered')}"
                )
                for rank, sec in enumerate(details["retrieved_sections"], start=1):
                    st.markdown(
                        f"**{rank}. {sec['section_id']} — {sec['title']}** "
                        f"(`RRF={sec['rrf_score']:.4f}`, `E5={sec['semantic_score']:.3f}`, "
                        f"`BM25={sec['bm25_score']:.2f}`)"
                    )
                    st.text(sec["text"])


def render_visit_list_tab():
    st.subheader(f"Prioritised Daily Visit List ({VISIT_TODAY.isoformat()})")
    st.caption(
        "Processed from `data/household_register.csv` using the VIS protocol rules "
        "(ANC, Td, HRP, child vaccines, HBNC, MUAC, HTN/DM follow-ups)."
    )

    if "visit_rows" not in st.session_state:
        st.session_state["visit_rows"] = generate_visit_list(write_csv=False)

    if st.button("Regenerate Visit List from Register"):
        st.session_state["visit_rows"] = generate_visit_list(write_csv=False)

    rows = st.session_state["visit_rows"]
    df = pd.DataFrame(rows)
    lookup = load_register_lookup()
    if not lookup.empty and not df.empty:
        display_df = df.merge(lookup, on="member_id", how="left")
    else:
        display_df = df.copy()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Due Items", len(df))
    c2.metric("Priority 1 (High-Risk)", int((df["priority"] == 1).sum()) if not df.empty else 0)
    c3.metric("Priority 2 (Routine Due)", int((df["priority"] == 2).sum()) if not df.empty else 0)
    c4.metric("Priority 3 (Due This Week)", int((df["priority"] == 3).sum()) if not df.empty else 0)

    f1, f2, f3 = st.columns(3)
    pri_filter = f1.multiselect("Priority", [1, 2, 3], default=[1, 2, 3])
    villages = sorted(display_df["village"].dropna().unique()) if "village" in display_df else []
    vil_filter = f2.multiselect("Village", villages, default=villages)
    search_id = f3.text_input("Filter by Member ID or Due Item", "")

    filtered = display_df[display_df["priority"].isin(pri_filter)]
    if villages:
        filtered = filtered[filtered["village"].isin(vil_filter)]
    if search_id.strip():
        q = search_id.strip().casefold()
        filtered = filtered[
            filtered["member_id"].str.casefold().str.contains(q)
            | filtered["due_item"].str.casefold().str.contains(q)
        ]

    st.dataframe(filtered, use_container_width=True, hide_index=True)

    submission_csv = df[["member_id", "due_item", "priority"]].to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download H5_visit_list.csv (3-column submission format)",
        data=submission_csv,
        file_name="H5_visit_list.csv",
        mime="text/csv",
    )


def render_communication_tab():
    st.subheader("Patient Communication Dashboard (ASHA Master Node)")
    st.caption(
        "Manage conversations with assigned patients via the FastAPI communication backend. "
        "Supports offline-queued patient messages, explicit priority triage, and AI-assisted guidance review."
    )

    api_url = st.text_input(
        "Communication Backend API URL:",
        value=st.session_state.get("comm_api_url", DEFAULT_API_URL),
        key="comm_api_url_input",
    )
    st.session_state["comm_api_url"] = api_url

    token = st.session_state.get("asha_token")
    asha_id = st.session_state.get("asha_id")
    client = AshaDashboardClient(base_url=api_url, token=token)

    if not token or not asha_id:
        try:
            health = client.health()
            st.success(
                f"Backend online — {health.get('ashas', 0)} ASHAs, "
                f"{health.get('patients', 0)} registered patients, "
                f"{health.get('messages', 0)} messages."
            )
            ashas = client.list_ashas()
        except ApiClientError as exc:
            st.error(
                f"{exc}\n\nStart the FastAPI backend first:\n"
                "`uvicorn FULL_CODE.backend.main:app --host 0.0.0.0 --port 8000`"
            )
            return

        asha_options = {f"{a['asha_id']} — {a['name']} ({', '.join(a['villages'])})": a["asha_id"] for a in ashas}
        with st.form("asha_login_form"):
            selected_label = st.selectbox("Select ASHA Account:", list(asha_options.keys()))
            passcode = st.text_input("ASHA Passcode:", type="password", value=os.environ.get("H5_DEV_DEFAULT_PIN", "1234"))
            submitted = st.form_submit_button("Sign In to ASHA Master Dashboard", type="primary")
            if submitted:
                chosen_asha = asha_options[selected_label]
                try:
                    auth = client.login_asha(chosen_asha, passcode)
                    st.session_state["asha_token"] = auth["access_token"]
                    st.session_state["asha_id"] = auth["user_id"]
                    st.rerun()
                except ApiClientError as exc:
                    st.error(f"Login failed: {exc}")
        return

    # Logged-in ASHA header + controls
    hdr1, hdr2, hdr3 = st.columns([3, 1, 1])
    hdr1.info(f"Signed in as **{asha_id}** (assigned-patient RBAC enforced)")
    if hdr2.button("Sync Now", use_container_width=True):
        try:
            sync_res = client.sync(asha_id, st.session_state.get("asha_last_sync"))
            st.session_state["asha_last_sync"] = sync_res["synced_at"]
            st.toast(f"Synced {len(sync_res['new_messages'])} messages.")
        except ApiClientError as exc:
            st.error(str(exc))
    if hdr3.button("Logout", use_container_width=True):
        try:
            client.logout()
        except ApiClientError:
            pass
        st.session_state.pop("asha_token", None)
        st.session_state.pop("asha_id", None)
        st.rerun()

    try:
        all_patients = client.get_patients(asha_id)
        all_inbox = client.get_inbox(asha_id)
    except ApiClientError as exc:
        st.error(f"Failed to load ASHA workspace: {exc}")
        return

    # Dashboard Overview Metrics
    total_patients = len(all_patients)
    active_convs = sum(1 for c in all_inbox if c.get("last_message_at"))
    total_unread = sum(int(c.get("unread_count", 0)) for c in all_inbox)
    urgent_count = sum(1 for c in all_inbox if c.get("priority") == "urgent" or int(c.get("urgent_messages_count", 0)) > 0)
    awaiting_human = sum(1 for c in all_inbox if c.get("requires_human_attention"))
    sync_times = [c["last_sync_at"] for c in all_inbox if c.get("last_sync_at")]
    last_sync_label = st.session_state.get("asha_last_sync") or (max(sync_times) if sync_times else "—")

    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Assigned Patients", total_patients)
    m2.metric("Active Chats", active_convs)
    m3.metric("Unread Messages", total_unread)
    m4.metric("Needs Human Review", awaiting_human)
    m5.metric("Urgent Conversations", urgent_count)
    m6.metric("Last Sync", str(last_sync_label)[:19].replace("T", " "))

    # Filters
    villages = ["All"] + sorted({p["village"] for p in all_patients if p.get("village")})
    f1, f2, f3, f4 = st.columns([1.2, 1.2, 1.5, 1])
    vil_filter = f1.selectbox("Filter by Village", villages)
    pri_filter = f2.selectbox("Filter by Priority", ["All", "urgent", "important", "normal"])
    search_q = f3.text_input("Search by Patient ID or Name", "")
    unread_only = f4.checkbox("Unread only", value=False)

    try:
        filtered_inbox = client.get_inbox(
            asha_id,
            village=vil_filter,
            priority=pri_filter,
            unread_only=unread_only,
            search=search_q,
        )
    except ApiClientError as exc:
        st.error(str(exc))
        return

    left_col, right_col = st.columns([1.15, 1.85])

    with left_col:
        st.markdown("#### Assigned Patients & Inbox")
        if not filtered_inbox:
            st.info("No matching patient conversations found.")
            return

        conv_labels = {}
        for item in filtered_inbox:
            badge = {"urgent": "[URGENT]", "important": "[IMPORTANT]", "normal": "[NORMAL]"}.get(item["priority"], "")
            unread_tag = f" | {item['unread_count']} unread" if item["unread_count"] else ""
            label = f"{badge} {item['patient_name']} ({item['patient_id']}) — {item['village']}{unread_tag}"
            conv_labels[label] = item

        selected_conv_label = st.radio(
            "Select Conversation:",
            list(conv_labels.keys()),
            key="selected_comm_conv",
        )
        selected_conv = conv_labels[selected_conv_label]

        with st.expander("Assigned Patients Table", expanded=False):
            st.dataframe(pd.DataFrame(all_patients), use_container_width=True, hide_index=True)

    with right_col:
        conv_id = selected_conv["conversation_id"]
        st.markdown(f"#### Conversation: {selected_conv['patient_name']} (`{selected_conv['patient_id']}`)")
        st.caption(
            f"Village: **{selected_conv['village']}** | "
            f"Language: **{selected_conv['preferred_language']}** | "
            f"Priority: **{selected_conv['priority'].upper()}** | "
            f"Last Sync: {selected_conv.get('last_sync_at') or '—'}"
        )

        # Explicit priority control (never overridden silently by AI)
        pcol1, pcol2, pcol3 = st.columns([2, 1, 1])
        new_pri = pcol1.selectbox(
            "Set Explicit Priority:",
            ["normal", "important", "urgent"],
            index=["normal", "important", "urgent"].index(selected_conv["priority"]),
            key=f"pri_{conv_id}",
        )
        if pcol2.button("Update Priority", use_container_width=True):
            try:
                client.update_priority(conv_id, new_pri)
                st.success(f"Priority updated to {new_pri.upper()}")
                st.rerun()
            except ApiClientError as exc:
                st.error(str(exc))

        try:
            messages = client.get_messages(conv_id)
        except ApiClientError as exc:
            st.error(str(exc))
            messages = []

        if pcol3.button("Mark All Read", use_container_width=True):
            for m in messages:
                if m["receiver_id"] == asha_id and m["delivery_status"] != "read_by_recipient":
                    try:
                        client.acknowledge_message(m["message_id"], "read_by_recipient")
                    except ApiClientError:
                        pass
            st.rerun()

        # Render conversation history
        chat_box = st.container(height=390)
        with chat_box:
            if not messages:
                st.info("No messages in this conversation yet.")
            for m in messages:
                role = m["sender_role"]
                ts = str(m["client_timestamp"])[:19].replace("T", " ")
                status_str = f"`{m['delivery_status']}` / `{m['sync_status']}`"
                integrity = "HMAC-OK" if m.get("integrity_verified") else "HMAC-FAIL"
                cites = ", ".join(m.get("cited_section_ids") or [])

                if role == "patient":
                    st.markdown(f"**Patient ({m['sender_id']})** — {ts} | Priority: `{m['priority']}`")
                    st.info(m["content"])
                elif role == "ai" or m.get("ai_generated"):
                    st.markdown(f"**H5 AI Assistant** (`ai_generated=True`, Citations: `{cites or 'None'}`) — {ts}")
                    if m.get("escalate"):
                        st.error(m["content"])
                    else:
                        st.warning(m["content"])
                else:
                    st.markdown(f"**ASHA ({m['sender_id']})** — {ts}")
                    st.success(m["content"])

                st.caption(f"Status: {status_str} | Integrity: {integrity} | ID: `{m['message_id'][:8]}...`")

        with st.form(f"reply_form_{conv_id}", clear_on_submit=True):
            reply_text = st.text_area("Reply to Patient:", height=80, placeholder="Write instructions or follow-up message...")
            rcol1, rcol2 = st.columns([1.2, 2.8])
            reply_pri = rcol1.selectbox("Message Priority", ["normal", "important", "urgent"])
            send_btn = rcol2.form_submit_button("Send ASHA Reply", type="primary", use_container_width=True)
            if send_btn:
                if not reply_text.strip():
                    st.warning("Enter a reply message first.")
                else:
                    try:
                        client.send_reply(conv_id, reply_text.strip(), priority=reply_pri)
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(str(exc))

        with st.expander("Recent Security Audit Log", expanded=False):
            try:
                logs = client.get_audit_logs(limit=25)
                if logs:
                    st.dataframe(pd.DataFrame(logs), use_container_width=True, hide_index=True)
            except ApiClientError as exc:
                st.caption(str(exc))


def main():
    st.set_page_config(
        page_title="H5 Frontline Health-Worker Companion",
        layout="wide",
    )
    st.title("H5 — Frontline Health-Worker Companion")
    render_sidebar()

    tab_qa, tab_vis, tab_comm = st.tabs([
        "Protocol Q&A",
        "Daily Visit List",
        "Patient Communication Dashboard",
    ])
    with tab_qa:
        pipeline = load_pipeline()
        render_qa_tab(pipeline)
    with tab_vis:
        render_visit_list_tab()
    with tab_comm:
        render_communication_tab()


if __name__ == "__main__":
    main()
