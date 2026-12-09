import pytest

from eval.metrics import bootstrap_ci, hit_and_rank, lenient_hit, mcnemar_exact, paired_gap


def hits(*pages, text=""):
    return [{"page": p, "text": text} for p in pages]


def test_hit_and_rank_on_toy_examples():
    assert hit_and_rank(hits(23, 7, 9), [23]) == (1, 1.0)
    assert hit_and_rank(hits(7, 9, 23), [23]) == (1, pytest.approx(1 / 3))
    assert hit_and_rank(hits(7, 9), [23]) == (0, 0.0)
    assert hit_and_rank(hits(7, 21, 23), [21, 23]) == (1, 0.5)  # first gold page counts


def test_mrr_and_hit_rate_over_a_toy_set():
    results = [
        hit_and_rank(hits(1, 2), [1]),
        hit_and_rank(hits(2, 1), [1]),
        hit_and_rank(hits(2, 3), [1]),
    ]
    assert sum(h for h, _ in results) / 3 == pytest.approx(2 / 3)
    assert sum(r for _, r in results) / 3 == pytest.approx(0.5)


def test_lenient_hit_counts_the_answer_on_another_page():
    retrieved = [{"page": 7, "text": "record earnings of $16.2\nbillion"}]
    assert lenient_hit(retrieved, [23], ["16,240", "16.2 billion"]) == 1
    assert lenient_hit(retrieved, [23], ["2,171,582"]) == 0
    assert lenient_hit(retrieved, [23], None) == 0  # no strings: strict only


def test_bootstrap_ci_brackets_the_mean_and_is_degenerate_when_constant():
    lo, hi = bootstrap_ci([0, 1] * 10)
    assert lo < 0.5 < hi
    assert bootstrap_ci([1] * 10) == (1.0, 1.0)


def test_label_and_figure_check_needs_them_in_the_same_block():
    from eval.check_gold import label_figure_gap

    blocks = ["Net income $ 729 $ 549", "Total revenue 1,729"]
    assert label_figure_gap(blocks, ["Net income"], ["729"]) == 13
    assert label_figure_gap(["Net income $ 5", "Revenue 729"], ["Net income"], ["729"]) is None
    assert label_figure_gap(["Total revenue 1,729"], ["Total revenue"], ["729"]) is None
    assert label_figure_gap(["CET1 ratio was 13.2%, down"], ["CET1 ratio"], ["13.2%"]) == 15
    # A footnote marker after a year must not hide a phrase figure.
    assert (
        label_figure_gap(
            ["NZBA ... net-zero emissions by 20503."], ["NZBA"], ["net-zero emissions by 2050"]
        )
        is not None
    )


@pytest.mark.parametrize(
    ("only_a", "only_b", "p"),
    [
        (4, 0, 2 / 16),  # the 12 hand-checked questions: 4 to 0
        (8, 2, 2 * 56 / 1024),  # all 30: 8 to 2, tail = 1 + 10 + 45
        (0, 4, 2 / 16),  # the test is two-sided: swapping sides gives the same p
        (10, 0, 2 / 1024),
        (5, 5, 1.0),  # doubled tail would exceed 1, so it is capped
        (0, 0, 1.0),
    ],
)
def test_mcnemar_exact_matches_the_binomial_tail(only_a, only_b, p):
    a = [1] * only_a + [0] * only_b + [1, 0]
    b = [0] * only_a + [1] * only_b + [1, 0]  # the last two pairs agree
    res = mcnemar_exact(a, b)
    assert (res["only_a"], res["only_b"], res["both"], res["neither"]) == (only_a, only_b, 1, 1)
    assert res["p_value"] == pytest.approx(p)


def test_mcnemar_ignores_questions_where_both_setups_agree():
    a = [1, 1, 1, 0, 0, 0] + [1] * 20 + [0] * 20
    b = [0, 0, 0, 1, 0, 0] + [1] * 20 + [0] * 20
    assert mcnemar_exact(a, b)["p_value"] == mcnemar_exact(a[:6], b[:6])["p_value"]


def test_paired_gap_on_the_hand_checked_pattern():
    # 4 questions only the headline found, 3 both found, 5 neither: the real 12.
    a = [1] * 4 + [1] * 3 + [0] * 5
    b = [0] * 4 + [1] * 3 + [0] * 5
    res = paired_gap(a, b)
    assert res["n"] == 12 and res["gap"] == pytest.approx(1 / 3)
    assert (res["only_model"], res["only_baseline"]) == (4, 0)
    assert (res["both"], res["neither"]) == (3, 5)
    assert res["p_value"] == pytest.approx(0.125)
    assert res["ci_low"] <= res["gap"] <= res["ci_high"]


def test_paired_gap_with_identical_setups_is_zero_with_no_interval():
    res = paired_gap([1, 0, 1, 0], [1, 0, 1, 0])
    assert res["gap"] == 0 and (res["ci_low"], res["ci_high"]) == (0.0, 0.0)
    assert res["p_value"] == 1.0


def test_paired_gap_is_seeded_and_refuses_mismatched_lengths():
    a, b = [1, 1, 0, 1, 0, 0, 1, 0], [0, 1, 0, 0, 0, 1, 0, 0]
    assert paired_gap(a, b) == paired_gap(a, b)
    with pytest.raises(ValueError):
        paired_gap([1, 0], [1])
