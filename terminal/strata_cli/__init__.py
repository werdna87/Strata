"""Terminal clients for the shared Strata server."""
import sys
if sys.platform == "win32":
    # CPython 3.12's WMI helper (_wmi, behind platform.system() / uname()) takes an access violation in a worker thread when WMI refuses the
    # account (0x80041003) and the caller has already gone (DIAG-WINHOST-0216). Without _wmi, platform uses the registry and the environment.
    sys.modules["_wmi"] = None

import re
from pathlib import Path

SCHEMA_VERSION = 1

#: The version people are told: the Strata app's own (app/desktop/src-tauri/Cargo.toml `version`; tests/terminal/test_tuiqa_version.py keeps the
#: two equal, except for a Terminal-only release such as 0.2.3.1 or 0.2.4, whose app stays 0.2.3). `version()` below is the files' build number, which the engine-compatibility checks compare, so it stays numeric.
PRODUCT_VERSION = "0.2.25"

#: This checkout is **werdna87's fork** of Strata, not upstream Niko1221/Strata. The same string marks the engine packages
#: (`tools/packaging/package_engine.py` reads `STRATA_FORK_ID` into `build_id` and `STRATA_ENGINE_NOTES` into `notes`), the
#: feed the updater reads by default (`strata_cli/update_cmd.py: DEFAULT_FEED`) and the release tags CI publishes
#: (`v9.<upstream minor>.<upstream patch>.<utc stamp>`), so a fork build is never mistaken for the original.
FORK = "werdna87/q4"
FORK_LABEL = f"{FORK} fork"


def version() -> str:
    """The terminal's version: the VERSION file of an archive, else the source tree's CMake project version."""
    root = Path(__file__).resolve().parents[1]
    try:
        text = (root / "VERSION").read_text(encoding="utf-8").strip()
        if text:
            return text
    except OSError:
        pass
    try:
        m = re.search(r"^\s*project\([^)]*?VERSION\s+([0-9]+(?:\.[0-9]+)+)",
                      (root / "CMakeLists.txt" if (root / "CMakeLists.txt").is_file() else root.parent / "engine" / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
        if m:
            return m.group(1)
    except OSError:
        pass
    return "unknown"
