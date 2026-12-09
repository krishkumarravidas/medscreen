import os
import streamlit as st
from agent import run_agent

st.title("Medicine Strip Screening (preliminary)")

use_test = st.checkbox("Use synthetic TEST alert list (demo only)")
mode = st.radio("Input", ["Live camera", "Upload photo"], horizontal=True)
if mode == "Live camera":
    photo = st.camera_input("Photograph the stamped batch / expiry area")
else:
    photo = st.file_uploader("Upload a strip photo", type=["jpg", "jpeg", "png"])

if photo is not None:
    with open("incoming.jpg", "wb") as f:
        f.write(photo.getbuffer())
    st.image("incoming.jpg", width=400)

    alerts = "data/alerts_test.csv" if use_test else "data/alerts.csv"
    with st.spinner("Agent is screening the strip..."):
        out = run_agent("incoming.jpg", alerts)

    label = out["verdict"]
    if label == "SUSPICIOUS":
        st.error(label)
    elif label == "NO FLAGS FOUND":
        st.success(label)
    else:
        st.warning(label)

    for r in out["reasons"]:
        st.write("- " + r)
    st.write(out["explanation"])

    if os.path.exists("last_crop.jpg"):
        st.image("last_crop.jpg", caption="Area the app cropped and read", width=400)
    s = out["state"]
    st.write({"drug": s.get("drug"), "batch": s.get("batch"), "expiry": s.get("expiry")})
    with st.expander("What the agent did"):
        for line in out["trace"]:
            st.text(line)
    st.caption("Preliminary screening only. It cannot confirm a medicine is genuine.")