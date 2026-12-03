"""Shared data records. Every step reads and writes these."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Stance = Literal["support", "oppose", "modify", "unclear"]
CommenterGroup = Literal[
    "individual", "industry", "advocacy", "expert", "government", "law_firm", "labor", "other"
]


class Sentence(BaseModel):
    """One citable unit of a document. start and end index the document text."""

    idx: int
    start: int
    end: int
    text: str


class Segment(BaseModel):
    """Where one source (the typed comment or an attachment) sits in a comment's text."""

    kind: Literal["typed", "attachment"]
    name: str
    start: int
    end: int


class AttachmentInfo(BaseModel):
    name: str
    title: Optional[str] = None
    chars: int = 0
    status: Literal["extracted", "no_text", "empty"] = "extracted"


class Comment(BaseModel):
    comment_id: str
    docket_id: str
    title: Optional[str] = None
    organization: Optional[str] = None
    comment_on: Optional[str] = None
    text: str
    sentences: list[Sentence] = Field(default_factory=list)
    segments: list[Segment] = Field(default_factory=list)
    attachments: list[AttachmentInfo] = Field(default_factory=list)
    full_chars: int = 0  # length before the token cap was applied
    truncated: bool = False
    # Labels joined from DOCKET during evaluation. Absent in live runs.
    cluster_uid: Optional[str] = None
    commenter_group: Optional[CommenterGroup] = None
    commenter_type_raw: Optional[str] = None
    is_form_letter: Optional[bool] = None

    def sentence(self, idx: int) -> Sentence:
        sentence = self.sentences[idx - 1]
        if sentence.idx != idx:
            raise KeyError(f"{self.comment_id} has no sentence {idx}")
        return sentence

    def quote(self, sentence_ids: list[int]) -> str:
        """Rebuild a quote from sentence numbers. Verbatim by construction."""
        return " ".join(self.sentence(i).text for i in sorted(set(sentence_ids)))

    def has_sentences(self, sentence_ids: list[int]) -> bool:
        return bool(sentence_ids) and all(1 <= i <= len(self.sentences) for i in sentence_ids)


class Provision(BaseModel):
    provision_id: str
    number: int
    section: str = ""
    kind: str = ""
    summary: str = ""
    text: str = ""


class RuleDocument(BaseModel):
    document_id: str
    docket_id: str
    doc_type: Literal["Proposed Rule", "Rule"]
    subtype: Optional[str] = None
    title: Optional[str] = None
    posted_date: Optional[str] = None
    text: str = ""
    sentences: list[Sentence] = Field(default_factory=list)


class Docket(BaseModel):
    docket_id: str
    agency: str
    title: Optional[str] = None
    comments: list[Comment] = Field(default_factory=list)
    proposed_rules: list[RuleDocument] = Field(default_factory=list)
    final_rules: list[RuleDocument] = Field(default_factory=list)
    provisions: list[Provision] = Field(default_factory=list)
    unreadable_comments: list[str] = Field(default_factory=list)

    def comment(self, comment_id: str) -> Comment:
        for comment in self.comments:
            if comment.comment_id == comment_id:
                return comment
        raise KeyError(comment_id)


class ReferenceClaim(BaseModel):
    """A claim used only for scoring: from DOCKET, or from the agency's final rule."""

    claim_id: str
    docket_id: str
    source: Literal["docket", "agency"]
    text: str
    cluster_uid: Optional[str] = None
    provision_ids: list[str] = Field(default_factory=list)
    # Agency items only. text is the agency's own wording, rebuilt from sentence_ids.
    document_id: Optional[str] = None
    sentence_ids: list[int] = Field(default_factory=list)
    response_sentence_ids: list[int] = Field(default_factory=list)
    summary: Optional[str] = None       # one-line restatement, used to help matching
    commenters: Optional[str] = None    # who raised it, as the agency names them
    origin: Optional[Literal["public", "peer_review", "government", "unclear"]] = None
    disposition: Optional[Literal["accepted", "partly_accepted", "rejected", "noted", "unclear"]] = None


class Claim(BaseModel):
    """A claim extracted by a reader."""

    claim_id: str
    comment_id: str
    docket_id: str
    text: str
    stance: Stance
    sentence_ids: list[int]
    provision_ids: list[str] = Field(default_factory=list)
    reader_model: str = ""
    found_by: list[str] = Field(default_factory=list)  # every reader that found this claim
    # set by the verifier: verified (supported), partial (right but mis-cited, or overstated),
    # rejected (unsupported), unverified (no verdict)
    status: Literal["extracted", "verified", "partial", "rejected", "unverified"] = "extracted"


class Verdict(BaseModel):
    """What the verifier said about one claim.

    supported: the cited sentences say it. citation: the claim is right but an
    essential part is in a sentence it does not cite. overstated: the claim
    reports something the commenter did not say. unsupported: the commenter
    does not make this point.
    """

    claim_id: str
    label: Literal["supported", "citation", "overstated", "unsupported"]
    stance: Stance | None = None  # the verifier's own reading, made without seeing the reader's
    reason: str = ""


class Campaign(BaseModel):
    campaign_id: str
    docket_id: str
    template_comment_id: str
    member_ids: list[str]
    label: str = ""

    @property
    def size(self) -> int:
        return len(self.member_ids)


class Point(BaseModel):
    """One specific thing commenters say, with the claims that say it. Points are grouped into arguments."""

    title: str
    text: str
    claim_ids: list[str]
    comment_ids: list[str] = Field(default_factory=list)
    topic: str = ""   # the topic pile it was found in, for dockets large enough to be split
    weight: Optional[float] = None   # comments it stands for in a sampled docket; None: len(comment_ids)
    estimated: bool = False          # weight includes sampled comments, so it is an estimate
    spread: Optional[float] = None   # standard error of that estimate (sampling.Weights.spread)


class Argument(BaseModel):
    """One position or request taken in a docket, with the points made for it and every claim behind them."""

    argument_id: str
    docket_id: str
    provision_id: str                      # the provision most of its claims are tied to, or "general"
    text: str                              # one sentence stating the argument
    stance: Stance
    claim_ids: list[str]
    title: str = ""
    points: list[Point] = Field(default_factory=list)           # the specific points made for it, most widely made first
    topic: str = ""                        # its topic, when all its points come from one; "" otherwise
    comment_ids: list[str] = Field(default_factory=list)       # distinct comments that make it
    counts_by_group: dict[str, int] = Field(default_factory=dict)   # comments by commenter group
    stance_counts: dict[str, int] = Field(default_factory=dict)     # its claims' stances, as the readers saw them
    unclustered: bool = False              # a single claim that fitted no listed argument
    weight: Optional[float] = None         # comments it stands for in a sampled docket; None: len(comment_ids)
    estimated: bool = False                # weight includes sampled comments, so it is an estimate
    spread: Optional[float] = None         # standard error of that estimate (sampling.Weights.spread)


class RunEvent(BaseModel):
    run_id: str
    step: str
    type: Literal["started", "finished", "retried", "rejected", "failed", "cost", "note"]
    payload: dict = Field(default_factory=dict)
    timestamp: float = 0.0
    cost_usd: float = 0.0
