# ModAVDKernelSU

**简体中文** | [English](README.en.md)

构建 ModAVD 用的 KernelSU 内核模块 `kernelsu.ko`。Android 17 用的模块随 ModAVD 整包发布；Android 14 老实例用的，在管理器的「组件」页下载。模块按系统镜像的内核编译，并带上下面的补丁，不用上游的通用模块。

`targets.json` 锁定 Google 内核 SHA-256、内核源码提交、KernelSU 源码提交和 DDK 镜像 digest。构建首先核对镜像归档里的 `kernel-ranchu` 与 Android CI 清单，再通过 Git 取对应源码。容器里根据 `IKCONFIG` 准备源码，构建后读取 ELF 的 `.modinfo` 并核对模块名和完整内核版本。

| 目标 | 系统镜像 | 内核 | KMI | KernelSU | 本仓库补丁 |
|---|---|---|---|---|---|
| `a14-api34-6.1` | `x86_64-34_r14.zip` | `6.1.23-android14-4-00257-g7e35917775b8-ab9964412` | `android14-6.1` | `v3.3.1` | 除 `x86_64-ibt-static-calls` 外的四个 |
| `a17-api37-6.12` | `x86_64-37.0_r08.zip` | `6.12.81-android16-6-g4f69fc7b210c-ab16167562` | `android16-6.12` | `v3.3.2` | `disable-module-unload`、`observer-release-mount-reference`、`x86_64-ibt-static-calls` |

- `x86_64-seccomp-skip.patch` 保留内核已决定跳过的系统调用。后续重新读取系统调用号时仍保留这个结果。只列在 `a14-api34-6.1` 里；KernelSU v3.3.2 已包含同样的改动。
- `x86_64-do_syscall_64-fallback.patch` 在 r14 缺少 `x64_sys_call` 时选用现有兼容入口，按顺序在前一份补丁之后应用。同样只列在 `a14-api34-6.1` 里；KernelSU v3.3.2 已包含同样的改动。
- `disable-module-unload.patch` 禁止在线卸载。运行中的系统调用返回时仍可能经过模块代码，通过正常关闭客体移除模块。两个目标都用。
- `observer-release-mount-reference.patch` 修正包监听对 `/data` 挂载的占用。KernelSU 监听 `/data/system` 的变化来更新包列表，原来注册监听后一直持有这个目录的路径引用，`/data` 因此在关机时卸不掉，要等到卸载超时，关机变慢，下次开机还要回放 ext4 日志、全盘检查（ModAVD/ModAVD#309）。补丁保留监听，注册后立即释放路径引用，inode 交给 `fsnotify` 的标记持有。两个目标都用。
- `x86_64-ibt-static-calls.patch` 修正客体开着 IBT（间接分支跟踪）时一加载模块就内核崩溃、实例反复重启（ModAVD/ModAVD#1045）。IBT 要求间接调用落在 `ENDBR` 指令上，而内核开机时会抹掉自己从不间接调用的函数开头的 `ENDBR`，静态函数可能一开始就没有。模块从 kallsyms 取到这些函数的地址后用函数指针去调，就触发 `Missing ENDBR`。补丁把这些调用改成静态调用（static call），运行时是直接调用，IBT 不检查，客体的 IBT 照常开着。取自上游尚未合并的 [KernelSU#4116](https://github.com/tiann/KernelSU/pull/4116)。内核改用 FineIBT 时（内核命令行加 `cfi=fineibt`，或以后的镜像默认启用）模块仍会崩溃，锁定的镜像用的是 kCFI，换镜像时要重新核对。只列在 `a17-api37-6.12` 里。

在 Linux x86_64 上使用 Docker、Python 3 和 Git。准备一份完整克隆，能解析配置中 `ksu_commit` 的 KernelSU Git 仓库，将目标 ID、该仓库路径和工作目录传给 `build-target.sh`。输出在工作目录的 `<目标 ID>/out`，日志包含模块的 SHA-256 和 vermagic。

PR 构建的产物看 `targets.json`：

