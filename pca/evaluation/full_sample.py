"""Measures for checking samples against a docket part that was read in full (scripts/check_sampling_full.py).

Two measures, neither of which uses embeddings, so they favour none of the embedding models being compared:

- Stance shares: each comment's main stance is the most common stance among its claims. A sample's shares are
  weighted by how many comments each sampled comment stands for, and compared with the true shares.
- Near-matching claims, a free stand-in for points. Two claims match when the cosine of their TF-IDF vectors
  (words and word pairs, common English words left out) is at least a threshold and they take the same stance, since
  wording alone cannot tell "keep the 60-day grace period" from "shorten it" apart. A claim's support is the number
  of comments with a matching claim, its own included: about how many commenters made that point. A sample covers
  a claim when it holds a comment with a matching claim, and estimates its support from the weights of those
  comments. Rare claims, made by a few dozen of 16,000 commenters, are where random samples miss most.
"""
from __future__ import annotations

from collections import Counter


def stance_shares(claims: list[dict], weight=lambda comment_id: 1.0) -> dict[str, float]:
    by_comment: dict[str, Counter] = {}
    for claim in claims:
        by_comment.setdefault(claim["comment_id"], Counter())[claim["stance"]] += 1
    shares = Counter()
    for comment_id, votes in by_comment.items():
        shares[votes.most_common(1)[0][0]] += weight(comment_id)
    total = sum(shares.values()) or 1
    return {stance: n / total for stance, n in shares.items()}


def match_matrix(texts: list[str], comment_of: list[int], comments: int, threshold: float = 0.5,
                 stances: list[str] | None = None, chunk: int = 500):
    """Sparse claims x comments matrix, 1 where the comment has a claim matching the claim (its own comment always).
    stances: one per claim; claims of different stances never match."""
    import numpy as np
    from scipy import sparse
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectors = TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2), min_df=2,
                              dtype=np.float32).fit_transform(texts).tocsr()
    columns = np.asarray(comment_of)
    side = None
    if stances is not None:
        names = {s: i for i, s in enumerate(sorted(set(stances)))}
        side = np.asarray([names[s] for s in stances])
    rows_all, cols_all = [np.arange(len(texts))], [columns]
    transposed = vectors.T.tocsc()
    for start in range(0, len(texts), chunk):
        similar = (vectors[start:start + chunk] @ transposed).tocoo()
        keep = similar.data >= threshold
        if side is not None:
            keep &= side[similar.row + start] == side[similar.col]
        rows_all.append(similar.row[keep] + start)
        cols_all.append(columns[similar.col[keep]])
    rows, cols = np.concatenate(rows_all), np.concatenate(cols_all)
    matrix = sparse.csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)), shape=(len(texts), comments))
    matrix.data[:] = 1.0  # a comment with several matching claims counts once
    return matrix


def support(matrix):
    """For each claim, the number of comments with a matching claim."""
    import numpy as np
    return np.asarray(matrix.getnnz(axis=1))


def coverage(matrix, weights_by_index: dict[int, float], comments: int):
    """For each claim: whether the sample covers it, and the sample's estimate of its support."""
    import numpy as np
    w = np.zeros(comments, dtype=np.float32)
    for i, weight in weights_by_index.items():
        w[i] = weight
    estimate = matrix @ w
    present = matrix @ (w > 0).astype(np.float32)
    return present > 0, estimate
