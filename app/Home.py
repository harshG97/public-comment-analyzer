"""Home page of the demo: what the tool does, how it works, and the dockets that can be read."""
import streamlit as st

import viewer

st.set_page_config(page_title="Public Comment Analyzer", layout="wide")

st.title("Public Comment Analyzer")
st.markdown(
    "When a U.S. federal agency proposes a rule, anyone can comment on it, and the agency must consider every comment "
    "before the rule is final. Some rules draw tens of thousands. This tool reads every comment (or a fair sample of a "
    "very large docket) and writes a summary for the public: what people argued, how many made each argument, and, once "
    "the final rule is out, what the agency accepted and what it did not. Every statement cites the arguments behind it, "
    "and every number is counted from the comments, never written by the model.")

with st.expander("How it works"):
    st.markdown(
        "1. **Read.** Two Claude models (Haiku and Sonnet) read each comment separately and list the claims in it, each "
        "tied to the sentences it rests on, so every quote is the commenter's own words.\n"
        "2. **Group.** Claims are grouped into *points* (one specific thing said) and *arguments* (one position).\n"
        "3. **Match the agency's answers.** For a finished rule, the points the agency says commenters made are found "
        "in the final rule and matched to the comments' points.\n"
        "4. **Write.** A model writes the summary, citing an argument or point for every statement. Code checks each "
        "statement, removes any that cite nothing or state a number the sources lack, and adds every count.\n\n"
        "A docket too large to read in full is sampled: every organisation's letter and every long comment is read, "
        "and a random 1,000 of the short ones. Counts that rest on the sample are shown as estimates with a range.")

st.subheader("Read a report")
entries = viewer.manifest()
if not entries:
    st.info("No reports in app/data yet. Run `python scripts/export_demo.py` first.")
for row in range(0, len(entries), 2):
    columns = st.columns(2)
    for column, entry in zip(columns, entries[row:row + 2]):
        with column.container(border=True):
            st.markdown(f"**{viewer.safe(entry['title'])}**")
            st.caption(f"{entry['docket_id']} · {entry['comments']} comments · "
                       + ("sampled" if entry["sampled"] else "every comment read")
                       + (" · final rule published" if entry["finished"] else ""))
            if entry["sentiment"]:
                st.markdown(f"Overall: **{entry['sentiment']}** ({viewer.safe(entry['stance_counts'])})")
            if st.button("Open the report", key=f"open-{entry['docket_id']}"):
                st.session_state["open_docket"] = entry["docket_id"]
                st.switch_page("pages/1_Reports.py")

st.divider()
st.caption("Built with Claude Haiku 5.5 and Sonnet 5.5. Comments and rules from Regulations.gov via the Mirrulations "
           "mirror. How well it works, and what it cost, is on the last page.")
