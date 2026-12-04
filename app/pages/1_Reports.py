"""The report viewer: one docket's summary, the agency's answers, every argument, and how the docket was read."""
import streamlit as st

import viewer

st.set_page_config(page_title="Reports · Public Comment Analyzer", layout="wide")

entries = viewer.manifest()
if not entries:
    st.info("No reports in app/data yet. Run `python scripts/export_demo.py` first.")
    st.stop()
by_id = {e["docket_id"]: e for e in entries}

# ---- sidebar: which docket and which version ----
ids = list(by_id)
# the picker is bound to session state; the Home page's "Open the report" passes its choice as "open_docket"
if st.session_state.get("open_docket") in ids:
    st.session_state["docket"] = st.session_state.pop("open_docket")
if st.session_state.get("docket") not in ids:
    st.session_state["docket"] = ids[0]
docket_id = st.sidebar.selectbox("Docket", ids, key="docket")
entry = by_id[docket_id]
version = "finished"
if entry["finished"] and entry["has_open"]:
    picked = st.sidebar.radio("Version", ["Final rule published", "As if the rule were still open"],
                              help="The open version leaves out the agency's answers and covers only what was widely said.")
    version = "finished" if picked.startswith("Final") else "open"
elif not entry["finished"]:
    version = "open"
st.sidebar.markdown(
    "**How to read a report.** After each statement come the number of comments behind it and its sources: "
    "A3 is argument 3, A3.2 its second point. Counts marked *about* are estimates from a sample, with a likely range.")

name = "report_selective.md" if version == "finished" else "report_selective_open.md"
report = viewer.read(docket_id, name) or viewer.read(docket_id, "report_selective_open.md") or ""
title, body = viewer.split_title(report)
summary, agency_part = viewer.split_agency(body)
opening, summary = viewer.split_intro(summary)

st.header(viewer.safe(title))
st.caption(f"{docket_id} · {entry['comments']} comments · "
           + ("sampled" if entry["sampled"] else "every comment read") + " · "
           + ("final rule published" if version == "finished" else "as if the rule were still open"))

names = ["Summary"] + (["What the agency answered"] if agency_part else []) + ["All arguments", "How it was read"]
tabs = dict(zip(names, st.tabs(names)))

with tabs["Summary"]:
    st.caption("After each statement: the number of comments behind it, and its sources (A3 is argument 3, A3.2 its "
               "second point). Every argument is in the All arguments tab; how the docket was read is in the last tab.")
    st.markdown(viewer.safe(summary))

if agency_part:
    with tabs["What the agency answered"]:
        st.markdown(viewer.safe(agency_part))
        detail = viewer.read(docket_id, "report_agency.md")
        if detail:
            st.subheader("Every matched answer")
            st.caption("For each point found in the comments: the agency's account of it and its reply, quoted from "
                       "the final rule. A model matched them, so a match can be wrong.")
            asked = st.text_input("Search the answers", key=f"agency-search-{docket_id}")
            found = viewer.find(viewer.blocks(detail), asked)
            number = st.number_input(f"Page (of {viewer.pages(found, 10)})", 1, viewer.pages(found, 10), 1,
                                     key=f"agency-page-{docket_id}-{asked}")
            for block in viewer.page(found, number, 10):
                with st.container(border=True):
                    st.markdown(viewer.safe(viewer.trim(block.text, asked).replace("## ", "#### ", 1)))

with tabs["All arguments"]:
    every = viewer.blocks(viewer.read(docket_id, "report_arguments.md") or "")
    left, right = st.columns([3, 1])
    query = left.text_input("Search the arguments", placeholder="for example: grace period")
    stance = right.selectbox("Stance", ["", "oppose", "support", "modify", "unclear"],
                             format_func=lambda s: s or "any")
    found = viewer.find(every, query, stance)
    st.caption(f"{len(found)} of {len(every)} shown, most widely made first. Each has who made it, its points with "
               "the number of comments behind each, and a quote taken word for word from a comment.")
    number = st.number_input(f"Page (of {viewer.pages(found)})", 1, viewer.pages(found), 1,
                             key=f"arguments-page-{docket_id}-{version}-{query}-{stance}")
    for block in viewer.page(found, number):
        with st.container(border=True):
            st.markdown(viewer.safe(viewer.trim(block.text, query).replace("## ", "#### ", 1)))

with tabs["How it was read"]:
    st.markdown(viewer.safe(opening))
    st.subheader("Which comments were read")
    if entry["sampled"]:
        st.markdown(viewer.safe(entry["read"]) + ".")
        st.markdown(
            "Reading every comment of this docket would have cost far more than the rest of the run, so it was "
            "sampled. Form letters were grouped and one copy of each read; every comment with an attachment and every "
            "long comment was read; and a random sample of the short comments, each standing for its share of the "
            "rest. A count that rests on the sample is shown as *about N*, with a range that should hold the true "
            "number about 90 times in 100, or only as a size (*a few dozen*) when too few sampled comments stand "
            "behind it for a range to mean much.")
    else:
        st.markdown("Every comment was read, by both readers. Counts are exact.")
    st.markdown(
        "Comments that could not be read (for example scanned PDFs with no text) are counted in the table above. "
        "Each comment is read up to 160,000 characters, with the commenter's own letter before any exhibits.")
