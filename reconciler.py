"""
Payment Reconciliation System
=============================
Reconciles platform transactions vs bank settlements.
Detects: unmatched records, rounding discrepancies, duplicates, and orphan refunds.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from decimal import Decimal


# ─────────────────────────────────────────────
# 1. DATA GENERATION
# ─────────────────────────────────────────────

def generate_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Generate synthetic transactions and settlements with planted edge cases:
      EC-1  Month-end spillover  → transaction on Jan 31, settles Feb 1
      EC-2  Rounding difference  → $100.00 recorded, $99.99 settled
      EC-3  Duplicate row        → TXN-003 appears twice in settlements
      EC-4  Orphan refund        → refund TXN-009 has no original transaction
    """

    # ── Base transactions ──────────────────────────────────────────────────
    transactions_raw = [
        # id        amount    timestamp                   type
        ("TXN-001", 150.00,  "2024-01-28 10:00:00",     "payment"),
        ("TXN-002", 200.00,  "2024-01-29 11:30:00",     "payment"),
        ("TXN-003", 75.50,   "2024-01-30 09:15:00",     "payment"),
        ("TXN-004", 320.00,  "2024-01-30 14:00:00",     "payment"),
        ("TXN-005", 50.00,   "2024-01-31 23:45:00",     "payment"),  # EC-1: month-end
        ("TXN-006", 100.00,  "2024-01-29 16:00:00",     "payment"),  # EC-2: rounding
        ("TXN-007", 80.00,   "2024-01-28 08:00:00",     "payment"),
        ("TXN-008", 250.00,  "2024-01-27 12:00:00",     "payment"),
        # EC-4: refund TXN-009 has no matching original
        ("TXN-009", -45.00,  "2024-01-30 10:00:00",     "refund"),
        ("TXN-010", 90.00,   "2024-01-29 15:00:00",     "payment"),
    ]

    transactions = pd.DataFrame(
        transactions_raw,
        columns=["id", "amount", "timestamp", "type"]
    )
    transactions["timestamp"] = pd.to_datetime(transactions["timestamp"])
    transactions["amount"] = transactions["amount"].round(2)

    # ── Base settlements ───────────────────────────────────────────────────
    settlements_raw = [
        # id       amount   settlement_date  reference_id
        ("SET-001", 150.00, "2024-01-29",    "TXN-001"),
        ("SET-002", 200.00, "2024-01-30",    "TXN-002"),
        ("SET-003",  75.50, "2024-01-31",    "TXN-003"),  # EC-3a: original
        ("SET-003",  75.50, "2024-01-31",    "TXN-003"),  # EC-3b: duplicate row
        ("SET-004", 320.00, "2024-01-31",    "TXN-004"),
        ("SET-005",  50.00, "2024-02-01",    "TXN-005"),  # EC-1: settles next month
        ("SET-006",  99.99, "2024-01-30",    "TXN-006"),  # EC-2: rounding diff ($0.01)
        ("SET-007",  80.00, "2024-01-29",    "TXN-007"),
        ("SET-008", 250.00, "2024-01-28",    "TXN-008"),
        ("SET-010",  90.00, "2024-01-30",    "TXN-010"),
        # NOTE: No settlement for TXN-009 (orphan refund) — intentional
    ]

    settlements = pd.DataFrame(
        settlements_raw,
        columns=["id", "amount", "settlement_date", "reference_id"]
    )
    settlements["settlement_date"] = pd.to_datetime(settlements["settlement_date"])
    settlements["amount"] = settlements["amount"].round(2)

    return transactions, settlements


# ─────────────────────────────────────────────
# 2. RECONCILIATION CORE
# ─────────────────────────────────────────────

