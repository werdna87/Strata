"""This fork's identity: every update pointer names werdna87/Strata, the shipped keys include the fork's feed key, and the
version band `9.<minor>.<patch>.<stamp>` says "fork build" in the numbers themselves (the feed's version grammar allows only
digits, so the fork marker has to be one).

Why it matters: an installed Strata whose feed default still names upstream reads upstream's feed on every `strata update`
and would replace the fork's engine with upstream's. `test_release_keys` and `test_feed_aarch64` cover the mechanism; this
covers the fork's choice.
"""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / "tools" / "packaging"))
sys.path.insert(0, str(ROOT))

import fork_identity  # noqa: E402
import make_local_feed  # noqa: E402
from strata_cli import update_cmd  # noqa: E402
from strata_control import feed as feedmod  # noqa: E402
from strata_control import engine_component as ec, signing  # noqa: E402

FORK = "https://github.com/werdna87/Strata"
UPSTREAM_KEY_ID = "5d1bc23abbeffd0d"
FORK_KEY_ID = "f11a3609f6a00253"


class UpdatePointers(unittest.TestCase):
    def test_the_default_feed_is_the_fork_release_folder(self):
        self.assertEqual(update_cmd.DEFAULT_FEED, FORK + "/releases/latest/download/strata-feed.json")

    def test_the_releases_link_in_engine_notices_is_the_fork(self):
        self.assertEqual(ec.RELEASES_URL, FORK + "/releases")

    def test_the_installers_default_to_the_fork(self):
        self.assertEqual(make_local_feed.RELEASE_FEED, FORK + "/releases/latest/download")
        sh = (ROOT.parent / "tools" / "packaging" / "install.sh").read_text(encoding="utf-8")
        ps = (ROOT.parent / "tools" / "packaging" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn(f'STRATA_FEED:-{FORK}/releases/latest/download', sh)
        self.assertIn(f"'{FORK}/releases/latest/download'", ps)
        for name, text in (("install.sh", sh), ("install.ps1", ps)):
            self.assertNotIn("Niko1221/Strata/releases", text, f"{name} still fetches a release from upstream")

    def test_the_source_files_hold_no_upstream_release_pointer(self):
        """The five files above are the runtime pointers; a stray upstream one is a bug waiting to update someone out of the fork."""
        for rel in ("terminal/strata_cli/update_cmd.py", "terminal/strata_control/engine_component.py",
                    "tools/packaging/make_local_feed.py", "tools/packaging/install.sh", "tools/packaging/install.ps1"):
            text = (ROOT.parent / rel).read_text(encoding="utf-8")
            self.assertNotIn("github.com/Niko1221/Strata/releases", text, rel)


class ShippedFeedKeys(unittest.TestCase):
    def test_the_fork_key_ships_beside_the_upstream_one(self):
        with mock.patch.dict(os.environ, {signing.ENV_EXTRA_KEYS: ""}):
            keys = signing.load_trusted_keys()
        self.assertEqual(sorted(keys), sorted([UPSTREAM_KEY_ID, FORK_KEY_ID]))
        self.assertEqual(signing.key_id_of(keys[FORK_KEY_ID]), FORK_KEY_ID)

    def test_a_signature_from_a_shipped_key_verifies_and_a_forged_one_does_not(self):
        """The mechanism the fork key rides in: a public half in `update_keys.json` is enough to verify a feed, and the
        fork's seed is deliberately not in the repo (it is an Actions secret), so this uses a stand-in key shaped the
        same way rather than the real one."""
        k = fx_key()
        with tempfile.TemporaryDirectory() as t:
            trust = Path(t) / "keys.json"
            trust.write_text(json.dumps({"keys": [signing.public_part(k)]}), encoding="utf-8")
            with mock.patch.dict(os.environ, {signing.ENV_EXTRA_KEYS: str(trust)}):
                keys = signing.load_trusted_keys()
        self.assertIn(k["key_id"], keys)
        payload = b'{"schema_version": 1, "sequence": 1}'
        seed = base64.b64decode(k["seed"])
        self.assertTrue(signing.verify_raw(keys[k["key_id"]], payload, signing.sign_raw(seed, payload)))
        self.assertFalse(signing.verify_raw(keys[k["key_id"]], payload, signing.sign_raw(os.urandom(32), payload)))


def fx_key() -> dict:
    return signing.generate_key()


class VersionBand(unittest.TestCase):
    def test_a_fork_version_is_a_legal_feed_version(self):
        v = fork_identity.fork_version("0.1.73")
        self.assertTrue(fork_identity.is_fork_version(v), v)
        self.assertEqual(len(v.split(".")), 4)                      # the feed grammar allows at most four parts
        self.assertEqual(feedmod.version_key(v), (9, 1, 73, int(v.split(".")[3])))

    def test_a_fork_version_outranks_the_upstream_version_of_its_lineage(self):
        up = feedmod.version_key("0.1.73")
        self.assertGreater(feedmod.version_key(fork_identity.fork_version("0.1.73")), up)

    def test_the_stamp_survives_a_read_back_and_refuses_a_foreign_version(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "CMakeLists.txt"
            f.write_text("cmake_minimum_required(VERSION 3.20)\nproject(strata VERSION 0.1.73 LANGUAGES CXX)\n", encoding="utf-8")
            v = fork_identity.fork_version("0.1.73")
            self.assertEqual(fork_identity.stamp(f, v), v)
            self.assertIn(f"project(strata VERSION {v} ", f.read_text(encoding="utf-8"))
            with self.assertRaises(SystemExit):
                fork_identity.stamp(f, "0.1.73")

    def test_the_command_the_ci_stamp_step_runs_succeeds_and_reports_the_version(self):
        """`python tools/packaging/fork_identity.py --version V` is exactly what every CI job calls. It once stamped the
        file and then exited 1 (it re-parsed the version it got back as if it were CMakeLists text), which failed every
        platform job before the build started."""
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "CMakeLists.txt"
            f.write_text("cmake_minimum_required(VERSION 3.20)\nproject(strata VERSION 0.1.73 LANGUAGES CXX)\n", encoding="utf-8")
            v = fork_identity.fork_version("0.1.73")
            out = io.StringIO()
            with redirect_stdout(out):
                rc = fork_identity.main(["--cmake", str(f), "--version", v])
            self.assertEqual(rc, 0, out.getvalue())
            self.assertIn(v, out.getvalue())
            self.assertEqual(fork_identity.parse_upstream(f.read_text(encoding="utf-8")), v)
            check = io.StringIO()
            with redirect_stdout(check):                                    # no --version: derived from the file and now
                rc = fork_identity.main(["--cmake", str(f), "--check"])
            self.assertEqual(rc, 0)
            self.assertTrue(fork_identity.is_fork_version(check.getvalue().strip()), check.getvalue())

    def test_a_stamped_checkout_is_stamped_again_without_loosing_the_lineage(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "CMakeLists.txt"
            v = fork_identity.fork_version("0.1.73")
            f.write_text(f"project(strata VERSION {v} LANGUAGES CXX)\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                again = fork_identity.main(["--cmake", str(f), "--check"])
            self.assertEqual(again, 0)
            self.assertEqual(out.getvalue().strip().split(".")[1:3], ["1", "73"])   # still the 0.1.73 lineage

    def test_engine_package_marks_come_from_the_environment_and_survive_a_scripts_own(self):
        env = {fork_identity.ENV_FORK_ID: fork_identity.FORK_ID}
        self.assertEqual(fork_identity.fork_marks(env, "abc123"),
                         {"build_id": "abc123+werdna87/q4", "notes": fork_identity.engine_notes()})
        own = fork_identity.fork_marks(env, "abc123", build_id="abc123+rocm", notes="AMD rx7900 build: engine, readers")
        self.assertEqual(own["build_id"], "abc123+rocm+werdna87/q4")           # the script's build id is kept, the fork appended
        self.assertTrue(own["notes"].startswith("AMD rx7900 build: engine, readers; "), own["notes"])
        self.assertIn(fork_identity.FORK_ID, own["notes"])
        self.assertEqual(fork_identity.fork_marks({}, "abc123", build_id="x+rocm", notes="n"),
                         {"build_id": "x+rocm", "notes": "n"})                 # upstream or local CI: nothing is added
        self.assertIn("q4_lite", fork_identity.engine_notes("q4_lite"))
        self.assertNotIn("geometry", fork_identity.engine_notes())


class ShapeFeedRouting(unittest.TestCase):
    """An engine built for one model shape (``package_engine.py --shape q4_lite``) is its own component: the feed must
    list it under ``shape_engines``, never under ``engine`` — otherwise ``strata update`` picks it as THE engine and
    replaces the engine the user's running model needs. Found on the fork's first published feed, which had all ten
    q4_lite packages in ``engine``.
    """

    def _package(self, folder: Path, shape: str) -> Path:
        import hashlib
        folder.mkdir(parents=True, exist_ok=True)
        exe = folder / "strata"
        exe.write_bytes(b"#!/bin/sh\necho strata\n")
        exe.chmod(0o755)
        digest = hashlib.sha256(exe.read_bytes()).hexdigest()
        manifest = {"schema_version": 2, "id": ("strata-" + shape.replace("_", "-")) if shape else ec.COMPONENT_ID,
                    "name": ("strata-" + shape.replace("_", "-")) if shape else ec.COMPONENT_ID,
                    "version": "9.1.73.20261204000000", "platform": "linux-x86_64", "backend": "cuda",
                    "variant": "cuda13", "archs": ["sm_120"], "min_driver": {}, "build_id": "abc+werdna87/q4",
                    "entrypoint": "strata", "notes": "werdna87/q4 personal build", "shape": shape,
                    "files": [{"path": "strata", "sha256": digest, "bytes": exe.stat().st_size}]}
        (folder / ec.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
        return folder

    def test_a_shape_engine_goes_to_shape_engines_and_not_to_the_engine_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            feed = root / "feed"
            self._package(root / "pkg-shape", "q4_lite")
            rc = make_local_feed.main(["--out", str(feed), "--keys", str(root / "keys"), "--flat",
                                       "--url", "https://github.com/werdna87/Strata/releases/latest/download",
                                       "--sequence", "1", "--engine", str(root / "pkg-shape")])
            self.assertEqual(rc, 0)
            raw = json.loads((feed / "strata-feed.json").read_text(encoding="utf-8"))
            self.assertNotIn("engine", raw)                                   # nothing for `strata update` to swap
            self.assertEqual(len(raw["shape_engines"]["packages"]), 1)
            self.assertEqual(raw["shape_engines"]["packages"][0]["shape"], "q4_lite")
            # this test signs with a throwaway key, so trust it beside the shipped ones (the fork's real feed verifies
            # with terminal/strata_control/update_keys.json alone — ShippedFeedKeys covers that)
            os.environ["STRATA_UPDATE_TRUSTED_KEYS"] = str(feed / "test-trust.json")
            try:
                doc = feedmod.fetch(str(feed / "strata-feed.json"), signing.load_trusted_keys())
            finally:
                os.environ.pop("STRATA_UPDATE_TRUSTED_KEYS", None)
            self.assertEqual(len(doc.engine), 0)
            self.assertEqual([e.shape for e in doc.shape_engines], ["q4_lite"])
            self.assertEqual(doc.shape_engines[0].url, raw["shape_engines"]["packages"][0]["url"])

    def test_an_engine_with_no_shape_still_populates_the_engine_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            feed = root / "feed"
            self._package(root / "pkg-plain", "")
            rc = make_local_feed.main(["--out", str(feed), "--keys", str(root / "keys"), "--flat",
                                       "--url", "https://github.com/werdna87/Strata/releases/latest/download",
                                       "--sequence", "1", "--engine", str(root / "pkg-plain")])
            self.assertEqual(rc, 0)
            raw = json.loads((feed / "strata-feed.json").read_text(encoding="utf-8"))
            self.assertEqual(len(raw["engine"]["packages"]), 1)
            self.assertNotIn("shape_engines", raw)


class VersionLine(unittest.TestCase):
    def test_dash_dash_version_names_the_fork_after_the_build_number(self):
        out = subprocess.run([sys.executable, str(ROOT / "strata.py"), "--version"], capture_output=True, text=True,
                             check=True, timeout=60).stdout
        self.assertTrue(out.startswith(f"strata "), out)
        self.assertIn("werdna87/q4 fork", out)

    def test_the_terminal_version_follows_the_stamped_cmake_version(self):
        """`version()` reads the archive's VERSION file, else the source's CMakeLists — so a stamped checkout reports 9.x."""
        import strata_cli
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "terminal"
            root.mkdir(parents=True)
            (root.parent / "engine").mkdir()
            v = fork_identity.fork_version("0.1.73")
            (root.parent / "engine" / "CMakeLists.txt").write_text(f"project(strata VERSION {v} LANGUAGES CXX)\n", encoding="utf-8")
            with mock.patch.object(strata_cli, "__file__", str(root / "strata_cli" / "__init__.py")):
                self.assertEqual(strata_cli.version(), v)


if __name__ == "__main__":
    unittest.main()
