#!/usr/bin/env python3
"""fork_identity.py: what makes a build from **werdna87/Strata** recognizably this fork, not upstream Strata.

Three separate things, all read by the packaging scripts so no build step has to remember them:

* **the version band** — `fork_version(upstream)` turns `0.1.73` into `9.1.73.<utc stamp>`. Feed versions must match
  `strata_control.feed._VERSION` (`\\d+\\.\\d+\\.\\d+(?:\\.\\d+)?`), so the fork marker has to be a number, and major `9`
  says it on its own: upstream is `0.x`, so a fork package always compares as newer than the upstream release of the
  same lineage. `strata update` therefore never offers an upstream engine over a fork install, and `setup.py`'s
  `MIN_ENGINE` floor is passed.
* **the stamp** — `stamp(cmake_file, version)` rewrites `engine/CMakeLists.txt`'s `project(strata VERSION …)` in the CI
  checkout only. That one line feeds the engine binary's `STRATA_VERSION`, `package_terminal._source_version()` (the
  archive's `VERSION` file, which `strata --version` prints) and the release tag, so binary, package and tag cannot
  disagree.
* **the manifest marks** — `STRATA_FORK_ID` and `STRATA_ENGINE_NOTES`, which `package_engine.py` picks up as defaults,
  land in every `engine-component.json` (`build_id`, `notes`) and are what `strata components` shows.

Nothing here is pushed anywhere: the fork is the only place these apply.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path
from typing import Mapping

#: The fork's mark, as shown in manifests, the Terminal's `--version` line and release notes.
FORK_ID = "werdna87/q4"
ENV_FORK_ID = "STRATA_FORK_ID"
ENV_ENGINE_NOTES = "STRATA_ENGINE_NOTES"

#: The major version this fork publishes. Upstream Strata is 0.x, so 9 is both unmistakable and newer than anything
#: upstream can offer for the same lineage (`strata update` picks the highest fitting package).
FORK_MAJOR = 9

_PROJECT_VERSION = re.compile(r"(project\s*\([^)]*?\bVERSION\s+)([0-9]+(?:\.[0-9]+)+)")
_FORK_VERSION = re.compile(r"^9\.\d+\.\d+\.\d{8,14}$")


def parse_upstream(text: str) -> str:
    """The `project(... VERSION x.y.z ...)` number of a CMakeLists text (the fork's own included)."""
    m = _PROJECT_VERSION.search(text)
    if not m:
        raise SystemExit("no `project(... VERSION n.n.n ...)` line to read")
    return m.group(2)


def lineage(version: str) -> tuple[str, str]:
    """(minor, patch) of an upstream version, e.g. `0.1.73` -> ("1", "73"); fewer parts fills zeros."""
    parts = version.split(".")
    while len(parts) < 3:
        parts.append("0")
    return parts[1], parts[2]


def fork_version(upstream: str, when: dt.datetime | None = None) -> str:
    """`0.1.73` -> `9.1.73.<UTC yyyymmddhhmmss>`: this fork's build of that upstream lineage.

    The stamp is the build time, so every run is newer than the last (feeds need a strictly rising version and
    sequence) and a person can read when it was built. Four numeric parts is the most a feed version may have.
    """
    when = when or dt.datetime.now(dt.timezone.utc)
    minor, patch = lineage(upstream)
    return f"{FORK_MAJOR}.{minor}.{patch}.{when.strftime('%Y%m%d%H%M%S')}"


def is_fork_version(version: str) -> bool:
    return bool(_FORK_VERSION.fullmatch(version or ""))


def stamp(cmake_file: Path, version: str) -> str:
    """Rewrite the checkout's `engine/CMakeLists.txt` to `version` and return what it now says.

    CI-only: the commit is never amended. Runs before the build, so the binary, the package manifest and the Terminal
    archive all take the fork version from the same edited file.
    """
    if not is_fork_version(version):
        raise SystemExit(f"--version {version!r} is not a fork version (expected 9.<minor>.<patch>.<utc stamp>)")
    path = Path(cmake_file)
    text = path.read_text(encoding="utf-8")
    new, hits = _PROJECT_VERSION.subn(lambda m: m.group(1) + version, text, count=1)
    if not hits:
        raise SystemExit(f"{path}: no `project(... VERSION …)` line to stamp")
    path.write_text(new, encoding="utf-8")
    return parse_upstream(new)


def engine_notes(geometry: str = "") -> str:
    """The `notes` line for a fork package's manifest, naming the geometry it was compiled for."""
    return f"{FORK_ID} personal build" + (f", geometry {geometry}" if geometry else "") + " (not upstream Strata)"


def build_id(commit_short: str) -> str:
    """`build_id` for a fork package: the source commit plus the fork's own mark."""
    return f"{commit_short}+{FORK_ID}"


def fork_marks(env: dict, commit: str, build_id: str | None = None, notes: str | None = None) -> dict:
    """`build_id` and `notes` for a package manifest, marked as this fork's build.

    A build script may pass its own (`--build-id "<commit>+rocm"`, `--notes "AMD rx7900 build: …"`): those are kept and
    the fork's mark is appended to what does not already name it, so every package says where it came from without
    editing every packaging script. An empty environment (upstream CI, a local build) changes nothing at all.
    """
    fork = (env.get(ENV_FORK_ID) or "").strip()
    bid = build_id if build_id is not None else commit
    nts = notes if notes is not None else (env.get(ENV_ENGINE_NOTES) or "")
    if fork:
        if fork not in bid:
            bid = f"{bid}+{fork}"
        if fork not in nts:
            nts = (nts + "; " if nts else "") + engine_notes()
    return {"build_id": bid, "notes": nts}


def main(argv: list[str]) -> int:
    ap = __import__("argparse").ArgumentParser(description="Stamp this fork's version into engine/CMakeLists.txt")
    ap.add_argument("--cmake", type=Path, default=Path(__file__).resolve().parents[2] / "engine" / "CMakeLists.txt",
                    help="the engine CMakeLists.txt to stamp (default: this checkout's)")
    ap.add_argument("--version", default=None, help="a fork version to write; default: derived from the file and now")
    ap.add_argument("--check", action="store_true", help="print what the version would be, change nothing")
    a = ap.parse_args(argv)
    base = parse_upstream(a.cmake.read_text(encoding="utf-8"))
    if is_fork_version(base):
        base = f"0.{lineage(base)[0]}.{lineage(base)[1]}"      # already stamped: keep the lineage it came from
    version = a.version or fork_version(base)
    if a.check:
        print(version)
        return 0
    print(f"{a.cmake}: version {stamp(a.cmake, version)}")      # stamp returns the version it wrote, not the file text
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
