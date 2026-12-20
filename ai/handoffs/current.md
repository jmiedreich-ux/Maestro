# Current Maestro development state

Workforce V2 is in development on `feature/maestro-workforce-v2`, branched from `feature/maestro-network` at `aeacdf5`. Start with the [technical specification](https://claude.ai/artifact/4A5pdKnYR5d2V31rmSEcae#6e6a9a06-3442) and [Workforce instructions](../../workforce/README.md). The [workshop outcomes](../../docs/product/v1/outcomes.md) describe the earlier product.

The original server stays disabled. Keep its backup, workspace and machine pairings intact. Use the isolated V2 preview and disposable test copies. The installed Windows runtime has not been upgraded to this branch.

Stage 8 verification at `da23895` used all 92 approved Codex turns. The 32-turn conversation retained the decision and three ordered revisions through restart and sleep. The [full comparison](../../workforce/v2/tests/benchmark.py) missed both speed targets. Across ten tasks repeated three times per side, direct Codex and Maestro scored 18 and 19 of 30, with zero interventions and median first inputs of 14,581 and 14,583.5 tokens. The checker rejected six valid results per side across the question and review context tasks. Original scores stand.

Median first text took 3.92 seconds directly and 5.53 through Maestro (1 second extra allowed). Median completion took 29.27 and 32.40 seconds (10.7% extra against 10% allowed). Investigate synchronous model discovery in Runtime.deliver first. Preserve the private full.jsonl and recall.jsonl evidence. No repeat turns are authorized. Personal phone and desktop verification remains pending.

Qwen Code queues steering and caps approval waits at ten minutes. The Windows and Linux offline checks passed, including the Git version command and native resume. Shell results arrive at completion.
