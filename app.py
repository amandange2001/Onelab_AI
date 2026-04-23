"""
app.py — Streamlit Dashboard
Run: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import sys, os

# Make reconciler importable when running from project root
sys.path.insert(0, os.path.dirname(__file__))
from reconciler import generate_data, reconcile, detect_issues

# ─── Page config ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Payment Reconciliation Dashboard",
    page_icon="💳",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Custom CSS ──────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* Dark gradient background */
.stApp { background: linear-gradient(135deg, #0f0c29, #302b63, #24243e); }

/* Card style */
div[data-testid="metric-container"] {
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.1);
    border-radius: 12px;
    padding: 16px 20px;
    backdrop-filter: blur(10px);
}

/* Metric value color */
div[data-testid="metric-container"] > div > div:nth-child(2) {
    color: #a78bfa !important;
    font-weight: 700 !important;
    font-size: 2rem !important;
}

/* Section headers */
.section-title {
    font-size: 1.1rem;
    font-weight: 600;
    color: #c4b5fd;
    border-left: 4px solid #7c3aed;
    padding-left: 12px;
    margin: 24px 0 12px 0;
}

/* Badge pills */
.badge-red    { background:#f43f5e22; color:#f43f5e; border:1px solid #f43f5e55;
                border-radius:20px; padding:3px 12px; font-size:.8rem; font-weight:600; }
.badge-amber  { background:#f59e0b22; color:#fbbf24; border:1px solid #f59e0b55;
                border-radius:20px; padding:3px 12px; font-size:.8rem; font-weight:600; }
.badge-green  { background:#10b98122; color:#34d399; border:1px solid #10b98155;
                border-radius:20px; padding:3px 12px; font-size:.8rem; font-weight:600; }
.badge-blue   { background:#3b82f622; color:#60a5fa; border:1px solid #3b82f655;
                border-radius:20px; padding:3px 12px; font-size:.8rem; font-weight:600; }

/* Sidebar */
section[data-testid="stSidebar"] {
    background: rgba(15,12,41,0.8);
    border-right: 1px solid rgba(255,255,255,0.08);
}

/* Dataframe */
.stDataFrame { border-radius: 10px; overflow: hidden; }

/* Alert boxes */
.alert-box {
    border-radius: 10px;
    padding: 14px 18px;
    margin: 8px 0;
    font-size: .9rem;
}
.alert-red    { background:#f43f5e18; border:1px solid #f43f5e44; color:#fda4af; }
.alert-amber  { background:#f59e0b18; border:1px solid #f59e0b44; color:#fcd34d; }
.alert-green  { background:#10b98118; border:1px solid #10b98144; color:#6ee7b7; }
.alert-purple { background:#8b5cf618; border:1px solid #8b5cf644; color:#c4b5fd; }
</style>
""", unsafe_allow_html=True)


# ─── Sidebar controls ─────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Configuration")
    date_tolerance = st.slider("Settlement date tolerance (days)", 1, 5, 2)
    rounding_threshold = st.number_input("Rounding threshold ($)", 0.01, 1.0, 0.02, step=0.01)

    st.markdown("---")
    st.markdown("### 📌 Edge Cases Planted")
    st.markdown("""
- **EC-1** TXN-005 → Jan 31, settles Feb 1
- **EC-2** TXN-006 → $100.00 settled as $99.99
- **EC-3** SET-003 → duplicated in settlements
- **EC-4** TXN-009 → refund with no original
    """)

    st.markdown("---")
    run_btn = st.button("🔄 Run Reconciliation", use_container_width=True, type="primary")

# ─── Session state ────────────────────────────────────────────────────────────
if "results" not in st.session_state or run_btn:
    txn, stl = generate_data()
    res     = reconcile(txn, stl, date_tolerance_days=date_tolerance,
                        rounding_threshold=rounding_threshold)
    iss     = detect_issues(res)
    st.session_state.update({"txn": txn, "stl": stl, "results": res, "issues": iss})

txn     = st.session_state["txn"]
stl     = st.session_state["stl"]
results = st.session_state["results"]
issues  = st.session_state["issues"]

# ─── Header ──────────────────────────────────────────────────────────────────
st.markdown("# 💳 Payment Reconciliation Dashboard")
st.markdown("Reconciling **platform transactions** vs **bank settlements** — detecting mismatches, rounding gaps, duplicates & orphan refunds.")

st.markdown("---")

# ─── KPI Row ─────────────────────────────────────────────────────────────────
k1, k2, k3, k4, k5, k6 = st.columns(6)
matched_n   = len(results["matched"])
unmatched_t = len(results["unmatched_txn"])
unmatched_s = len(results["unmatched_stl"])
dup_count   = issues["duplicates"]["stl_count"]
rounding_n  = len(issues["rounding_diff"])
orphan_n    = len(issues["orphan_refunds"])

