import pytest

pytest.importorskip("sklearn")

from pca.evaluation import full_sample  # noqa: E402


def test_claims_match_on_wording_and_stance_and_samples_estimate_support():
    texts = ["keep the sixty day grace period for students", "keep the sixty day grace period for all students",
             "keep the sixty day grace period for students", "fees are too high for students",
             "fees are too high for students"]
    stances = ["oppose", "oppose", "support", "oppose", "oppose"]
    comment_of = [0, 1, 2, 3, 4]
    matrix = full_sample.match_matrix(texts, comment_of, 5, threshold=0.5, stances=stances)
    assert list(full_sample.support(matrix)) == [2, 2, 1, 2, 2]   # the support claim matches no oppose claim
    hit, estimate = full_sample.coverage(matrix, {0: 2.5}, 5)       # a sample of comment 0, standing for 2.5
    assert list(hit) == [True, True, False, False, False]
    assert estimate[1] == 2.5


def test_stance_shares_weight_comments_by_main_stance():
    claims = [{"comment_id": "a", "stance": "oppose"}, {"comment_id": "a", "stance": "oppose"},
              {"comment_id": "a", "stance": "support"}, {"comment_id": "b", "stance": "support"}]
    assert full_sample.stance_shares(claims) == {"oppose": 0.5, "support": 0.5}
    assert full_sample.stance_shares(claims, {"a": 3.0, "b": 1.0}.get) == {"oppose": 0.75, "support": 0.25}