def reconcile(
    transactions: pd.DataFrame,
    settlements: pd.DataFrame,
    date_tolerance_days: int = 2,
    rounding_threshold: float = 0.02,
) -> dict:
    """
    Match transactions ↔ settlements.

    Matching strategy (priority order):
      1. Exact match on reference_id + amount within date tolerance
      2. Fallback: amount match within date tolerance (no reference_id)

    Returns a results dict with matched, unmatched, and metadata.
    """

    txn = transactions.copy().reset_index(drop=True)
    stl = settlements.copy().reset_index(drop=True)

    # Track match status with internal indices
    txn["_matched"] = False
    stl["_matched"] = False
    matched_pairs = []

    # ── Pass 1: reference_id match ─────────────────────────────────────────
    for ti, t_row in txn.iterrows():
        candidates = stl[
            (stl["reference_id"] == t_row["id"]) &
            (~stl["_matched"])
        ]
        for si, s_row in candidates.iterrows():
            t_date = t_row["timestamp"].date()
            s_date = s_row["settlement_date"].date()
            delta = (s_date - t_date).days
            if 0 <= delta <= date_tolerance_days:
                txn.at[ti, "_matched"] = True
                stl.at[si, "_matched"] = True
                matched_pairs.append({
                    "txn_id":          t_row["id"],
                    "set_id":          s_row["id"],
                    "txn_amount":      t_row["amount"],
                    "set_amount":      s_row["amount"],
                    "amount_diff":     round(t_row["amount"] - s_row["amount"], 4),
                    "settlement_days": delta,
                    "match_method":    "reference_id",
                })
                break  # one-to-one matching

    # ── Pass 2: amount fallback (no reference_id) ──────────────────────────
    for ti, t_row in txn[~txn["_matched"]].iterrows():
        candidates = stl[
            (stl["amount"] == t_row["amount"]) &
            (~stl["_matched"])
        ]
        for si, s_row in candidates.iterrows():
            t_date = t_row["timestamp"].date()
            s_date = s_row["settlement_date"].date()
            delta = (s_date - t_date).days
            if 0 <= delta <= date_tolerance_days:
                txn.at[ti, "_matched"] = True
                stl.at[si, "_matched"] = True
                matched_pairs.append({
                    "txn_id":          t_row["id"],
                    "set_id":          s_row["id"],
                    "txn_amount":      t_row["amount"],
                    "set_amount":      s_row["amount"],
                    "amount_diff":     0.0,
                    "settlement_days": delta,
                    "match_method":    "amount_fallback",
                })
                break

    matched_df          = pd.DataFrame(matched_pairs) if matched_pairs else pd.DataFrame()
    unmatched_txn       = txn[~txn["_matched"]].drop(columns=["_matched"])
    unmatched_stl       = stl[~stl["_matched"]].drop(columns=["_matched"])

    return {
        "matched":           matched_df,
        "unmatched_txn":     unmatched_txn,
        "unmatched_stl":     unmatched_stl,
        "transactions":      txn.drop(columns=["_matched"]),
        "settlements":       stl.drop(columns=["_matched"]),
        "date_tolerance":    date_tolerance_days,
        "rounding_threshold": rounding_threshold,
    }


# ─────────────────────────────────────────────
# 3. ISSUE DETECTION
# ─────────────────────────────────────────────

def detect_issues(results: dict) -> dict:
    """
    Categorise all detected discrepancies into four issue classes:
      - timing_spillover   : settlements outside reporting month
      - rounding_diff      : per-pair amount mismatch within threshold
      - duplicates         : duplicate rows in either dataset
      - orphan_refunds     : refund transactions with no settlement
    """
    matched      = results["matched"]
    unmatched_t  = results["unmatched_txn"]
    unmatched_s  = results["unmatched_stl"]
    transactions = results["transactions"]
    settlements  = results["settlements"]
    threshold    = results["rounding_threshold"]

    issues = {}

    # ── EC-1: Timing spillover ─────────────────────────────────────────────
    if not matched.empty:
        spill = matched[matched["settlement_days"] > 0].copy()
        # Flag cross-month settlements
        cross_month_pairs = []
        for _, row in spill.iterrows():
            t_date = transactions.loc[
                transactions["id"] == row["txn_id"], "timestamp"
            ].values[0]
            s_date = settlements.loc[
                settlements["reference_id"] == row["txn_id"], "settlement_date"
            ].values[0]
            t_dt = pd.Timestamp(t_date)
            s_dt = pd.Timestamp(s_date)
            if t_dt.month != s_dt.month or t_dt.year != s_dt.year:
                cross_month_pairs.append({
                    "txn_id":          row["txn_id"],
                    "txn_date":        str(t_dt.date()),
                    "settlement_date": str(s_dt.date()),
                    "days_delayed":    row["settlement_days"],
                })
        issues["timing_spillover"] = cross_month_pairs
    else:
        issues["timing_spillover"] = []

    # ── EC-2: Rounding discrepancies ───────────────────────────────────────
    if not matched.empty:
        rounding = matched[
            (matched["amount_diff"].abs() > 0) &
            (matched["amount_diff"].abs() <= threshold)
        ][["txn_id", "set_id", "txn_amount", "set_amount", "amount_diff"]].copy()
        issues["rounding_diff"] = rounding.to_dict("records")

        # Aggregate-level check
        total_txn = transactions["amount"].sum().round(2)
        total_stl = settlements.drop_duplicates(subset=["id","amount","settlement_date","reference_id"])["amount"].sum().round(2)
        issues["aggregate_diff"] = {
            "total_transactions": float(total_txn),
            "total_settlements":  float(total_stl),
            "difference":         round(float(total_txn - total_stl), 4),
        }
    else:
        issues["rounding_diff"]   = []
        issues["aggregate_diff"]  = {}

    # ── EC-3: Duplicate detection ──────────────────────────────────────────
    dup_cols_t = ["id", "amount", "type"]
    dup_cols_s = ["id", "amount", "settlement_date", "reference_id"]

    dup_txn = transactions[transactions.duplicated(subset=dup_cols_t, keep=False)].copy()
    dup_stl = settlements[settlements.duplicated(subset=dup_cols_s, keep=False)].copy()

    issues["duplicates"] = {
        "duplicate_transactions": dup_txn.to_dict("records"),
        "duplicate_settlements":  dup_stl.to_dict("records"),
        "txn_count":  len(dup_txn),
        "stl_count":  len(dup_stl),
    }

    # ── EC-4: Orphan refunds ───────────────────────────────────────────────
    refunds = transactions[transactions["type"] == "refund"]["id"].tolist()
    orphans = [r for r in refunds if r in unmatched_t["id"].values]
    issues["orphan_refunds"] = orphans

    return issues


