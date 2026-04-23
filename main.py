"""
main.py — CLI entry point
Run: python main.py
"""
from reconciler import generate_data, reconcile, detect_issues, print_report

if __name__ == "__main__":
    transactions, settlements = generate_data()
    results = reconcile(transactions, settlements)
    issues  = detect_issues(results)
    print_report(results, issues)
