# Architecture notes

- `lang.py` — intent parsing for Telugu script, Roman Telugu, English and
  Tanglish; spelling/mishear repair; polarity ("cheyaku") guard.
- `assistant.py` — routing, current-app/tab context, approvals, same-tab rules.
- `planner.py` — observe/act/verify goal loop with bounded replanning.
- `runner.py` — per-step deadlines, watchdog recovery, Stop/Pause, outcome log.
- `cdp.py` — Chrome DevTools Protocol client (stdlib only) for real DOM
  element click/type with verification; window controls are excluded.
- `platform_win.py` — Windows UI Automation, Chrome profile handling,
  volume, desktop-app launch (app-first routing).
- `screen.py` — screen/profile state, element finding, masked vision fallback.
- `llm.py`, `voice.py`, `keys.py` — free-tier provider failover; keys in
  Windows Credential Manager / DPAPI file, never in the repo or logs.
- `platform_fake.py` + `selftest.py` — simulated Windows/Chrome rig and the
  release gate (`python -m skydost --gate`). Simulation is not live proof.