# ─────────────────────────────────────────────
# 4. REPORTING
# ─────────────────────────────────────────────

_SEP = "─" * 65

def _section(title: str):
    print(f"\n{_SEP}")
    print(f"  {title}")
    print(_SEP)

def print_report(results: dict, issues: dict):
    """Pretty-print the full reconciliation report to stdout."""

    matched     = results["matched"]
    unmatched_t = results["unmatched_txn"]
    unmatched_s = results["unmatched_stl"]
    transactions= results["transactions"]
    settlements = results["settlements"]

    print("\n" + "═" * 65)
    print("   PAYMENT RECONCILIATION REPORT")
    print("   Generated:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("═" * 65)

    # ── Summary ────────────────────────────────────────────────────────────
    _section("SUMMARY")
    print(f"  Total Transactions   : {len(transactions)}")
    print(f"  Total Settlements    : {len(settlements)}")
    print(f"  ✅ Matched Pairs     : {len(matched)}")
    print(f"  ❌ Unmatched Txns    : {len(unmatched_t)}")
    print(f"  ❌ Unmatched Stls    : {len(unmatched_s)}")
    print(f"  ⚠️  Duplicate Txns   : {issues['duplicates']['txn_count']}")
    print(f"  ⚠️  Duplicate Stls   : {issues['duplicates']['stl_count']}")
    print(f"  ⚠️  Rounding Diffs   : {len(issues['rounding_diff'])}")
    print(f"  🔁 Orphan Refunds    : {len(issues['orphan_refunds'])}")

    # ── Matched ────────────────────────────────────────────────────────────
    _section("MATCHED PAIRS")
    if not matched.empty:
        print(matched[["txn_id","set_id","txn_amount","set_amount","amount_diff","settlement_days","match_method"]].to_string(index=False))
    else:
        print("  (none)")

    # ── EC-1: Timing spillover ─────────────────────────────────────────────
    _section("EC-1 │ TIMING SPILLOVER (Cross-Month Settlements)")
    spillover = issues["timing_spillover"]
    if spillover:
        for s in spillover:
            print(f"  TXN {s['txn_id']} transacted on {s['txn_date']} "
                  f"→ settled {s['settlement_date']} ({s['days_delayed']}d delay)")
        print("\n  ⚠  This causes a mismatch in month-end reconciliation reports.")
        print("     The transaction appears in Jan but the settlement in Feb.")
    else:
        print("  (none detected)")

    # ── EC-2: Rounding ─────────────────────────────────────────────────────
    _section("EC-2 │ ROUNDING DISCREPANCIES")
    for r in issues["rounding_diff"]:
        print(f"  TXN {r['txn_id']} ↔ SET {r['set_id']}: "
              f"Txn={r['txn_amount']:.2f}  Stl={r['set_amount']:.2f}  "
              f"Diff={r['amount_diff']:+.4f}")
    agg = issues.get("aggregate_diff", {})
    if agg:
        print(f"\n  Aggregate Check:")
        print(f"    Sum(Transactions) = {agg['total_transactions']:.2f}")
        print(f"    Sum(Settlements)  = {agg['total_settlements']:.2f}")
        print(f"    Net Difference    = {agg['difference']:+.4f}")
    if not issues["rounding_diff"] and not agg:
        print("  (none detected)")

    # ── EC-3: Duplicates ───────────────────────────────────────────────────
    _section("EC-3 │ DUPLICATE ROWS")
    dup_t = issues["duplicates"]["duplicate_transactions"]
    dup_s = issues["duplicates"]["duplicate_settlements"]
    if dup_t:
        print("  Duplicate Transactions:")
        print(pd.DataFrame(dup_t).to_string(index=False))
    if dup_s:
        print("\n  Duplicate Settlements:")
        print(pd.DataFrame(dup_s).to_string(index=False))
    if not dup_t and not dup_s:
        print("  (none detected)")

    # ── EC-4: Orphan refunds ───────────────────────────────────────────────
    _section("EC-4 │ ORPHAN REFUNDS (No Matching Original)")
    if issues["orphan_refunds"]:
        for r in issues["orphan_refunds"]:
            print(f"  Refund {r} has no corresponding settlement/original transaction.")
        print("\n  ⚠  These refunds cannot be reconciled — manual review required.")
    else:
        print("  (none detected)")

    # ── Unmatched ──────────────────────────────────────────────────────────
    _section("UNMATCHED TRANSACTIONS (not settled)")
    if not unmatched_t.empty:
        print(unmatched_t[["id","amount","timestamp","type"]].to_string(index=False))
    else:
        print("  (none)")

    _section("UNMATCHED SETTLEMENTS (no transaction found)")
    if not unmatched_s.empty:
        print(unmatched_s[["id","amount","settlement_date","reference_id"]].to_string(index=False))
    else:
        print("  (none)")

    print("\n" + "═" * 65 + "\n")
