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

Changed 3 December 2026: featured raised from $10 to $14.20, taking the whole reserve ($4.20 once the
evaluation limit is counted). It had paid for the ICEB-2025-0001 slice tests (EXPERIMENTS.md, entries 32
and 34) as well as the four featured dockets. Live is unchanged. Nothing is left unallocated.
"""
BUDGETS = {
    "development": 18.30,
    "evaluation": 20.50,
    "featured": 14.20,
    "live": 12.00,
}
TOTAL = 65.00
