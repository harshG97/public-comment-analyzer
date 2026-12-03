"""Spending limits per bucket, in dollars. One place, so every script enforces the same numbers.

The cost ledger in .cache/pca.db records every call under a bucket, and a
script stops before a call or batch that would pass its bucket's limit.

Total budget: $65. Split agreed on 2 December 2026, with $29.05 already spent
($9.31 development, $19.74 evaluation) and $35.95 left:

    development   $18.30   the $9.31 spent, plus $9 for the remaining build and its tests
    evaluation    $19.74 spent; closed. The limit leaves room only for a small rerun
    featured      $10      four pre-run demo dockets, in batch mode
    live          $12      about four live demo runs
    reserve       $5       not a bucket: nothing is charged to it without moving a limit here
"""
BUDGETS = {
    "development": 18.30,
    "evaluation": 20.50,
    "featured": 10.00,
    "live": 12.00,
}
TOTAL = 65.00
