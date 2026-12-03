# main 落后源仓库 ly05010419/MacNativeGames 147 个提交(截至 2026-12-02)

没有领先提交,可直接快进同步(GitHub 网页 "Sync fork")。

## 主要功能(2026-11-25 至 12-02)

**MNG Launcher**
- 重新开源到 `launcher/`,卡片扁平化、不带游戏美术图
- 可直接从它构建:Smash Bros. Ultimate、Octopath Traveler 0、Ori、Pokémon Violet、Legends: Arceus、Unicorn Overlord、Bayonetta 3、Astral Chain、Luigi's Mansion 3、Persona 5 Royal
- 从 GameTDB 下载封面;自定义封面和裁切(`CoverAddOn`);红色游戏名横幅;1.2.0 版本说明
- 增加简体中文和英文语言项;显示 `tools/port_app` 构建步骤

**画面与性能**
- TotK、BotW、OoT、Bananza、Pokopia 新增 45 fps 帧锁
- Mac 上 HDR 与 MetalFX 插帧可同时开启
- 渲染分辨率大于屏幕时在线性光下超采样平均
- 窗口图层跟随 HDR 设置;网格管线提前构建
- 显示链路上画面保持多个刷新周期时不再长短交替卡顿
- BotW 1.9.0:TAA 处理变化的透明物体并修复粒子拖尾;默认开启内存节省模式;队列为空时编码阶段等待 5 µs;新增 `TOTK_TAA_DUMP`

**各游戏**
- TotK 1.0.0:Mac 上启用画面比例控制
- Red Alert 2:关闭按钮和 Cmd+Q 退出;单指针;全屏隐藏 Dock/菜单栏/热角;`--resolution auto`;`--no-fps`
- ACNH:通过玩家选择的文件夹同步存档(Mac/iPhone/iPad)
- Unicorn Overlord、TMNT:应用图标取自玩家自己的游戏文件
- OoT:支持波兰语,列出 13 种语言;`.zs` 缺少 zstd 头时终止构建

**输入与稳定性**
- 新增 `--fullscreen`、`MNG_FULLSCREEN`、`fullscreen.txt`(TotK、BotW、Bananza、Pokopia、OoT)
- iPadOS 上名为 "Pro Controller" 的 Switch 模式手柄保留 Switch 按键,iOS 应用读取 `controls.txt`
- macOS 27 上系统字体为 nil 不再导致游戏退出
- Switch 摇杆回退值按摇杆行程缩放

**着色器与管线列表**
- TotK、BotW、Bananza、Pokopia、OoT 按网站收件箱数据批量更新(TotK 约 92.4k 条管线)
- 合并脚本单独放置不采纳的行并记录原因;游玩中构建的网格和计算管线写入贡献文件

**构建与测试**
- 多个游戏新增 `build.py`、`requirements-dev.txt`,更新 Makefile;CI 源码测试检出完整历史
