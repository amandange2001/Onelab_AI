"""
Test Suite — Payment Reconciliation System
==========================================
Validates: matching logic, all 4 planted edge cases.
Run with: python -m pytest tests/test_reconciliation.py -v
"""

import pytest
import pandas as pd
from reconciler import generate_data, reconcile, detect_issues


# ─────────────────────────────────────────────
# FIXTURES
# ─────────────────────────────────────────────

@pytest.fixture(scope="module")
def pipeline():
    """Run the full pipeline once and share results across tests."""
    transactions, settlements = generate_data()
    results = reconcile(transactions, settlements)
    issues  = detect_issues(results)
    return transactions, settlements, results, issues


# ─────────────────────────────────────────────
# BASIC SANITY CHECKS
# ─────────────────────────────────────────────

class TestDataGeneration:
    def test_transactions_not_empty(self, pipeline):
        transactions, *_ = pipeline
        assert not transactions.empty, "Transactions dataset must not be empty"

    def test_settlements_not_empty(self, pipeline):
        _, settlements, *_ = pipeline
        assert not settlements.empty, "Settlements dataset must not be empty"

    def test_transactions_columns(self, pipeline):
        transactions, *_ = pipeline
        required = {"id", "amount", "timestamp", "type"}
        assert required.issubset(transactions.columns)

    def test_settlements_columns(self, pipeline):
        _, settlements, *_ = pipeline
        required = {"id", "amount", "settlement_date", "reference_id"}
        assert required.issubset(settlements.columns)

    def test_transaction_types_valid(self, pipeline):
        transactions, *_ = pipeline
        assert set(transactions["type"].unique()).issubset({"payment", "refund"})


# ─────────────────────────────────────────────
# MATCHING LOGIC
# ─────────────────────────────────────────────

class TestMatching:
    def test_matched_pairs_exist(self, pipeline):
        *_, results, issues = pipeline
        assert not results["matched"].empty, "At least one matched pair expected"

    def test_matching_uses_reference_id(self, pipeline):
        *_, results, issues = pipeline
        methods = results["matched"]["match_method"].unique()
        assert "reference_id" in methods, "reference_id matching must be used"

    def test_date_tolerance_respected(self, pipeline):
        *_, results, issues = pipeline
        matched = results["matched"]
        assert (matched["settlement_days"] >= 0).all(), "No negative settlement delays"
        assert (matched["settlement_days"] <= 2).all(), "Date tolerance must be ≤ 2 days"

    def test_no_duplicate_txn_matches(self, pipeline):
        *_, results, issues = pipeline
        matched = results["matched"]
        if not matched.empty:
            assert matched["txn_id"].nunique() == len(matched), \
                "Each transaction should match at most once"


# ─────────────────────────────────────────────
# EC-1: TIMING SPILLOVER
# ─────────────────────────────────────────────

class TestTimingSpillover:
    def test_spillover_detected(self, pipeline):
        *_, issues = pipeline
        spillover = issues["timing_spillover"]
        assert len(spillover) > 0, "EC-1: Month-end spillover must be detected"

    def test_txn005_is_spillover(self, pipeline):
        *_, issues = pipeline
        spillover_ids = [s["txn_id"] for s in issues["timing_spillover"]]
        assert "TXN-005" in spillover_ids, \
            "EC-1: TXN-005 (Jan 31 → Feb 1) must appear in spillover list"

    def test_spillover_cross_month(self, pipeline):
        *_, issues = pipeline
        for s in issues["timing_spillover"]:
            txn_month = pd.Timestamp(s["txn_date"]).month
            stl_month = pd.Timestamp(s["settlement_date"]).month
            assert txn_month != stl_month, \
                f"Spillover entry {s['txn_id']} must cross a month boundary"


# ─────────────────────────────────────────────
# EC-2: ROUNDING DISCREPANCIES
# ─────────────────────────────────────────────

