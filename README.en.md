# ModAVDKernelSU

[简体中文](README.md) | **English**

Builds `kernelsu.ko` for ModAVD's Android 14 API 34 Google APIs x86_64 r14 and Android 17 API 37 Google APIs x86_64 r08 images. Their kernel releases are `6.1.23-android14-4-00257-g7e35917775b8-ab9964412` (KMI `android14-6.1`) and `6.12.81-android16-6-g4f69fc7b210c-ab16167562` (KMI `android16-6.12`). A generic prebuilt module for the same KMI is not guaranteed to load on these kernels.

`targets.json` pins the Google kernel SHA-256, kernel source commit, KernelSU source commit, and DDK image digest. The build verifies `kernel-ranchu` and the Android CI manifest, then fetches the exact source with Git. The container prepares the kernel using its `IKCONFIG` and verifies the module name and full kernel release in the resulting ELF's `.modinfo`.

| Target | System image | Kernel | KMI | KernelSU | Patches from this repository |
|---|---|---|---|---|---|
| `a14-api34-6.1` | `x86_64-34_r14.zip` | `6.1.23-android14-4-00257-g7e35917775b8-ab9964412` | `android14-6.1` | `v3.3.1` | all four |
| `a17-api37-6.12` | `x86_64-37.0_r08.zip` | `6.12.81-android16-6-g4f69fc7b210c-ab16167562` | `android16-6.12` | `v3.3.2` | `disable-module-unload`, `observer-release-mount-reference` |

