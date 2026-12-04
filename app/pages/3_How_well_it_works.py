"""How well the pipeline works: the measurements from RESULTS.md, with their limits."""
import streamlit as st

import viewer

st.set_page_config(page_title="How well it works · Public Comment Analyzer", layout="wide")
st.title("How well it works")
st.markdown(
    "Measured against what the agencies themselves said commenters raised, in the response-to-comments sections of "
    "their final rules. Seventeen dockets were held out for this and never used in development. These are plain counts "
    "on a small set, not claims of statistical significance. The full write-up is RESULTS.md in the repository.")
results = viewer.DATA / "results.md"
if results.exists():
    st.markdown(viewer.safe(results.read_text(encoding="utf-8")))
else:
    st.info("Run `python scripts/export_demo.py` to copy the results here.")
