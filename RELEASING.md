# 构建与发布

1. 更新 `release.json` 与 `RELEASE_NOTES.md`，运行契约回归。
2. 确认 README 的宿主版本与验证边界准确，不提交私钥、抓包、设备截图或个人数据。**分发仓库的 README 与 SUMMARY 不需要手动维护**：`tools/render_module_readme.py` 从本仓库 README 渲染，发布时自动推送。
3. GitHub Secrets：`RELEASE_KEYSTORE`（Base64 JKS）、`SIGNING_PASSWORD`、`MODULE_REPO_TOKEN`（需对组织仓库与个人分发仓库均有 `contents:write`；细粒度令牌在要求审批的组织上会失败，用 classic 令牌的 `repo` scope）。
4. push main 触发构建；push `v0.8` 类标签触发发布，三处使用同一 APK 字节及 SHA256SUMS。

## 三个仓库的分工

| 仓库 | 内容 | 作用 |
| --- | --- | --- |
| `TanCan1998/umusic` | 源码、构建脚本、`hostdb/`、CI | 唯一开发入口，源码与构建说明在此 |
| `Xposed-Modules-Repo/io.github.tancan1998.umusic` | LICENSE / README / SUMMARY / Release | 官方收录仓，LSPosed 与 Vector 的模块列表从这里读取 |
| `TanCan1998/io.github.tancan1998.umusic` | 同上 | 个人镜像，官方收录失效时仍可分发 |

标签命名不同，脚本按各自的规范生成：

- 源码仓：`v<versionName>`，如 `v1.8`，由推送的标签触发；
- 两个分发仓：`<versionCode>-<versionName>`，如 `19-1.8`，跟随 Xposed-Modules-Repo 的惯例。**模块 tag 只从 `release.json` 生成，不沿用触发 CI 的 ref**，打错源码标签会直接报错退出，不会产出编号错误的模块版本。

`tools/publish_release.py` 每次都是**对账**而非创建：缺 Release 就建，已有就更新标题与正文，附件只在缺失或大小不同时才上传。因此部分失败后重跑可以修复状态，不会卡在「Release 已存在」。

手动重同步用 `workflow_dispatch` 并填 tag：该模式（`SYNC_ONLY=1`）**不重新构建**，而是从源码仓已有 Release 下载产物再镜像，避免在分支上重建出与标签不对应的字节。

主仓库：https://github.com/TanCan1998/umusic
个人模块分发：https://github.com/TanCan1998/io.github.tancan1998.umusic
官方收录：https://github.com/Xposed-Modules-Repo/submission

个人模块仓库为 README / SUMMARY / Release 分发，不存放源码。现采用 GitHub 账号所有的 io.github.tancan1998 前缀，官方收录仍须重新登记审核；个人仓库不代表已经被官方收录。未获目标仓库写权限前，不会自动向 Xposed-Modules-Repo 推送。

PR 构建没有发布密钥时生成一次性测试证书；标签正式发布必须使用持久签名。最初公开发行的签名与旧本地测试包不同。源码历史本地原始备份不公开上传。


旧包名已被官方机器人拒绝（U闲 #2460 / U音 #2461）；现发行采用 GitHub 前缀包名。旧发行资产保留历史，新包名必须重新提交官方收录审核。


## 官方模块仓库（2026-11-06 已批准）

官方登记 [#2463](https://github.com/Xposed-Modules-Repo/submission/issues/2463) 已获 XposedBot 批准。官方仓库：https://github.com/Xposed-Modules-Repo/io.github.tancan1998.umusic 。中文简介、README、SUMMARY、GPL 原文与首个 APK Release 已发布；官方 APK 与对应源码 Release 的 SHA-256 一致。网页目录/客户端索引可能有延迟，不能仅凭仓库已发布推定索引已经刷新。旧包名个人模块仓库已按维护者要求删除。

CI 现在一次发布到官方收录仓库与个人模块分发仓库，两处 APK 与源码仓库字节一致，README 与 SUMMARY 由源码 README 统一渲染后推送，不再需要手动维护。写入组织仓库要求 `MODULE_REPO_TOKEN` 具备 `contents:write`：细粒度令牌在该组织需管理员审批，因此改用 classic 令牌的 `repo` scope。