- 目标还没有钉 `lkm_sha256` 和 `lkm_size`：上传候选模块 `UNVERIFIED-candidate-<目标 ID>-<提交短哈希>`，保留 5 天，用来[上机测试](#维护者怎么出一个新版本)。
- 目标已经钉好：构建核对大小和 SHA-256，不一致就失败。在组织仓库的 `main` 上手动构建或推发版标签时，上传 `verified-ksu-lkm-<目标 ID>`。

对应源码和许可证见 [THIRD_PARTY.md](THIRD_PARTY.md)。

## 发布标签和文件名

模块版本独立于 ModAVD 整包。带 `feat` 或 `remove` 的改动升第二位，只有 `fix` 或 `change` 的升第三位，第一位由维护者决定。

- 正式标签为 `vX.Y.Z`，文件名仍是 `<目标 ID>_kernelsu-<ksu_version>_kernelsu.ko`，例如 `a17-api37-6.12_kernelsu-v3.3.2_kernelsu.ko`。上游 KernelSU 版本留在文件名里；Release 同时附各目标的 `.env` 和覆盖所有附件的 `SHA256SUMS.txt`（不含校验表本身）。
- 已发布的标签和 Release 不改。管理器用的标签、文件名、大小和 SHA-256 钉在 ModAVDManager 的 `internal/kernelsu/profile.go`；换模块时另开管理器 PR 更新。

## 维护者怎么出一个新版本

1. 改构建输入（`targets.json`、补丁、脚本）时，把 `lkm_sha256`、`lkm_size` 改回 `null`，开 PR。PR 构建通过后，在这次运行的 Actions 页面下载 `UNVERIFIED-candidate-…` 制品；step summary 里有它的大小和 SHA-256。用户看得见的改动，在同一个 PR 里加一个 [`changelog.d`](changelog.d/README.md) 文件。
2. 在一次性的测试实例上装候选模块，确认能加载，vermagic 是完整的内核版本串，卸载返回 EBUSY，客体能正常开机和关机。
   - Android 17（镜像 37.0 r08）：管理器按编进去的大小和 SHA-256 核对模块。在 ModAVDManager 的 `internal/kernelsu/profile.go` 里，把 `WindowsX64API37Profile` 中 `kernelsu.ko` 的这两个值改成候选模块的，编一份测试用的管理器；再把候选模块改名为 `kernelsu.ko`，替换测试根目录里 `sdk\emulator\engine-next\kernelsu\<KernelSU 版本>\<KMI>\` 下的同名文件。
   - Android 14（镜像 r14）：用 `modavd components import-ksu <解压出的 .ko 或文件夹> --lkm-sha256 <step summary 里的 SHA-256>` 导入。
3. 验证通过后，把 step summary 里的大小和 SHA-256 填进 `targets.json` 的 `lkm_size`、`lkm_sha256`，开 PR。这次 PR 构建会同时比对大小和哈希，不一致就失败。有条件时另做一次独立构建，确认哈希一致。
4. **只有钉了大小和 SHA-256 且已经合进 `main` 的目标才发。** 有写权限的人在组织仓库的该 `main` 提交上执行 `git tag vX.Y.Z && git push origin vX.Y.Z`，替换成实际版本。没有版本文件要改。先核对 changelog 条目；不要用网页草稿 Release 建标签。
5. CI 跳过未钉的目标（没有可发目标就失败），重新编译并同时核大小和 SHA-256；从上次标签以来新增的 `changelog.d/` 条目生成双语说明，建立正式 Release，沿用推上去的标签，不建草稿，也不需要预先提交校验表。

要单独拿一份正式制品（比如上机复查），仍可以在 `main` 上手动触发构建（Actions → Build KernelSU LKM → Run workflow），得到 `verified-ksu-lkm-<目标 ID>` 制品，保留 14 天。

`gh release create` 带附件时先建草稿再上传；若上传失败留下草稿，重跑前先删除草稿 Release，保留原 tag。

## 上游 KernelSU 镜像

[Mirror upstream KernelSU](.github/workflows/mirror-upstream.yml) 每天查询 `tiann/KernelSU` 最新的正式发布，也可以在组织仓库的 `main` 上手动指定上游版本。已有 `upstream-vX.Y.Z` 时不覆盖。附件保留对应上游文件名：x86_64 的 `ksuinit`、Android `ksud`、android16-6.12 通用 LKM 和管理应用 APK，另附该上游标签的源码归档与 `SHA256SUMS.txt`。

ModAVD 用的 `kernelsu.ko` 是本仓库编的，不是镜像里的通用 LKM。镜像不设为最新发布。`ksu-src-*` 存的是编模块用的 KernelSU 上游源码。

## 安卓 14 老实例换新模块

Android 17 实例不用操作：模块随整包更新，下次冷启动生效。安卓 14 老实例的完整用法见文档站的[归档：KernelSU](https://modavd.github.io/archive/kernelsu)。整包换到钉着新模块的版本以后：

1. 正常关机。改过 `meta-overlayfs` 目录里的配置或脚本的，先备份：重新启用会替换这个目录。
2. 在管理器的「组件 → 可选组件 → KernelSU」下载新版组件，或运行 `modavd components fetch --kernelsu`。
3. 在实例的「KernelSU」页点「停用 KernelSU」，不勾选「同时删除 KernelSU 应用和授权记录」，再点「启用」。用命令行时运行 `modavd ksu <i> install`。

重新启用会保留 `modules.img` 里已装的模块。做完第 3 步以前，实例用原版 ramdisk 启动，没有 KernelSU。

## 许可证和来源

本目录脚本和配置按 Apache-2.0 发布。KernelSU 补丁按 GPL-2.0-only 发布。许可证全文见 [LICENSE](LICENSE)。x86_64 AVD 构建思路参考 [avd-kernelsu-x86_64-MultiSU](https://github.com/imkamaran/avd-kernelsu-x86_64-MultiSU)。`x86_64-seccomp-skip.patch` 和 `x86_64-do_syscall_64-fallback.patch` 取自 [avd-kernelsu-x86_64](https://github.com/leemikepop/avd-kernelsu-x86_64) 提交 `d82e42733f08a03220dbbe72d7d998c162ca74d6` 的 `patches/` 目录，按 GPL-2.0-only 授权。avd-kernelsu-x86_64-MultiSU 是它的 fork，提交 `c4c5f421ba74b58b49d0a9f47fed2da97a836e8c` 里的这两个文件和它相同。补丁内容没有改动，只在文件开头加了来源说明。`x86_64-ibt-static-calls.patch` 取自 KernelSU 上游 PR [#4116](https://github.com/tiann/KernelSU/pull/4116) 的提交 `bdb911ab90e81646bf6016918e783345e7051db4`，作者 Mateus Seiboth，按 GPL-2.0-only 授权，同样只加了来源说明。
