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

Changed again 3 December 2026, for the full ICEB-2025-0001 run (Harsh's decision). The Anthropic console showed about
$21 of credit left, while the ledger had $14.79 left: the ledger counts about $6 more than was billed. The limits are
set so that what the ledger has left matches the $21 actually left:

    development   $2.13 left, unchanged
    evaluation    $0.76 left, unchanged
    featured      $17.00 left, for the full ICE run (limit $12.31 spent + $17.00)
    live          $1.11 left (limit $1.99 spent + $1.11), down from $10.01: live demo runs are not needed for now

The limits now add up to $71.21 against the $65 actually budgeted, because of the ledger's overcount.

Changed once more 3 December 2026 (Harsh's decision): the ICE run spent $14.49 of featured's $17 on reading, matching
and the first clustering rounds, then stopped before round 4, which with Sonnet assigning claims would have cost
$11.87. It is finished with Haiku assigning (about $2.20 to $2.70 more), so development's $2.13 moves to featured:
development has nothing left (the remaining work needs no API calls), featured has $4.64.

And again 3 December 2026 (Harsh's decision): the ICE report lost its largest section, a writer call cut off at its
output limit (EXPERIMENTS.md, entry 41). $0.50 moves from live to featured to write it again in parts.
"""
BUDGETS = {
    "development": 16.17,
    "evaluation": 20.50,
    "featured": 31.94,
    "live": 2.60,
}
TOTAL = 65.00   # the real budget; the limits above add up to more because the ledger overcounts (see above)
