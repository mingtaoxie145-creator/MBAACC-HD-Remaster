# MBAACC HD Remaster 2.0.1 · 高清图片游玩包

这是 Windows Steam 版的独立图片补丁。包含 32 位渲染器、配置和由 2,704 张重绘图编译的 `MBAACC_HD/artwork.mbh`。不需要额外下载渲染器或 PNG 包。64 位 Windows 同样使用这个包。

## 安装

1. 退出游戏，从 Steam 的「管理 → 浏览本地文件」打开游戏目录。
2. 备份已有的 `d3d9.dll`、`MBAACC_HD` 和 `System\_App.ini`。如果用过本项目的整合安装器，请优先使用原安装器管理。本包无需覆盖已有的完整本地整合版。
3. 将压缩包内的 `d3d9.dll` 和整个 `MBAACC_HD` 放到 `MBAA.exe` 旁边。不要替换系统文件。请勿再嵌套一层同名文件夹。
4. 从 Steam 启动。想使用 2K 窗口时，选择 2560 × 1440。若需要手动设置，退出游戏后仅编辑 `System\_App.ini` 的 `[System]` 节，将 `Windowed`、`ScreenW`、`ScreenH`、`Bpp`、`AspectRatio` 依次设为 `1`、`2560`、`1440`、`32`、`0`，保留其他项。
5. 进入主菜单或对战后查看 `MBAACC_HD\display.log`，`rows=2591` 表示已加载贴图索引。相同图像可共享纹理，因此数量少于 PNG 总数。默认画布为 1920 × 1440，保留两侧原有信息栏。

如显存不足，将 `MBAACC_HD\settings.ini` 中的 `RenderScale` 改为 `2`。暂时关闭可设 `Enabled=0`。卸载时退出游戏，移走本包添加的 DLL 和图片目录，再恢复自己的备份。

## 汉化文本出处与侵权处理

**汉化文本来自 [Cloud2333 / MBAACC-Story-All-In-One](https://github.com/Cloud2333/MBAACC-Story-All-In-One)。** 本包不包含上游翻译和程序、游戏本体、场景或视频。需要简体中文时，请从[上游 v2.2 页面](https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2)另行下载并按说明安装。部分中文贴图会沿用汉化包的清晰度。需要在本地合成高清中文图层时，参阅[素材构建说明](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/blob/main/docs/Assets.md)。

如原作者或相关权利人认为涉及侵权，请[联系维护者](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/issues/new)。核实后将及时删除相关内容或链接。图片不在 MIT 许可证授权范围内，详见随附 `NOTICE.md`。

## English

Exit the game. Back up any existing local `d3d9.dll`, `MBAACC_HD` folder and `System\_App.ini`. Place this DLL and the entire `MBAACC_HD` folder alongside `MBAA.exe`. Launch through Steam. The Play package contains the renderer and 2,704 fan-redrawn images compiled into 2,591 texture entries. The optional translation is supplied separately by Cloud2333. See `NOTICE.md` for attribution and removal requests.