- `x86_64-seccomp-skip.patch` preserves the kernel's decision to skip a system call when the call number is read again. Listed only for `a14-api34-6.1`; KernelSU v3.3.2 already contains the same change.
- `x86_64-do_syscall_64-fallback.patch` selects the compatibility entry when r14 lacks `x64_sys_call`. It applies after the first patch. Also listed only for `a14-api34-6.1`; KernelSU v3.3.2 already contains the same change.
- `disable-module-unload.patch` disables live unloading. In-flight system calls may return to module code. Shut down the guest normally to remove the module. Used by both targets.
- `observer-release-mount-reference.patch` stops the package observer from pinning the `/data` mount. KernelSU watches `/data/system` to update its package list. It used to hold a path reference to that directory for as long as the watch existed, so `/data` could not be unmounted at shutdown: shutdown waited for the unmount timeout and was slower, and the next boot replayed the ext4 journal and ran a full check (ModAVD/ModAVD#309). The patch keeps the watch but releases the path reference right after registering it; the `fsnotify` mark holds the inode. Used by both targets.

Use Docker, Python 3, and Git on Linux x86_64. Prepare a full KernelSU clone containing the configured `ksu_commit` and pass the target ID, checkout path, and working directory to `build-target.sh`. Outputs are in `<target ID>/out` under that directory. The log includes the module SHA-256 and vermagic.

PR builds validate changes. While `lkm_sha256` and `lkm_size` are not pinned in `targets.json`, the build uploads its output as an artifact named `UNVERIFIED-candidate-<target ID>-<short commit hash>`, kept for 5 days, for device testing only. It is not a release. ModAVDManager never downloads a candidate, and its UI cannot import one. For device testing, import it with `modavd components import-ksu <file or folder> --lkm-sha256 <SHA-256>`, which explicitly trusts that digest. The release artifact, `verified-ksu-lkm-<target ID>`, is uploaded only by a manual build on the official repository's `main`, and only when the output matches both the pinned size and SHA-256. The module is excluded from the installer. See [THIRD_PARTY.md](THIRD_PARTY.md) for corresponding source and licensing.

## Release tag and file name

The module is released together with the ModAVD package, and its tag follows the package.

- Tag: `v0.N.P`, the version of the ModAVD package that ships this module. A tag is made only in a release where `main` has new commits since the last release and `targets.json` on `main` pins the module (`tools/pubrel/chain-components.ps1` in ModAVD decides this at freeze); otherwise the package keeps the previous tag and nothing is released again.
- File name, unchanged: `<target ID>_kernelsu-<ksu_version>_kernelsu.ko`, the same name as the file in the `verified-` artifact, for example `a14-api34-6.1_kernelsu-v3.3.1_kernelsu.ko` or `a17-api37-6.12_kernelsu-v3.3.2_kernelsu.ko`. The upstream KernelSU version stays in the file name. Each target also has `<target ID>.env` (its build inputs), and one `SHA256SUMS.txt` covers all `.ko` files.
- The existing `v3.3.1-a14-6.1` was released under the old rule (`<ksu_version>-a<Android version>-<kernel major.minor>`) and stays as it is. The old rule gives the same tag when only the patches change and the KernelSU version does not, and Release assets cannot be replaced, so the rule was changed.

The tag, file name, size, and SHA-256 that ModAVDManager downloads are pinned in the manager's `internal/kernelsu/profile.go`: a new tag means changing them on the manager's release branch for that version (in the same step as its version number), and they ship with the package.

## How maintainers publish a new version

1. When changing build inputs (`targets.json`, patches, scripts), reset `lkm_sha256` and `lkm_size` to `null` and open a PR. Once the PR build passes, download the `UNVERIFIED-candidate-…` artifact from that run's Actions page. The step summary shows its size and SHA-256. A change users can see also adds a [`changelog.d`](changelog.d/README.md) file in the same PR.
2. Validate the candidate on a disposable instance of the matching image (r14 for a14, 37.0 r08 for a17). Import it with `modavd components import-ksu <extracted .ko or folder> --lkm-sha256 <SHA-256 from the step summary>`, then check that it loads, its vermagic is the full kernel release, unloading returns EBUSY, and the guest boots and shuts down normally.
3. Once it passes, copy the size and SHA-256 from the step summary into `lkm_size` and `lkm_sha256` in `targets.json` and open a PR. That PR build checks both the size and the digest and fails on a mismatch. When possible, confirm the digest with an independent build.
4. After merging, wait for the package release; the module is not released on its own. **Only targets whose pins are not `null` and are merged into `main` count as validated and can be released.** Targets still pinned to `null` are not released, and the package keeps the previous tag.

The ModAVD release script releases the module as part of the package release; Releases are not created by hand:

1. The script tags the `main` commit `v0.N.P`.
2. The tag triggers [`release.yml`](.github/workflows/release.yml). It checks that the tag is `v0.N.P` and the commit is on `main`; skips targets pinned to `null` (and fails if all are); builds the modules with the same build workflow as above and compares them with the size and SHA-256 in `targets.json`; writes `SHA256SUMS.txt`; and creates a **draft** Release. If the tag already has a Release (draft or published), it fails instead of overwriting it.
3. After the maintainer approves the package release, the script publishes the draft, then the package.

For a standalone release artifact (for example to recheck on a device), you can still run the build manually on `main` (Actions → Build KernelSU LKM → Run workflow) to get the `verified-ksu-lkm-<target ID>` artifact, kept for 14 days.

## Upgrading existing instances

Upgrade to a ModAVD release that pins the new KernelSU module. Shut down any instances using KernelSU normally, then download the new components from **PC Check** or run `modavd components fetch --kernelsu`.

- From the CLI, run `modavd ksu <i> install` for each affected instance to rebuild its ramdisk.
- In the Manager, select **Remove KernelSU**, leave data cleanup unchecked, then select **Enable KernelSU**.

Re-enabling KernelSU reinstalls the bundled `meta-overlayfs`. The bundled installer copies the existing `modules.img`, preserving the module contents stored in that image. Back up any custom settings or scripts in the `meta-overlayfs` directory first, because reinstalling replaces that directory.

Once the cached module changes, its checksum no longer matches the record for the old ramdisk, so the instance uses the stock ramdisk until it is rebuilt.

## License and sources

Scripts and configuration are Apache-2.0. KernelSU patches are GPL-2.0-only. See [LICENSE](LICENSE) for the full terms. The x86_64 AVD build approach draws on [avd-kernelsu-x86_64-MultiSU](https://github.com/imkamaran/avd-kernelsu-x86_64-MultiSU). `x86_64-seccomp-skip.patch` and `x86_64-do_syscall_64-fallback.patch` are taken from the `patches/` directory of [avd-kernelsu-x86_64](https://github.com/leemikepop/avd-kernelsu-x86_64) at commit `d82e42733f08a03220dbbe72d7d998c162ca74d6` and are licensed GPL-2.0-only. avd-kernelsu-x86_64-MultiSU is a fork of it and has the same two files at commit `c4c5f421ba74b58b49d0a9f47fed2da97a836e8c`. Their content is unchanged; only a source note was added at the top of each file.
