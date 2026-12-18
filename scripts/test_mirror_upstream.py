from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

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
