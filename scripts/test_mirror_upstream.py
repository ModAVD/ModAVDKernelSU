from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mirror_upstream as mirror


class MirrorUpstreamTests(unittest.TestCase):
    def sample(self):
        names = [
            *mirror.EXACT_FILES,
            "KernelSU_v3.3.2_32767-release.apk",
            "ksuinit-aarch64",
            "lkm-aarch64-android16-6.12_kernelsu.ko",
        ]
        return {
            "tag_name": "v3.3.2",
            "prerelease": False,
            "draft": False,
            "assets": [
                {"name": name, "state": "uploaded", "size": 1, "digest": "sha256:" + "a" * 64}
                for name in names
            ],
        }

    def test_selects_exact_x86_64_assets_and_current_apk(self):
        tag, assets = mirror.select_release(self.sample())
        self.assertEqual("v3.3.2", tag)
        self.assertEqual({*mirror.EXACT_FILES, "KernelSU_v3.3.2_32767-release.apk"}, assets.keys())

    def test_rejects_not_final_or_wrong_version(self):
        for field in ("draft", "prerelease"):
            release = self.sample()
            release[field] = True
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "final upstream"):
                mirror.select_release(release)
        with self.assertRaisesRegex(ValueError, "matching final upstream"):
            mirror.select_release(self.sample(), "v3.3.1")

    def test_missing_wrong_architecture_and_ambiguous_apk_fail(self):
        release = self.sample()
        release["assets"] = [asset for asset in release["assets"] if asset["name"] != mirror.EXACT_FILES[-1]]
        with self.assertRaisesRegex(ValueError, "Missing"):
            mirror.select_release(release)
        release = self.sample()
        release["assets"].append({
            "name": "KernelSU_v3.3.2_32768-release.apk", "state": "uploaded", "size": 1,
        })
        with self.assertRaisesRegex(ValueError, "one manager APK"):
            mirror.select_release(release)

    def test_digest_and_valid_size_required_in_metadata(self):
        for bad in ({"digest": None}, {"digest": 1}, {"digest": "sha256:bad"}, {"size": 0}, {"size": True}):
            release = self.sample()
            release["assets"][0].update(bad)
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "metadata"):
                mirror.select_release(release)

    def test_prepare_distinguishes_draft_published_and_orphan_tag(self):
        tag = "upstream-v3.3.2"
        for drafts, has_ref, expected in (([], False, True), ([True], False, True), ([False], True, False)):
            with self.subTest(drafts=drafts), patch.object(
                mirror, "releases_for_tag", return_value=[{"draft": draft} for draft in drafts]
            ), patch.object(mirror, "tag_exists", return_value=has_ref):
                self.assertIs(mirror.should_prepare(tag), expected)
        with patch.object(mirror, "releases_for_tag", return_value=[]), patch.object(
            mirror, "tag_exists", return_value=True
        ), self.assertRaisesRegex(ValueError, "without a published release"):
            mirror.should_prepare(tag)

    def test_publish_preflight_deletes_only_rechecked_unpublished_draft(self):
        tag = "upstream-v3.3.2"
        draft = {"id": 42, "tag_name": tag, "draft": True, "published_at": None}
        env = {"GITHUB_REPOSITORY": mirror.MIRROR, "GITHUB_REF": "refs/heads/main"}
        for existing, current, expected in (
            ([], draft, True), ([draft], draft, True),
            ([draft], {**draft, "draft": False}, None),
            ([draft], {**draft, "tag_name": "upstream-v9.9.9"}, None),
            ([draft, {**draft, "draft": False}], draft, False),
            ([draft, {**draft, "id": 43}], draft, None),
        ):
            with self.subTest(existing=existing, current=current), patch.dict(os.environ, env), patch.object(
                mirror, "releases_for_tag", return_value=existing
            ), patch.object(mirror, "tag_exists", return_value=False), patch.object(
                mirror, "output", return_value=json.dumps(current)
            ), patch.object(mirror.subprocess, "run") as run:
                if expected is None:
                    with self.assertRaises(ValueError):
                        mirror.publish_preflight(tag)
                else:
                    self.assertIs(mirror.publish_preflight(tag), expected)
                if existing == [draft] and current == draft:
                    run.assert_called_once_with(
                        ["gh", "api", "--hostname", "github.com", "-X", "DELETE",
                         f"repos/{mirror.MIRROR}/releases/42"], check=True,
                    )
                else:
                    run.assert_not_called()

    def test_asset_hash_and_size_must_match(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ksuinit-x86_64"
            path.write_bytes(b"asset")
            digest = "sha256:" + hashlib.sha256(b"asset").hexdigest()
            mirror.verify_asset(path, {"size": 5, "digest": digest})
            with self.assertRaisesRegex(ValueError, "size mismatch"):
                mirror.verify_asset(path, {"size": 6, "digest": None})
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                mirror.verify_asset(path, {"size": 5, "digest": "sha256:" + "0" * 64})


if __name__ == "__main__":
    unittest.main()