k1.metric("Total Transactions", len(txn))
k2.metric("Total Settlements",  len(stl))
k3.metric("✅ Matched",          matched_n)
k4.metric("❌ Unmatched Txns",  unmatched_t, delta=f"-{unmatched_t}" if unmatched_t else None, delta_color="inverse")
k5.metric("⚠️ Duplicates",       dup_count,  delta=f"+{dup_count}"  if dup_count  else None, delta_color="inverse")
k6.metric("🔁 Orphan Refunds",   orphan_n,   delta=f"+{orphan_n}"   if orphan_n   else None, delta_color="inverse")

st.markdown("---")

# ─── Charts Row ──────────────────────────────────────────────────────────────
col_left, col_right = st.columns([1, 1])

with col_left:
    st.markdown('<div class="section-title">📊 Match Status Breakdown</div>', unsafe_allow_html=True)
    status_data = {
        "Status": ["Matched", "Unmatched Txns", "Unmatched Stls", "Duplicates", "Orphan Refunds"],
        "Count":  [matched_n, unmatched_t, unmatched_s, dup_count, orphan_n],
        "Color":  ["#10b981",  "#f43f5e",    "#f59e0b",    "#8b5cf6",   "#ec4899"],
    }
    fig = px.bar(
        status_data, x="Status", y="Count", color="Status",
        color_discrete_sequence=status_data["Color"],
        template="plotly_dark",
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False, margin=dict(l=0, r=0, t=20, b=0),
    )
    st.plotly_chart(fig, use_container_width=True)

with col_right:
    st.markdown('<div class="section-title">💰 Amount: Transactions vs Settlements</div>', unsafe_allow_html=True)
    agg = issues.get("aggregate_diff", {})
    if agg:
        fig2 = go.Figure(go.Bar(
            x=["Transactions Total", "Settlements Total"],
            y=[agg["total_transactions"], agg["total_settlements"]],
            marker_color=["#6366f1", "#10b981"],
            text=[f"${agg['total_transactions']:.2f}", f"${agg['total_settlements']:.2f}"],
            textposition="outside",
        ))
        fig2.update_layout(
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            template="plotly_dark", margin=dict(l=0, r=0, t=20, b=0),
            yaxis=dict(range=[0, max(agg["total_transactions"], agg["total_settlements"]) * 1.12]),
        )
        st.plotly_chart(fig2, use_container_width=True)
        diff = agg["difference"]
        color = "alert-red" if abs(diff) > 0 else "alert-green"
        st.markdown(
            f'<div class="alert-box {color}">Net difference: <b>${diff:+.4f}</b>'
            f' — {"rounding gap detected" if abs(diff) < 1 else "significant mismatch"}</div>',
            unsafe_allow_html=True
        )

st.markdown("---")

# ─── Tabs for each edge case ─────────────────────────────────────────────────
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "✅ Matched", "⏰ EC-1 Spillover", "🔢 EC-2 Rounding",
    "📋 EC-3 Duplicates", "🔁 EC-4 Orphan Refunds", "📂 Raw Data"
])

# ── Tab 1: Matched ────────────────────────────────────────────────────────────
with tab1:
    st.markdown('<div class="section-title">Matched Transaction–Settlement Pairs</div>', unsafe_allow_html=True)
    if not results["matched"].empty:
        df_m = results["matched"].copy()
        df_m["amount_diff"] = df_m["amount_diff"].apply(
            lambda x: f"🔴 {x:+.4f}" if abs(x) > 0 else "✅ 0.00"
        )
        st.dataframe(df_m, use_container_width=True)
    else:
        st.warning("No matched pairs found.")

    if not results["unmatched_txn"].empty:
        st.markdown('<div class="section-title">Unmatched Transactions</div>', unsafe_allow_html=True)
        st.dataframe(results["unmatched_txn"], use_container_width=True)

    if not results["unmatched_stl"].empty:
        st.markdown('<div class="section-title">Unmatched Settlements</div>', unsafe_allow_html=True)
        st.dataframe(results["unmatched_stl"], use_container_width=True)

# ── Tab 2: Timing spillover ───────────────────────────────────────────────────
with tab2:
    st.markdown('<div class="section-title">⏰ EC-1 — Month-End Timing Spillover</div>', unsafe_allow_html=True)
    st.markdown("""
> A transaction recorded on **Jan 31** is settled by the bank on **Feb 1**.
> This creates a mismatch in month-end reports — the amount appears in January's platform records
> but in February's bank statement.
    """)
    spillover = issues["timing_spillover"]
    if spillover:
        df_spill = pd.DataFrame(spillover)
        st.dataframe(df_spill, use_container_width=True)
        for s in spillover:
            st.markdown(
                f'<div class="alert-box alert-amber">⚠️ <b>{s["txn_id"]}</b> transacted on '
                f'<b>{s["txn_date"]}</b> but settled on <b>{s["settlement_date"]}</b> '
                f'({s["days_delayed"]} day delay — crosses month boundary)</div>',
                unsafe_allow_html=True
            )
    else:
        st.success("No cross-month spillover detected.")

