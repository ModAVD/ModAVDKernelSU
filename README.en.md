# ModAVDKernelSU

[简体中文](README.md) | **English**

Builds `kernelsu.ko`, the KernelSU kernel module used by ModAVD. The module for Android 17 ships in the ModAVD package. The one for old Android 14 instances is downloaded on the manager's Components page. The modules are built for the kernels of the system images and carry the patches below; ModAVD does not use the generic upstream module.

`targets.json` pins the Google kernel SHA-256, kernel source commit, KernelSU source commit, and DDK image digest. The build verifies `kernel-ranchu` and the Android CI manifest, then fetches the exact source with Git. The container prepares the kernel using its `IKCONFIG` and verifies the module name and full kernel release in the resulting ELF's `.modinfo`.

| Target | System image | Kernel | KMI | KernelSU | Patches from this repository |
|---|---|---|---|---|---|
| `a14-api34-6.1` | `x86_64-34_r14.zip` | `6.1.23-android14-4-00257-g7e35917775b8-ab9964412` | `android14-6.1` | `v3.3.1` | the four other than `x86_64-ibt-static-calls` |
| `a17-api37-6.12` | `x86_64-37.0_r08.zip` | `6.12.81-android16-6-g4f69fc7b210c-ab16167562` | `android16-6.12` | `v3.3.2` | `disable-module-unload`, `observer-release-mount-reference`, `x86_64-ibt-static-calls` |

