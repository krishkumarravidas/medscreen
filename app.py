import os
import streamlit as st
from ai_agents.orchestrator import run_screening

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
    if os.path.exists("last_crop.jpg"):
        os.remove("last_crop.jpg")       # never show the crop from a previous scan
    with st.spinner("Agents are screening the strip..."):
        out = run_screening("incoming.jpg", alerts)

    label = out["verdict"]
    if label == "SUSPICIOUS":
        st.error(label)
    elif label == "NO FLAGS FOUND":
        st.success(label)
    else:
        st.warning(label)

    for r in out["reasons"]:
        st.write("- " + r)
    if out["explanation"] not in out["reasons"]:     # a stopped scan has no separate explanation
        st.write(out["explanation"])

    if out["doc_hits"]:
        st.subheader("Official CDSCO alert rows that match this batch")
        for h in out["doc_hits"]:
            st.write(f"- {h['row']}  \n  *{h['document']}* (published {h['published']}, page {h['page']}) "
                     f"[open PDF]({h['url']})")
    if out["doc_leads"]:
        st.subheader("Same batch code in CDSCO alerts, but for a different medicine (not used in the verdict)")
        for h in out["doc_leads"]:
            st.write(f"- {h['row'][:200]}  \n  *{h['document']}*, page {h['page']}")
    if out["related_alerts"]:
        with st.expander(f"CDSCO alerts for similar medicines - same ingredient, other brands or batches ({len(out['related_alerts'])})"):
            st.caption("These are other products or batches. They do not mean this strip is affected.")
            for r in out["related_alerts"]:
                st.write(f"- [{r['published']}] {r['row']}")

    if out["research_leads"]:
        st.subheader("Official web results to check (not used in the verdict)")
        for line in out["research_leads"]:
            st.write("- " + line)

    if out["state"]["status"] and os.path.exists("last_crop.jpg"):   # only if THIS scan ran OCR
        st.image("last_crop.jpg", caption="Area the app cropped and read", width=400)
        st.write(out["state"])
    else:
        st.info("The strip was not read, because the photo check stopped the scan first.")
    with st.expander("What the agents did"):
        for line in out["trace"]:
            st.text(line)
    st.caption("Preliminary screening only. It cannot confirm a medicine is genuine.")