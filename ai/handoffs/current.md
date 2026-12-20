# Current Maestro development state

Workforce V2 is in development on `feature/maestro-workforce-v2`, branched from `feature/maestro-network` at `aeacdf5`. Start with the [technical specification](https://claude.ai/artifact/4A5pdKnYR5d2V31rmSEcae#6e6a9a06-3442) and [Workforce instructions](../../workforce/README.md). The [workshop outcomes](../../docs/product/v1/outcomes.md) describe the earlier product.

The original server stays disabled. Keep its backup, workspace and machine pairings intact. Use the isolated V2 preview and disposable test copies. The installed Windows runtime has not been upgraded to this branch.

The short Codex comparison passed both arms. Stage 8 still requires the full ten-task comparison and a native long conversation. Before spending quota, confirm approval covers those turns. The scoring checks and offline replay live in [the session tests](../../workforce/v2/tests). The owner's personal phone and desktop validation remains open.

Qwen Code queues steering and caps approval waits at ten minutes. The Windows and Linux offline checks passed, including the Git version command and native resume. Shell results arrive at completion.