- `x86_64-seccomp-skip.patch` preserves the kernel's decision to skip a system call when the call number is read again. Listed only for `a14-api34-6.1`; KernelSU v3.3.2 already contains the same change.
- `x86_64-do_syscall_64-fallback.patch` selects the compatibility entry when r14 lacks `x64_sys_call`. It applies after the first patch. Also listed only for `a14-api34-6.1`; KernelSU v3.3.2 already contains the same change.
- `disable-module-unload.patch` disables live unloading. In-flight system calls may return to module code. Shut down the guest normally to remove the module. Used by both targets.
- `observer-release-mount-reference.patch` stops the package observer from pinning the `/data` mount. KernelSU watches `/data/system` to update its package list. It used to hold a path reference to that directory for as long as the watch existed, so `/data` could not be unmounted at shutdown: shutdown waited for the unmount timeout and was slower, and the next boot replayed the ext4 journal and ran a full check (ModAVD/ModAVD#309). The patch keeps the watch but releases the path reference right after registering it; the `fsnotify` mark holds the inode. Used by both targets.
- `x86_64-ibt-static-calls.patch` fixes a guest kernel crash, and an endless reboot loop, as soon as the module loads in a guest with IBT (Indirect Branch Tracking) on (ModAVD/ModAVD#1045). With IBT, an indirect call must land on an `ENDBR` instruction. At boot the kernel erases the `ENDBR` of every function it never calls indirectly, and static functions may have none at all. The module took the addresses of such functions from kallsyms and called them through function pointers, which raised `Missing ENDBR`. The patch turns these calls into static calls, which are direct calls at run time and are not checked, so IBT stays on in the guest. Taken from [KernelSU#4116](https://github.com/tiann/KernelSU/pull/4116), not yet merged upstream. The module still crashes a kernel that uses FineIBT (`cfi=fineibt` on the kernel command line, or a later image that turns it on by default). The pinned image uses kCFI; check this again when changing the image. Listed only for `a17-api37-6.12`.

Use Docker, Python 3, and Git on Linux x86_64. Prepare a full KernelSU clone containing the configured `ksu_commit` and pass the target ID, checkout path, and working directory to `build-target.sh`. Outputs are in `<target ID>/out` under that directory. The log includes the module SHA-256 and vermagic.

What a PR build produces depends on `targets.json`:

- The target has no pinned `lkm_sha256` and `lkm_size` yet: the build uploads a candidate module, `UNVERIFIED-candidate-<target ID>-<short commit hash>`, kept for 5 days, for [device testing](#how-maintainers-publish-a-new-version).
- The target is pinned: the build checks the size and SHA-256 and fails on a mismatch. A manual build on the organization's `main` or a release tag uploads `verified-ksu-lkm-<target ID>`.

See [THIRD_PARTY.md](THIRD_PARTY.md) for corresponding source and licensing.

## Release tag and file name

The module has its own version, independent of the full ModAVD package. Bump minor for any `feat` or `remove`, patch for `fix` or `change` only, and major only at a maintainer's direction.

- Final tags are `vX.Y.Z`. Module filenames remain `<target ID>_kernelsu-<ksu_version>_kernelsu.ko`, for example `a17-api37-6.12_kernelsu-v3.3.2_kernelsu.ko`. The upstream version stays in the filename. A release also includes each target's `.env` and one `SHA256SUMS.txt` covering all other assets.
- Published tags and releases are not changed. The tag, filename, size and SHA-256 that the manager uses are pinned in ModAVDManager's `internal/kernelsu/profile.go`. Update them in a separate manager PR when adopting a new module.

## How maintainers publish a new version

1. When changing build inputs (`targets.json`, patches, scripts), reset `lkm_sha256` and `lkm_size` to `null` and open a PR. Once the PR build passes, download the `UNVERIFIED-candidate-…` artifact from that run's Actions page. The step summary shows its size and SHA-256. A change users can see also adds a [`changelog.d`](changelog.d/README.md) file in the same PR.
2. Install the candidate on a disposable test instance and check that it loads, its vermagic is the full kernel release, unloading returns EBUSY, and the guest boots and shuts down normally.
   - Android 17 (image 37.0 r08): the manager checks the module against a size and SHA-256 compiled into it. In ModAVDManager's `internal/kernelsu/profile.go`, change these two values of `kernelsu.ko` in `WindowsX64API37Profile` to those of the candidate and build a manager for the test. Then rename the candidate to `kernelsu.ko` and replace the file of that name in `sdk\emulator\engine-next\kernelsu\<KernelSU version>\<KMI>\` under the test root.
   - Android 14 (image r14): import it with `modavd components import-ksu <extracted .ko or folder> --lkm-sha256 <SHA-256 from the step summary>`.
3. Once it passes, copy the size and SHA-256 from the step summary into `lkm_size` and `lkm_sha256` in `targets.json` and open a PR. That PR build checks both the size and the digest and fails on a mismatch. When possible, confirm the digest with an independent build.
4. **Only targets already pinned by both size and SHA-256 are released.** With Write access, after merging the pins to the organization repository's `main`, push the new tag from that commit: `git tag vX.Y.Z && git push origin vX.Y.Z`, replacing `vX.Y.Z`. There is no version file to bump. Check the changelog fragments first; do not make a draft Release to create the tag.
5. CI skips unpinned targets (and fails if none can ship), rebuilds the others, and verifies both size and SHA-256. It generates bilingual notes from new `changelog.d/` fragments since the last tag and creates the final release. No draft, manual tag, or precommitted checksum is needed.

For a standalone release artifact (for example to recheck on a device), you can still run the build manually on `main` (Actions → Build KernelSU LKM → Run workflow) to get the `verified-ksu-lkm-<target ID>` artifact, kept for 14 days.

`gh release create` first creates a draft while uploading assets. If an upload fails and leaves that draft behind, delete only the draft Release (keep the existing tag), then retry the workflow.

## Upstream KernelSU mirror

[Mirror upstream KernelSU](.github/workflows/mirror-upstream.yml) checks the latest final release of `tiann/KernelSU` daily. You can also dispatch it on the organization's `main` for a specific upstream version. An existing `upstream-vX.Y.Z` is never overwritten. The mirror retains the upstream filenames for x86_64 `ksuinit`, Android `ksud`, the generic android16-6.12 LKM, and the manager APK, and adds a source archive for that upstream tag and `SHA256SUMS.txt`.

The `kernelsu.ko` used by ModAVD is built by this repository; it is not the generic LKM in the mirror. A mirror is not marked latest. The `ksu-src-*` releases hold the upstream KernelSU source that the modules are built from.

## Switching old Android 14 instances to a new module

Android 17 instances need nothing: the module is updated with the package and takes effect on the next cold boot. For everything about KernelSU on old Android 14 instances, see [Archive: KernelSU](https://modavd.github.io/en/archive/kernelsu) on the documentation site. After updating to a ModAVD package that pins a new module:

1. Shut down normally. If you changed settings or scripts in the `meta-overlayfs` directory, back them up first: enabling KernelSU again replaces that directory.
2. Download the new components in the manager under Components → Optional components → KernelSU, or run `modavd components fetch --kernelsu`.
3. On the instance's KernelSU page, click "Turn off KernelSU" and leave "Also delete the KernelSU app and its grants" unchecked, then click "Enable". On the command line, run `modavd ksu <i> install`.

Enabling KernelSU again keeps the modules installed in `modules.img`. Until step 3 is done, the instance starts with the stock ramdisk, without KernelSU.

## License and sources

Scripts and configuration are Apache-2.0. KernelSU patches are GPL-2.0-only. See [LICENSE](LICENSE) for the full terms. The x86_64 AVD build approach draws on [avd-kernelsu-x86_64-MultiSU](https://github.com/imkamaran/avd-kernelsu-x86_64-MultiSU). `x86_64-seccomp-skip.patch` and `x86_64-do_syscall_64-fallback.patch` are taken from the `patches/` directory of [avd-kernelsu-x86_64](https://github.com/leemikepop/avd-kernelsu-x86_64) at commit `d82e42733f08a03220dbbe72d7d998c162ca74d6` and are licensed GPL-2.0-only. avd-kernelsu-x86_64-MultiSU is a fork of it and has the same two files at commit `c4c5f421ba74b58b49d0a9f47fed2da97a836e8c`. Their content is unchanged; only a source note was added at the top of each file. `x86_64-ibt-static-calls.patch` is commit `bdb911ab90e81646bf6016918e783345e7051db4` of KernelSU pull request [#4116](https://github.com/tiann/KernelSU/pull/4116) by Mateus Seiboth, licensed GPL-2.0-only; likewise only a source note was added.
