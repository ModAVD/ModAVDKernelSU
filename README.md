# ModAVDKernelSU

**简体中文** | [English](README.en.md)

为 ModAVD 的 Android 14 API 34 Google APIs x86_64 r14 和 Android 17 API 37 Google APIs x86_64 r08 镜像构建 `kernelsu.ko`。两者的内核分别是 `6.1.23-android14-4-00257-g7e35917775b8-ab9964412`（KMI `android14-6.1`）和 `6.12.81-android16-6-g4f69fc7b210c-ab16167562`（KMI `android16-6.12`）。同 KMI 的通用预编译模块不能保证在这些内核上加载。

`targets.json` 锁定 Google 内核 SHA-256、内核源码提交、KernelSU 源码提交和 DDK 镜像 digest。构建首先核对镜像归档里的 `kernel-ranchu` 与 Android CI 清单，再通过 Git 取对应源码。容器里根据 `IKCONFIG` 准备源码，构建后读取 ELF 的 `.modinfo` 并核对模块名和完整内核版本。

| 目标 | 系统镜像 | 内核 | KMI | KernelSU | 本仓库补丁 |
|---|---|---|---|---|---|
| `a14-api34-6.1` | `x86_64-34_r14.zip` | `6.1.23-android14-4-00257-g7e35917775b8-ab9964412` | `android14-6.1` | `v3.3.1` | 四个都用了 |
| `a17-api37-6.12` | `x86_64-37.0_r08.zip` | `6.12.81-android16-6-g4f69fc7b210c-ab16167562` | `android16-6.12` | `v3.3.2` | `disable-module-unload`、`observer-release-mount-reference` |

- `x86_64-seccomp-skip.patch` 保留内核已决定跳过的系统调用。后续重新读取系统调用号时仍保留这个结果。只列在 `a14-api34-6.1` 里；KernelSU v3.3.2 已包含同样的改动。
- `x86_64-do_syscall_64-fallback.patch` 在 r14 缺少 `x64_sys_call` 时选用现有兼容入口，按顺序在前一份补丁之后应用。同样只列在 `a14-api34-6.1` 里；KernelSU v3.3.2 已包含同样的改动。
- `disable-module-unload.patch` 禁止在线卸载。运行中的系统调用返回时仍可能经过模块代码，通过正常关闭客体移除模块。两个目标都用。
- `observer-release-mount-reference.patch` 修正包监听对 `/data` 挂载的占用。KernelSU 监听 `/data/system` 的变化来更新包列表，原来注册监听后一直持有这个目录的路径引用，`/data` 因此在关机时卸不掉，要等到卸载超时，关机变慢，下次开机还要回放 ext4 日志、全盘检查（ModAVD/ModAVD#309）。补丁保留监听，注册后立即释放路径引用，inode 交给 `fsnotify` 的标记持有。两个目标都用。

在 Linux x86_64 上使用 Docker、Python 3 和 Git。准备一份完整克隆，能解析配置中 `ksu_commit` 的 KernelSU Git 仓库，将目标 ID、该仓库路径和工作目录传给 `build-target.sh`。输出在工作目录的 `<目标 ID>/out`，日志包含模块的 SHA-256 和 vermagic。

PR 构建用于验证。`targets.json` 里还没钉模块的 `lkm_sha256` 和 `lkm_size` 时，构建会把产物上传成名为 `UNVERIFIED-candidate-<目标 ID>-<提交短哈希>` 的制品，保留 5 天，只供上机验证，不是正式版。ModAVDManager 不会下载候选制品，界面里也导入不了；要上机验证，用 `modavd components import-ksu <文件或文件夹> --lkm-sha256 <SHA-256>` 显式信任后导入。正式制品只在官方仓库 `main` 的手动构建、并且输出和钉住的大小、SHA-256 都一致时上传，名字是 `verified-ksu-lkm-<目标 ID>`。安装包不包含模块。对应源码和许可证见 [THIRD_PARTY.md](THIRD_PARTY.md)。

## 发布标签和文件名

模块随 ModAVD 整包一起发版，标签跟整包走。

- 标签：`v0.N.P`，就是带上这份模块的 ModAVD 整包版本。上次发布以后 `main` 有新提交、并且 `targets.json` 在 `main` 上钉着模块的那一版才打（ModAVD 的 `tools/pubrel/chain-components.ps1` 在冻结时判断）；其余的整包沿用上一个标签，不重发。
- 文件名不变：`<目标 ID>_kernelsu-<ksu_version>_kernelsu.ko`，和 `verified-` 制品里的文件同名，比如 `a14-api34-6.1_kernelsu-v3.3.1_kernelsu.ko`、`a17-api37-6.12_kernelsu-v3.3.2_kernelsu.ko`。KernelSU 上游版本留在文件名里。每个目标另附 `<目标 ID>.env`（构建输入），再加一份覆盖全部 `.ko` 的 `SHA256SUMS.txt`。
- 已发的 `v3.3.1-a14-6.1` 是旧规则（`<ksu_version>-a<Android 版本>-<内核主次版本>`）下发的，保留不动。旧规则在 KernelSU 版本不变、只改补丁时会算出同一个标签，而 Release 的附件不能替换，所以改成了现在的规则。

