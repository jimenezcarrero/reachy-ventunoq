# M1 dependencies (2026-10-28 ~20:10 CET)

Label: install **observed**; nothing run against the robot.

- Closure resolved from upstream/conversation_app/uv.lock (app b731ea1) for linux/aarch64/CPython 3.12 with
  pumpkin/tools/lock_closure.py -> closure.jsonl: 86 packages (dev group excluded), 83.0 MB, all sha256 from the lock.
- Download: 86 files, 0 hash mismatches, 49.1 s -> pumpkin/wheelhouse (80 MB). Sdists: PyGObject 3.46.0, pycairo 1.29.0.
- venv: pumpkin/.venv (python3.12.3, pip 24.0). 84 wheels installed with `--no-index --no-deps` in 21 s; 319 MB.
  `pip check`: only `reachy-mini 1.12.0 requires pygobject` missing (needs owner apt: libgirepository1.0-dev,
  libcairo2-dev, pkg-config).
- App source: not built/installed; `.venv/.../pumpkin-upstream-app.pth` points at upstream/conversation_app/src (pinned,
  unmodified). Built-in profiles resolve from the source checkout. Import reaches `gi` and stops there (expected).
- Disk after: 5.9 GB free.
