# MBAACC HD Remaster 2.0.1

[仓库与安装说明](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster) · [源码与工具](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/tree/v2.0.1)

此压缩包提供 Windows Steam 版游戏的 **32 位高清渲染器**。请自备正版游戏。没有高清素材包时，渲染器会使用游戏原图，仍可开启 3 倍内部渲染和全画面平滑。

1. 退出游戏。备份游戏目录的 `System\_App.ini`，以及已有的 `d3d9.dll` 和 `MBAACC_HD` 目录。使用过整合安装器的玩家请先用原安装器还原，避免混装。
2. 把本包的 `d3d9.dll` 和 `MBAACC_HD` 放在游戏的 `MBAA.exe` 旁边。请勿放入系统目录。
3. 在游戏设置中选择窗口和分辨率。需要 2K 输出时可在退出游戏后编辑 `System\_App.ini` 的 `[System]` 节，设置 `Windowed=1`、`ScreenW=2560`、`ScreenH=1440`、`Bpp=32`、`AspectRatio=0`，保留其他项。
4. 用 Steam 启动游戏。进入对战后查看 `MBAACC_HD\display.log`。默认 3 倍画布应显示 `internal=1920x1440 multiplier=3 AA=2`。没有自制图片时显示 `rows=0` 属于正常情况。
5. 显存吃紧时可将 `MBAACC_HD\settings.ini` 的 `RenderScale` 调为 `2`。临时关闭可设 `Enabled=0` 并重启。卸载时移走本包安装的两个项目，再恢复备份。

**汉化文本出处**为 [Cloud2333 的 MBAACC-Story-All-In-One v2.2](https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2)。汉化包需从上游另行取得。此渲染器单独包不含汉化原文、游戏素材、重绘包、片头或上游 DLL。需要预装高清图片时，可直接使用 [Play 游玩包](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/releases/download/v2.0.1/MBAACC-HD-Play-v2.0.1-win32.zip)。如原作者或权利人认为涉及侵权，请[联系维护者](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/issues/new)，核实后会及时删除相关内容或链接。详见随附的 `NOTICE.md`。

## Quick start

Exit the game, back up any existing local `d3d9.dll`, `MBAACC_HD` and `System\_App.ini`, then place this DLL and its configuration folder next to `MBAA.exe`. Select the desired window resolution in the game or edit the display keys listed above. Launch through Steam. To uninstall, move the added files out of the game directory and restore your backups. Never put this DLL in a system folder.

This package contains the renderer only. [Cloud2333's translation](https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2), replacement art and optional videos are separate inputs. Please read `NOTICE.md`, `LICENSE` and the accompanying toolchain notices.
