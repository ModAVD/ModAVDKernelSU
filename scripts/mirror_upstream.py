# SPDX-License-Identifier: Apache-2.0
"""Mirror selected files from a public KernelSU release without executing them."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from component_release import sum_assets, version_parts


UPSTREAM = "tiann/KernelSU"
MIRROR = "ModAVD/ModAVDKernelSU"
EXACT_FILES = (
    "ksuinit-x86_64",
    "ksud-x86_64-linux-android",
    "lkm-x86_64-android16-6.12_kernelsu.ko",
)


def output(*args: str) -> str:
    return subprocess.check_output(args, encoding="utf-8").strip()


def select_release(data: dict, expected: str | None = None) -> tuple[str, dict]:
    tag = data["tag_name"]
    if not tag.startswith("v"):
        raise ValueError(f"Unexpected upstream tag: {tag!r}")
    version_parts(tag[1:])
    if (expected is not None and tag != expected) or data["draft"] or data["prerelease"]:
        raise ValueError(f"Expected a matching final upstream release, not {tag!r}.")
    apk_pattern = re.compile(rf"KernelSU_{re.escape(tag)}_[0-9]+-release\.apk")
    apks = [asset["name"] for asset in data["assets"] if apk_pattern.fullmatch(asset["name"])]
    if len(apks) != 1:
        raise ValueError(f"Expected one manager APK in {tag}, found {len(apks)}.")
    selected = {}
    for name in (*EXACT_FILES, apks[0]):
        matches = [asset for asset in data["assets"] if asset["name"] == name]
        if len(matches) != 1 or matches[0]["state"] != "uploaded":
            raise ValueError(f"Missing, duplicate, or unfinished asset: {name}")
        asset = matches[0]
        size, digest = asset["size"], asset.get("digest")
        if type(size) is not int or size <= 0 or (
            digest is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
        ):
            raise ValueError(f"Invalid asset metadata: {name}")
        selected[name] = {"size": size, "digest": digest}
    return tag, selected


def verify_asset(path: Path, expected: dict) -> None:
    if path.stat().st_size != expected["size"]:
        raise ValueError(f"Upstream asset size mismatch: {path.name}")
    if expected["digest"] is not None:
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if f"sha256:{digest}" != expected["digest"]:
            raise ValueError(f"Upstream asset digest mismatch: {path.name}")


def already_mirrored(tag: str) -> bool:
    refs = output("git", "ls-remote", "--tags", "--refs", "origin", f"refs/tags/{tag}")
    releases = output(
        "gh", "api", "--paginate", f"repos/{MIRROR}/releases?per_page=100", "--jq", ".[].tag_name"
    ).splitlines()
    return bool(refs) or tag in releases


def main() -> None:
    if os.environ["GITHUB_REF"] != "refs/heads/main":
        raise ValueError("Dispatch the mirror on main.")
    version = os.environ.get("UPSTREAM_VERSION", "")
    expected = None
    if version:
        version = version.removeprefix("v")
        version_parts(version)
        expected = f"v{version}"
    path = f"tags/{expected}" if expected else "latest"
    release = json.loads(output("gh", "api", f"repos/{UPSTREAM}/releases/{path}"))
    tag, assets = select_release(release, expected)
    mirror_tag = f"upstream-{tag}"
    if already_mirrored(mirror_tag):
        print(f"{mirror_tag} already exists; no upload.")
        return

    commit = output("gh", "api", f"repos/{UPSTREAM}/commits/tags/{tag}", "--jq", ".sha")
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError(f"Cannot resolve {tag} to an upstream commit.")
    transfer = Path(os.environ["RUNNER_TEMP"]) / "mirror"
    dist = transfer / "dist"
    dist.mkdir(parents=True)
    subprocess.run(
        [
            "gh", "release", "download", tag, "--repo", f"github.com/{UPSTREAM}",
            "--dir", str(dist),
            *[arg for name in assets for arg in ("--pattern", name)],
        ],
        check=True,
    )
    for name, metadata in assets.items():
        verify_asset(dist / name, metadata)
    archive = f"KernelSU-{tag}.tar.gz"
    with (dist / archive).open("xb") as file:
        # Resolve the selected release tag first, then fetch the archive by its commit.
        subprocess.run(["gh", "api", f"repos/{UPSTREAM}/tarball/{commit}"], stdout=file, check=True)
    subprocess.run(["gzip", "-t", str(dist / archive)], check=True)
    sum_assets(dist, [*assets, archive])
    notes = (
        f"上游 [KernelSU {tag}](https://github.com/{UPSTREAM}/releases/tag/{tag}) 的镜像；"
        "包含上游通用模块，不是 ModAVD 针对 AVD 编译的模块。\n\n"
        f"Mirror of upstream [KernelSU {tag}](https://github.com/{UPSTREAM}/releases/tag/{tag}); "
        "includes the upstream generic module, not ModAVD's AVD build.\n\n"
        f"Source / 源码： [{commit}](https://github.com/{UPSTREAM}/tree/{commit}).\n"
    )
    (transfer / "notes.md").write_bytes(notes.encode("utf-8"))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as outputs:
        outputs.write(f"tag={mirror_tag}\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from error