# ── Tab 3: Rounding ───────────────────────────────────────────────────────────
with tab3:
    st.markdown('<div class="section-title">🔢 EC-2 — Rounding Discrepancies</div>', unsafe_allow_html=True)
    st.markdown("""
> The platform recorded **$100.00** but the bank settled **$99.99**.
> A $0.01 difference is invisible per-transaction but accumulates at month-end.
    """)
    if issues["rounding_diff"]:
        df_r = pd.DataFrame(issues["rounding_diff"])
        st.dataframe(df_r, use_container_width=True)
        for r in issues["rounding_diff"]:
            st.markdown(
                f'<div class="alert-box alert-amber">⚠️ <b>{r["txn_id"]}</b> ↔ <b>{r["set_id"]}</b>: '
                f'Txn = ${r["txn_amount"]:.2f} | Settlement = ${r["set_amount"]:.2f} | '
                f'Diff = <b>{r["amount_diff"]:+.4f}</b></div>',
                unsafe_allow_html=True
            )
    else:
        st.success("No rounding discrepancies found.")

    agg = issues.get("aggregate_diff", {})
    if agg:
        st.markdown("#### Aggregate Totals")
        c1, c2, c3 = st.columns(3)
        c1.metric("Sum of Transactions", f"${agg['total_transactions']:.2f}")
        c2.metric("Sum of Settlements",  f"${agg['total_settlements']:.2f}")
        c3.metric("Net Difference",       f"${agg['difference']:+.4f}",
                  delta=f"{agg['difference']:+.4f}", delta_color="inverse")

# ── Tab 4: Duplicates ─────────────────────────────────────────────────────────
with tab4:
    st.markdown('<div class="section-title">📋 EC-3 — Duplicate Row Detection</div>', unsafe_allow_html=True)
    st.markdown("""
> **SET-003** appears **twice** in the settlements table with identical id, amount, date, and reference.
> Without deduplication, this would double-count the settlement and cause an artificial surplus.
    """)
    dup_t = issues["duplicates"]["duplicate_transactions"]
    dup_s = issues["duplicates"]["duplicate_settlements"]

    if dup_s:
        st.markdown("**Duplicate Settlements:**")
        st.dataframe(pd.DataFrame(dup_s), use_container_width=True)
        st.markdown(
            f'<div class="alert-box alert-red">🔴 {len(dup_s)} duplicate settlement rows detected. '
            f'Manual deduplication required before processing.</div>',
            unsafe_allow_html=True
        )
    if dup_t:
        st.markdown("**Duplicate Transactions:**")
        st.dataframe(pd.DataFrame(dup_t), use_container_width=True)
    if not dup_t and not dup_s:
        st.success("No duplicates found.")

# ── Tab 5: Orphan refunds ─────────────────────────────────────────────────────
with tab5:
    st.markdown('<div class="section-title">🔁 EC-4 — Orphan Refunds</div>', unsafe_allow_html=True)
    st.markdown("""
> **TXN-009** is a refund of **-$45.00** with no matching original transaction or settlement.
> This is an "orphan" refund — it cannot be reconciled automatically and requires manual review.
    """)
    orphans = issues["orphan_refunds"]
    if orphans:
        orphan_rows = txn[txn["id"].isin(orphans)]
        st.dataframe(orphan_rows, use_container_width=True)
        for o in orphans:
            st.markdown(
                f'<div class="alert-box alert-red">🔴 <b>{o}</b> is a refund with no corresponding '
                f'settlement or original transaction — manual review required.</div>',
                unsafe_allow_html=True
            )
    else:
        st.success("No orphan refunds detected.")

# ── Tab 6: Raw Data ───────────────────────────────────────────────────────────
with tab6:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="section-title">📄 Transactions Table</div>', unsafe_allow_html=True)
        st.dataframe(txn, use_container_width=True)
    with c2:
        st.markdown('<div class="section-title">🏦 Settlements Table</div>', unsafe_allow_html=True)
        st.dataframe(stl, use_container_width=True)

# ─── Footer ───────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    '<div style="text-align:center; color:#6b7280; font-size:.8rem;">'
    'Payment Reconciliation System · Built with Streamlit + pandas</div>',
    unsafe_allow_html=True
)
