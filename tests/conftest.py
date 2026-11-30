"""Kit v12 race guard (FLEET-COMMON 16 d): a suite that changes live state
(ops/loop/control, moon_sync_inbox, moon_sync_outbox) fails. EW code reads no
environment variable to locate a runtime root (roots resolve from the repo
path), so env_roots is empty.

Plan 097: the tier guard (tests/ew_tiers.py) - markers slow / server / git,
`--fast` deselects slow and git tests, and an unmarked test that spawns git or
binds a socket fails.

Kit v14 3.4: FLEET_SIDECAR_ROOT is pinned to "" (off) for the whole suite, so
fleet_lanes.worktree_path() never reads the machine variable.

zoneflake: the loop tick rewrites watched control files mid-suite; the files
it owns (tests/ew_live_state.py TICK_OWNED) go in the kit's extra_ignore.

Plan 150: the host guard (tests/ew_hermetic.py) - no test reads the host's
config/local.json or live market cache, or opens a non-loopback URL."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ops" / "fleet_kit"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ew_hermetic  # noqa: E402
import ew_live_state  # noqa: E402
import ew_tiers  # noqa: E402
import fleet_test_guard  # noqa: E402

os.environ["FLEET_SIDECAR_ROOT"] = ""  # empty value = off (process env wins)

fleet_test_guard.install(globals(), root=Path(__file__).resolve().parents[1], env_roots={},
                         extra_ignore=ew_live_state.TICK_OWNED)
ew_tiers.install(globals())
ew_hermetic.install(globals())