ModAVDManager 下载模块用的标签、文件名、大小和 SHA-256 写在管理器的 `internal/kernelsu/profile.go` 里：出了新标签，就在管理器这一版的发版分支上改这几个值（和改管理器版本号同一步），随整包一起发。

## 维护者怎么出一个新版本

1. 改构建输入（`targets.json`、补丁、脚本）时，把 `lkm_sha256`、`lkm_size` 改回 `null`，开 PR。PR 构建通过后，在这次运行的 Actions 页面下载 `UNVERIFIED-candidate-…` 制品；step summary 里有它的大小和 SHA-256。用户看得见的改动，在同一个 PR 里加一个 [`changelog.d`](changelog.d/README.md) 文件。
2. 在一次性的对应镜像测试实例上验证这份候选模块（a14 用 r14，a17 用 37.0 r08）：用 `modavd components import-ksu <解压出的 .ko 或文件夹> --lkm-sha256 <step summary 里的 SHA-256>` 导入，然后确认能加载，vermagic 是完整的内核版本串，卸载返回 EBUSY，客体能正常开机和关机。
3. 验证通过后，把 step summary 里的大小和 SHA-256 填进 `targets.json` 的 `lkm_size`、`lkm_sha256`，开 PR。这次 PR 构建会同时比对大小和哈希，不一致就失败。有条件时另做一次独立构建，确认哈希一致。
4. 合并以后等整包发版，不单独发。**钉值不是 `null`、并且已经合进 `main` 的目标，才算验证过、可以发**；钉值还是 `null` 的目标不发，整包沿用上一个标签。

发版由 ModAVD 的发版脚本在整包发版时做，不手动建 Release：

1. 脚本在 `main` 的提交上打 `v0.N.P` 标签。
2. 标签触发 [`release.yml`](.github/workflows/release.yml)：确认标签是 `v0.N.P`、提交在 `main` 上；跳过钉值是 `null` 的目标（全是 `null` 就失败）；调用上面同一个构建工作流编出模块，和 `targets.json` 的大小、SHA-256 比对；生成 `SHA256SUMS.txt`，建**草稿** Release。同一个标签已经有 Release（草稿或正式）就失败，不覆盖。
3. 维护者对整包回「发」以后，脚本把草稿转成正式，再发整包。

要单独拿一份正式制品（比如上机复查），仍可以在 `main` 上手动触发构建（Actions → Build KernelSU LKM → Run workflow），得到 `verified-ksu-lkm-<目标 ID>` 制品，保留 14 天。

## 已有实例升级

升级到随包带有新版 KernelSU 钉值的 ModAVD 后，正常关闭用过 KernelSU 的实例，再在「电脑检查」下载新版 KernelSU 组件，或运行 `modavd components fetch --kernelsu`。

- 命令行对每个实例运行 `modavd ksu <i> install`，重建该实例的 ramdisk。
- 在管理器里先点「移除 KernelSU」，保持清理数据选项未勾选，再点「启用 KernelSU」。

重新启用会重装随包的 `meta-overlayfs`。默认安装会复制已有的 `modules.img`，其中的模块内容会保留。改过 `meta-overlayfs` 目录内配置或脚本的用户，请先备份这些文件，重装会替换旧目录。

缓存更新后，旧 ramdisk 的校验记录与新版模块哈希不同，实例在重建前会回退到原版 ramdisk 启动。

## 许可证和来源

本目录脚本和配置按 Apache-2.0 发布。KernelSU 补丁按 GPL-2.0-only 发布。许可证全文见 [LICENSE](LICENSE)。x86_64 AVD 构建思路参考 [avd-kernelsu-x86_64-MultiSU](https://github.com/imkamaran/avd-kernelsu-x86_64-MultiSU)。`x86_64-seccomp-skip.patch` 和 `x86_64-do_syscall_64-fallback.patch` 取自 [avd-kernelsu-x86_64](https://github.com/leemikepop/avd-kernelsu-x86_64) 提交 `d82e42733f08a03220dbbe72d7d998c162ca74d6` 的 `patches/` 目录，按 GPL-2.0-only 授权。avd-kernelsu-x86_64-MultiSU 是它的 fork，提交 `c4c5f421ba74b58b49d0a9f47fed2da97a836e8c` 里的这两个文件和它相同。补丁内容没有改动，只在文件开头加了来源说明。
