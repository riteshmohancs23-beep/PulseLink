import streamlit as st
import requests
import pandas as pd

SERVER = "http://localhost:8000"

st.set_page_config(page_title="RescueMesh Dashboard", layout="wide")

st.title("🚨 RescueMesh Command Center")

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "Mesh Network",
    "Messages",
    "SOS Map Data",
    "Resources",
    "AI Tools",
    "Demo Controls"
])

# ─────────────────────────────
# Mesh Network
# ─────────────────────────────
with tab1:

    st.header("Mesh Network Status")

    try:
        res = requests.get(f"{SERVER}/mesh/status").json()

        st.metric("Connected Devices", res["connected_count"])

        df = pd.DataFrame(res["nodes"])
        st.dataframe(df)

    except:
        st.error("Server not reachable")

# ─────────────────────────────
# Messages
# ─────────────────────────────
with tab2:

    st.header("Live Message Feed")

    if st.button("Refresh Messages"):

        msgs = requests.get(f"{SERVER}/messages").json()

        df = pd.DataFrame(msgs)

        st.dataframe(df)

# ─────────────────────────────
# SOS Messages
# ─────────────────────────────
with tab3:

    st.header("SOS Alerts")

    sos = requests.get(f"{SERVER}/messages/sos").json()

    df = pd.DataFrame(sos)

    st.dataframe(df)

# ─────────────────────────────
# Resources
# ─────────────────────────────
with tab4:

    st.header("Resource Board")

    resources = requests.get(f"{SERVER}/resources").json()

    st.subheader("Available Resources")

    df = pd.DataFrame(resources)

    st.dataframe(df)

    st.subheader("Post Resource")

    have = st.text_input("Have")
    need = st.text_input("Need")
    sender = st.text_input("Sender ID")

    if st.button("Post Resource"):

        payload = {
            "have": have,
            "need": need,
            "sender": sender,
            "sender_name": sender
        }

        r = requests.post(f"{SERVER}/resources", json=payload)

        st.success("Resource posted")

# ─────────────────────────────
# AI Tools
# ─────────────────────────────
with tab5:

    st.header("AI Assistance")

    st.subheader("Resource Matching")

    if st.button("Run AI Matching"):

        res = requests.get(f"{SERVER}/ai/match").json()

        st.success(res["result"])

    st.subheader("Medical Triage")

    symptoms = st.text_area("Enter symptoms")

    if st.button("Run Triage"):

        res = requests.post(
            f"{SERVER}/ai/triage",
            json={"symptoms": symptoms}
        ).json()

        st.info(res["advice"])

    st.subheader("Translate Message")

    text = st.text_input("Text")
    lang = st.selectbox("Target Language",
        ["English", "Hindi", "Kannada", "Tamil", "Malayalam"]
    )

    if st.button("Translate"):

        res = requests.post(
            f"{SERVER}/ai/translate",
            json={"text": text, "target_lang": lang}
        ).json()

        st.success(res["translated"])

    st.subheader("Situation Summary")

    if st.button("Generate Situation Brief"):

        res = requests.get(f"{SERVER}/ai/situation").json()

        st.write(res["brief"])

# ─────────────────────────────
# Demo Controls
# ─────────────────────────────
with tab6:

    st.header("Demo Controls")

    if st.button("Run Wayanad Simulation"):

        r = requests.post(f"{SERVER}/demo/simulate-wayanad")

        st.success("Simulation Loaded")

    if st.button("Clear All Data"):

        r = requests.delete(f"{SERVER}/admin/clear")

        st.warning("Database Cleared")

    st.subheader("Authority Broadcast")

    msg = st.text_area("Alert Message")

    if st.button("Send Alert"):

        requests.post(
            f"{SERVER}/broadcast/authority",
            json={"content": msg}
        )

        st.success("Authority alert sent")