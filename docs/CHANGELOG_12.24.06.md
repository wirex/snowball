# SnowBall 12.24.06

## USA AUTO SELL runtime registration fix

- Registered `_decision_engine_clear_retired_usa_vertex_exit` in the shared server namespace returned by `install_position_exit_runtime()`.
- Rebound the helper with `bind_server_function`, matching the runtime module's namespace contract.
- Added regression tests proving the installer exports the helper and that the retired Vertex latch is cleared without modifying the held quantity.
- Kept the existing USA exit pricing, session, AUTO, pending-order, position, and risk policies unchanged.

This addresses the repeated `NameError: name '_decision_engine_clear_retired_usa_vertex_exit' is not defined` in Minion-2's USA Decision Engine logs.
