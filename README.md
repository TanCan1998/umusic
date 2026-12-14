# U 音

[![Android CI](https://github.com/TanCan1998/umusic/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/TanCan1998/umusic/actions/workflows/build.yml)
[![Host database](https://github.com/TanCan1998/umusic/actions/workflows/hostdb.yml/badge.svg?branch=main)](https://github.com/TanCan1998/umusic/actions/workflows/hostdb.yml)
[![Latest release](https://img.shields.io/github/v/release/TanCan1998/umusic?style=flat-square&logo=github)](https://github.com/TanCan1998/umusic/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/TanCan1998/umusic/total?style=flat-square&logo=github&label=downloads&cacheSeconds=600)](https://github.com/TanCan1998/umusic/releases)
[![GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue?style=flat-square)](LICENSE)
[![Stars](https://img.shields.io/github/stars/TanCan1998/umusic?style=flat-square&logo=github&label=stars&cacheSeconds=600)](https://github.com/TanCan1998/umusic/stargazers)
[![Forks](https://img.shields.io/github/forks/TanCan1998/umusic?style=flat-square&logo=github&label=forks&cacheSeconds=600)](https://github.com/TanCan1998/umusic/forks)
[![Last commit](https://img.shields.io/github/last-commit/TanCan1998/umusic?style=flat-square&logo=git&label=last%20commit)](https://github.com/TanCan1998/umusic/commits/main)

当前版本 **1.13**，内部版本码 24。补齐元宝屏蔽，修复播放页底部轮播广告与本地音效兼容，新增更多页小红点屏蔽。

**AI 生成项目**：本项目主要代码、文档、测试及构建配置由 AI（OpenAI ChatGPT / Codex，通过 Minis）生成并迭代，由项目维护者提出需求、审核并提供实测反馈。AI 生成不代表已经过完整人工安全审计。

QQ 音乐净化模块：开屏、摇一摇、蒙层、我的页及搜索广告净化，会员引导与金币入口整理、本地会员显示和音效、自动签到与领奖、元宝入口开关。入口：我的 → 右上角更多 → 原设置下一行「U 音设置」。

本版参考 [Q 音助手](https://github.com/xiangfa-test/QMHelper)，增加搜索框提示清空、搜索页热词和快捷入口隐藏、评论区广告过滤，以及播放页直播引导、分享引导、普通播放器音乐宠物和更多页小红点隐藏。模块启动、自动适配和签到静默执行，签到及领奖结果可在设置中查看，适配状态可在诊断中查看。

0.10 自动签到覆盖普通日签、会员成长值、金币中心和抽奖页签到。新增流程在签到及领奖后查询服务器状态，按账号、日期、活动分别去重，并在设置中显示分项结果。2026-11-07 在 QQ 音乐 20.9.8.8 / 7608 本机验证会员成长值与两类活动签到已确认，当前日签金币页面为“明日签到领160金币”。其他同协议活动在宿主打开页面时识别，未逐一验证所有限时活动。广告、分享、邀请及播放任务不等于直接签到。

## 宿主适配与验证

| 宿主 | 包名 | 验证范围 |
| --- | --- | --- |
| QQ 音乐 21.0.6.8 / versionCode 7808 | `com.tencent.qqmusic` | 本机测试构建验证搜索输入、联想和结果，元宝钩子 8/8。冷启动后播放页广告钩子 10/10，本地音效 11/11，本地会员 20/20。更多页小红点已做开关对照。新 hostdb 提取规则通过离线回归。 |
| QQ 音乐 21.0.5.8 / versionCode 7758 | `com.tencent.qqmusic` | 2026-12-04 在小爱音箱上实测后台自然切歌、播放中拖动和暂停续播；真机确认 U 音设置五组。暂停时直接拖动不在本次修复范围内。另已核对本版本播放页底部推广钩子 |
| QQ 音乐 21.0.5.5 / versionCode 7755 | `com.tencent.qqmusic` | 2026-12-04 真机冷启动加载内置记录，播放器广告钩子 10/10 已挂载。12-01 验证远程记录拉取与冷启动开屏跳过，11-30 验证 U 音设置入口及搜索、元宝、会员和金币入口挂载 |
| QQ 音乐 21.0.0.8 / versionCode 7708 | `com.tencent.qqmusic` | 2026-11-19 本机验证原生设置、启动 toast、下拉金币入口、本地会员与领现金入口的开关效果，以及切歌后的迷你播放器推广拦截 |
| QQ 音乐 20.9.8.8 / versionCode 7608 | `com.tencent.qqmusic` | 2026-12-09 ARM64 真机验证：开启元宝隐藏后，输入「晴天」、显示联想并提交，结果页返回周杰伦《晴天》。另有会员成长值、金币中心和抽奖页签到的早期实测版本 |

模块按当前 QQ 音乐版本读取随包记录或发布数据库。底部推广钩子的映射由入队日志、方法签名和事件调用关系生成，加载时校验类与签名，并通过枚举值识别底部位置。旧缓存缺少该映射时会在后台查询发布数据库。设置入口另有本机扫描回退。诊断分别显示挂载、调用和拦截次数。

## 安装与使用

下载 [Releases](https://github.com/TanCan1998/umusic/releases) 中的 APK，在兼容 libxposed API 102 的框架中启用，并将作用域设为对应宿主，然后重启宿主。包名为 `io.github.tancan1998.umusic`。仅发布现代 API 102 构建；U 闲最低 Android 8，U 音最低 Android 9。

设置复用 QQ 音乐原生分组样式，不提供独立后台页面。功能分为通用、播放与设备、广告与推广、界面与入口、会员与签到。功能状态在对应开关下方显示。

「播放与设备 → 同步设备投放播放状态」从当前音箱回读歌曲编号、进度和播放状态。仅在 QQ 音乐将设备作为独立播放器时生效；PCM、文件传输和手机本地播放沿用原逻辑。不切换投放协议，也不猜测缺少编号的曲目。部分音箱暂停后上报 `STOPPED`，导致继续时从头播放；模块仅在宿主的继续播放流程中、确认仍是同一设备和同一首歌且进度确实回退后，恢复暂停断点。投放与续播角色通过 hostdb 按版本加载，已静态核对 QQ 音乐 21.0.5.5、21.0.5.8；后者在小爱音箱上完成暂停续播复测。

本地会员显示不提供服务端会员权益，不保证付费歌曲完整播放或下载授权。自动日签在宿主运行且已登录时触发，不提供脱离宿主的后台定时服务。连续签到天数依据本地成功记录，不等同服务器历史。

首次公开发行使用独立持久签名，无法直接覆盖早期本地测试证书安装的同包名模块。请先备份配置，再由使用者决定如何迁移；不要卸载宿主。

## 构建

GitHub Actions 使用 `ubuntu-latest`、Temurin JDK 17，以及发布时查询的最新官方稳定 Action：checkout v7.0.1、setup-java v6.2.0、upload-artifact v7.0.2，固定完整提交 SHA，Dependabot 每周检查更新。`ubuntu-latest` 跟随 GitHub 托管的最新稳定 Ubuntu 镜像。

```sh
python3 tools/bootstrap.py
python3 -m pip install -r requirements-build.txt
python3 tools/build.py
```

依赖版本、下载地址和 SHA-256 在 `tools/dependencies.json`；工具下载到 `.tools/`，不依赖维护者设备路径。产物为 `build/umusic.apk`。普通本地构建使用测试证书；正式 CI 使用 GitHub Secrets 中的持久密钥。推送 `v*` 标签后，同一份 APK 与 SHA256SUMS 会发布到源码仓库、官方收录仓库和个人模块分发仓库，三处文档由源码 README 统一渲染，详见 [发布说明](RELEASING.md)。

## 隐私与源码范围

公开 Git 历史已压缩，仅保留关键源码与发布配置提交，作者邮箱使用 GitHub noreply。仓库排除真实抓包数据库、请求回执、账户和位置示例、截图、宿主反编译代码、会话、令牌、签名私钥、本地研究记录及构建产物。模块运行所需的账户状态来自本机宿主，不在源码中预置真实账户。AI/宿主/框架均非本项目的官方背书方。

本地会员显示不提供服务端会员权益，不保证付费歌曲完整播放或下载授权。自动日签在宿主运行且已登录时触发，不提供脱离宿主的后台定时服务。连续签到天数依据本地成功记录，不等同服务器历史。

## 开源协议与致谢

本项目以 **GNU GPL v3.0（GPL-3.0-only）** 发布，完整条款见 [LICENSE](LICENSE)。复制、修改与分发须遵守 GPL，包括分发修改版时提供相应源码及保留版权/许可证声明。第三方组件保留各自许可证，见 [NOTICE](NOTICE.md) 和 `licenses/`；GPL 不授予宿主商标、账号或服务端内容的权利。本项目不包含官方宿主 APK 或反编译源码。

感谢 [U 闲](https://github.com/TanCan1998/uxian) 的功能开关、原生入口与挂载诊断设计，以及 [libxposed](https://github.com/libxposed/api)、[LSPosed](https://github.com/LSPosed/LSPosed) 和相关开源工具贡献者。

本项目不是上述项目的官方版本，也未获得其背书。


## 官方收录包名迁移（0.9）

官方机器人拒绝旧包名 `com.xiandehuang.umusic` 的域名验证。本发行版改为 `io.github.tancan1998.umusic`，源码命名空间、模块入口、资源包名、Provider authority、重启 action 和调用方检查均同步迁移。旧版 Release 仅保留历史，不应与新版同时启用在同一宿主。

新旧包名不同，无法原地覆盖。迁移时请先停用旧模块，再安装并启用新版、设置宿主作用域后重启宿主；不要同时启用两份模块。模块发行签名继续使用原项目的持久签名。宿主私有配置键维持原样。2026-11-06 本机已迁移到新包名，0.10 于 2026-11-07 完成新增签到流程与原生设置的实机验证。


## 官方模块仓库（2026-11-06 已批准）

官方登记 [#2463](https://github.com/Xposed-Modules-Repo/submission/issues/2463) 已获 XposedBot 批准。官方仓库：https://github.com/Xposed-Modules-Repo/io.github.tancan1998.umusic 。中文简介、README、SUMMARY、GPL 原文与首个 APK Release 已发布；官方 APK 与对应源码 Release 的 SHA-256 一致。网页目录/客户端索引可能有延迟，不能仅凭仓库已发布推定索引已经刷新。旧包名个人模块仓库已按维护者要求删除。

CI 现在一次发布到官方收录仓库与个人模块分发仓库，两处 APK 与源码仓库字节一致，README 与 SUMMARY 由源码 README 统一渲染后推送，不再需要手动维护。写入组织仓库要求 `MODULE_REPO_TOKEN` 具备 `contents:write`：细粒度令牌在该组织需管理员审批，因此改用 classic 令牌的 `repo` scope。
