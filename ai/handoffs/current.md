# Current Maestro development state

Workforce V2 is in development on `feature/maestro-workforce-v2`, branched from `feature/maestro-network` at `aeacdf5`. Start with the [technical specification](https://claude.ai/artifact/4A5pdKnYR5d2V31rmSEcae#6e6a9a06-3442) and [Workforce instructions](../../workforce/README.md). The [workshop outcomes](../../docs/product/v1/outcomes.md) describe the earlier product.

The original server stays disabled. Keep its backup, workspace and machine pairings intact. Use the isolated V2 preview and disposable test copies. The installed Windows runtime has not been upgraded to this branch.

Stage 8 passed all five [comparison checks](../../workforce/v2/tests/benchmark.py) after moving Codex delivery to the local model picker. The AI Box returned the same nine models and effort options in 23 ms at the median. Keep account checks out of chat delivery. The earlier 32-turn test retained the decision and three ordered revisions through restart and sleep.

The 60-turn rerun used the same ten tasks and thresholds. Direct Codex and Maestro scored 19 and 18 of 30 with zero interventions. Median first text took 3.99 and 4.01 seconds, completion 29.86 and 28.67 seconds, first inputs 14,584 and 14,577 tokens. Preserve the private discovery/rerun.jsonl records. Both rejected report parsers passed the isolated behavior check. Review the checker's reliance on exact code patterns before future comparisons. Personal phone and desktop verification remains pending.

Qwen Code queues steering and caps approval waits at ten minutes. The Windows and Linux offline checks passed, including the Git version command and native resume. Shell results arrive at completion.
