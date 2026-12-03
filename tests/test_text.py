import pytest

from pca.text import (
    MAX_SENTENCE_CHARS,
    cap_sentences,
    clean_extracted_text,
    clean_federal_register_html,
    clean_typed_comment,
    sentence_spans,
    split_sentences,
    unwrap_lines,
)

SAMPLES = [
    "",
    "One sentence only.",
    "First point. Second point! Third point? Fourth.",
    "The rule cites 5 U.S.C. 552a(c)(3) and 14 C.F.R. Part 39. It applies to Inc. and Corp. filers.",
    "See Fed. Reg. No. 5 at p. 12. J. Smith of the U.S. Dept. of Labor disagreed. So do we.",
    "1. The deadline is too short. 2. Costs are understated.\n\nA new paragraph follows here. It has two sentences.",
    "No terminal punctuation at all",
    "word " * 400,
    "Short. A. B. Ok then, this is the real sentence that follows the fragments.",
    "He said \"stop.\" Then he left. (See below.) [Emphasis added.] Done now.",
]


@pytest.mark.parametrize("text", SAMPLES)
def test_spans_tile_the_text(text):
    spans = sentence_spans(text)
    assert "".join(text[a:b] for a, b in spans) == text
    assert all(a < b for a, b in spans)
    assert all(b - a <= MAX_SENTENCE_CHARS for a, b in spans)


def test_abbreviations_do_not_split():
    text = "The rule cites 5 U.S.C. 552a and 14 C.F.R. Part 39. It applies broadly."
    sentences = split_sentences(text)
    assert [s.text for s in sentences] == [
        "The rule cites 5 U.S.C. 552a and 14 C.F.R. Part 39.",
        "It applies broadly.",
    ]


def test_initials_and_numbers():
    sentences = split_sentences("J. Smith filed comment No. 12 on Jan. 5. The agency replied.")
    assert len(sentences) == 2


def test_paragraphs_always_split_and_numbering_starts_at_one():
    sentences = split_sentences("A heading without a period\n\nThe body starts here. It continues for a while.")
    assert [s.idx for s in sentences] == [1, 2, 3]
    assert sentences[0].text == "A heading without a period"


def test_tiny_fragments_are_merged():
    sentences = split_sentences("Yes. We agree with the proposal as written by the agency.")
    assert len(sentences) == 1


def test_unwrap_lines_handles_indented_paragraphs():
    raw = "    The FAA gave the public the \nopportunity to comment.\n    UAL stated that \nit disagreed.\n\nHeading\n\n    Body."
    assert unwrap_lines(raw) == (
        "The FAA gave the public the opportunity to comment.\n\nUAL stated that it disagreed.\n\nHeading\n\nBody."
    )


def test_federal_register_html_cleaning():
    raw = (
        "<html>\n<head>\n<title>Federal Register</title>\n</head>\n<body><pre>[Pages 1-2]\n"
        "From the <a href=\"http://www.gpo.gov\">www.gpo.gov</a>\n\n"
        "    UAL added that it is not aware of an FAA risk\n\n[[Page 67838]]\n\n"
        "analysis of a failure. Costs are &lt; 5 percent.\n    <bullet> The NPRM gave no data.\n</pre></body></html>"
    )
    text = clean_federal_register_html(raw)
    assert "Federal Register</title>" not in text and "<a href" not in text
    assert "an FAA risk analysis of a failure." in text
    assert "Costs are < 5 percent." in text
    assert "* The NPRM gave no data." in text
    assert "[[Page" not in text


def test_typed_comment_cleaning():
    assert clean_typed_comment("See attached file(s)") == "See attached file(s)"
    assert clean_typed_comment("Line one<br/>Line two &amp; more") == "Line one Line two & more"
    assert clean_typed_comment(None) == ""


def test_extracted_text_cleaning_removes_control_characters():
    assert clean_extracted_text("Page one text \nwraps here.\x0cPage two.") == "Page one text wraps here.\n\nPage two."


def test_cap_keeps_whole_sentences():
    text = "Alpha sentence number one. Beta sentence number two. Gamma sentence number three."
    sentences = split_sentences(text)
    kept = cap_sentences(sentences, max_tokens=14)  # 56 characters
    assert [s.idx for s in kept] == [1, 2]
    assert cap_sentences(sentences, max_tokens=1) == sentences[:1]
    assert cap_sentences(sentences, None) == sentences


def test_table_cells_are_folded_into_larger_units():
    text = "\n\n".join(["12.5", "N/A", "3"] * 40) + "\n\nA real sentence closes the table here."
    spans = sentence_spans(text)
    assert "".join(text[a:b] for a, b in spans) == text
    assert len(spans) < 45
    assert "\n" not in split_sentences(text)[0].text