class TestRoundingIssues:
    def test_rounding_diff_detected(self, pipeline):
        *_, issues = pipeline
        assert len(issues["rounding_diff"]) > 0, \
            "EC-2: At least one rounding discrepancy must be detected"

    def test_txn006_rounding(self, pipeline):
        *_, issues = pipeline
        affected_ids = [r["txn_id"] for r in issues["rounding_diff"]]
        assert "TXN-006" in affected_ids, \
            "EC-2: TXN-006 ($100 vs $99.99) must appear in rounding issues"

    def test_rounding_diff_within_threshold(self, pipeline):
        *_, results, issues = pipeline
        threshold = results["rounding_threshold"]
        for r in issues["rounding_diff"]:
            assert abs(r["amount_diff"]) <= threshold, \
                f"Rounding diff {r['amount_diff']} exceeds threshold {threshold}"

    def test_aggregate_diff_present(self, pipeline):
        *_, issues = pipeline
        agg = issues.get("aggregate_diff", {})
        assert agg, "EC-2: Aggregate difference dict must be present"
        assert abs(agg["difference"]) > 0, \
            "EC-2: Aggregate total mismatch must be non-zero"

    def test_aggregate_diff_within_one(self, pipeline):
        *_, results, issues = pipeline
        # Compare only the amounts of successfully matched pairs
        # (unmatched orphan refunds are excluded — they have no settlement)
        matched = results["matched"]
        if not matched.empty:
            diff = (matched["txn_amount"] - matched["set_amount"]).sum()
            assert abs(diff) < 1.0, \
                f"EC-2: Rounding gap across matched pairs should be < $1, got {diff:.4f}"


# ─────────────────────────────────────────────
# EC-3: DUPLICATE DETECTION
# ─────────────────────────────────────────────

class TestDuplicateDetection:
    def test_duplicates_detected(self, pipeline):
        *_, issues = pipeline
        dup_count = issues["duplicates"]["stl_count"]
        assert dup_count > 0, "EC-3: Duplicate settlements must be detected"

    def test_duplicate_count_correct(self, pipeline):
        *_, issues = pipeline
        # We planted 1 duplicate pair in settlements (SET-003 appears twice)
        assert issues["duplicates"]["stl_count"] == 2, \
            "EC-3: Exactly 2 rows (1 pair) of duplicate settlements expected"

    def test_duplicate_settlement_is_set003(self, pipeline):
        *_, issues = pipeline
        dup_ids = [d["id"] for d in issues["duplicates"]["duplicate_settlements"]]
        assert all(d == "SET-003" for d in dup_ids), \
            "EC-3: SET-003 should be the flagged duplicate"


# ─────────────────────────────────────────────
# EC-4: ORPHAN REFUNDS
# ─────────────────────────────────────────────

class TestOrphanRefunds:
    def test_orphan_refund_detected(self, pipeline):
        *_, issues = pipeline
        assert len(issues["orphan_refunds"]) > 0, \
            "EC-4: At least one orphan refund must be detected"

    def test_txn009_is_orphan(self, pipeline):
        *_, issues = pipeline
        assert "TXN-009" in issues["orphan_refunds"], \
            "EC-4: TXN-009 (refund with no settlement) must be flagged as orphan"

    def test_orphans_are_refund_type(self, pipeline):
        transactions, _, results, issues = pipeline
        for ref_id in issues["orphan_refunds"]:
            txn_type = transactions.loc[
                transactions["id"] == ref_id, "type"
            ].values[0]
            assert txn_type == "refund", \
                f"Orphan {ref_id} must be of type 'refund'"

    def test_orphans_are_unmatched(self, pipeline):
        *_, results, issues = pipeline
        unmatched_ids = results["unmatched_txn"]["id"].tolist()
        for ref_id in issues["orphan_refunds"]:
            assert ref_id in unmatched_ids, \
                f"Orphan refund {ref_id} must also appear in unmatched transactions"
