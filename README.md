# MBAACC HD Remaster

Windows Steam 版《MELTY BLOOD Actress Again Current Code》的非官方高清渲染补丁和本地打包工具。支持 **2560 × 1440 窗口、3 倍内部渲染、全画面抗锯齿**，以及可选的高清贴图和片头替换。

[下载渲染器](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/releases/latest) · [English](docs/English.md) · [制作本地素材包](docs/Assets.md) · [技术说明](docs/Architecture.md) · [MIT](LICENSE)

> [!IMPORTANT]
> **汉化文本来自 [Cloud2333 / MBAACC-Story-All-In-One](https://github.com/Cloud2333/MBAACC-Story-All-In-One)。** 适配 [v2.2 的 Steam 汉化包](https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2)。[上游作者说明](https://github.com/Cloud2333/MBAACC-Story-All-In-One/blob/v2.2/README.zh-CN.md)中注明翻译由 AI 完成。请从上游单独下载，保留原有署名和许可文件。
>
> **如原作者或权利人认为涉及侵权，请通过 [Issues](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/issues/new) 联系维护者，核实后会及时删除相关内容或链接。** 详见[汉化文本出处与侵权处理声明](NOTICE.md)。

## 选择安装方式

| 想要的效果 | 准备的文件 | 操作 |
| --- | --- | --- |
| 原版游戏开启高清渲染和抗锯齿 | Steam 游戏、[渲染器压缩包](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/releases/latest) | 按下方说明安装渲染器 |
| 高清渲染搭配简体中文 | 另备 [MBAACC_CN_Steam.zip](https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2) | 分别安装两个补丁，或在本机构建安装器 |
| 加载自己制作的高清图和片头 | 另备 `artwork.mbh` 或 `.mbv` 文件 | 放入游戏的 `MBAACC_HD` 文件夹，或用安装器打包 |

公开下载包只提供渲染器、配置和文档。**不含游戏、汉化文本、汉化 DLL、个人重绘图或视频。** 没有额外素材时，渲染器直接使用游戏原图，仍能改善角色轮廓、场景和界面的显示。低分辨率原图中缺少的细节需要由新素材补充。

## 快速安装

1. 退出游戏，在 Steam 里右键游戏，选择「管理 → 浏览本地文件」。
2. 如游戏目录已有 `d3d9.dll` 或 `MBAACC_HD`，先备份到游戏目录以外。使用过本项目安装器的玩家请通过原安装器管理补丁，避免混装。
3. 解压渲染器，将 `d3d9.dll` 和 `MBAACC_HD` 文件夹一起放到 `MBAA.exe` 旁边。只放在游戏目录，切勿复制到 Windows 系统目录。
4. 想使用简体中文时，按[上游说明](https://github.com/Cloud2333/MBAACC-Story-All-In-One/blob/v2.2/README.zh-CN.md)另行安装汉化包。已有汉化时请先备份 `MBAACC_CN\Saves`。进入选项，切换语言到简体中文。
5. 在显示设置中选择 2560 × 1440 和窗口模式。使用上游无边框功能时，选择相应的无边框选项。退出并重启游戏。

手动安装时，渲染器会沿用游戏的窗口设置。若游戏内没有合适的分辨率，可以在退出后备份 `System\_App.ini`，仅修改已有的 `[System]` 节中的显示项，保留其余配置。

```ini
[System]
Windowed=1
ScreenW=2560
ScreenH=1440
Bpp=32
AspectRatio=0
```

在 2560 × 1440 下，中央 4∶3 画面以 1920 × 1440 绘制，两侧各保留 320 像素给原有信息栏。原动作帧、场景、判定和游戏速度保持不变。

### 检查效果与还原

- 启动游戏并进入对战后，查看 `MBAACC_HD\display.log`。正常情况下可看到 `internal=1920x1440 multiplier=3 AA=2` 和 `canvas linked 4 targets`。未安装自制贴图时，`rows=0` 属于正常情况。
- 性能不足时，在 `MBAACC_HD\settings.ini` 中将 `RenderScale` 改成 `2`，或将 `AntiAlias` 改成 `1`。更多选项见[参数表](docs/Architecture.md)。
- 暂停高清功能可设 `Enabled=0` 并重启。手动卸载时移走本项目的 DLL 和配置目录，再恢复自己的备份。安装器用户请点「还原原版」，保留 `_MBAACC_Backup` 直至确认还原结果。

## 从源码构建

使用 Windows 10/11、PowerShell 5.1 或 7、Python 3.12 x64 与 Zig 0.13.0。下面的命令在仓库根目录执行。默认构建只用 Python 标准库和 Zig 工具链，着色器由系统 D3DCompiler 47 编译。

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install ziglang==0.13.0
.\build.ps1 -Python $py
.\test.ps1 -Python $py
```

渲染器生成在 `dist\renderer`。已有 Zig 时可传入 `-Zig <zig.exe 路径>`。用 `.\build.ps1 -Python $py -Smoke` 在隐藏的 Direct3D 9 窗口中测试 3 倍渲染、抗锯齿、画面读回和设备重置。此项测试需要兼容的显卡，无需游戏或汉化包。

### 构建本地汉化安装器

准备 .NET Framework 4.8 和上游未改动的 v2.2 Steam 压缩包，无需预先解压。将 ZIP 放在 `local` 目录中，按需执行以下一条命令。

```powershell
# 高清渲染与汉化
.\build.ps1 -Python $py -Translation .\local\MBAACC_CN_Steam.zip

# 同时加入本地图片或视频
.\build.ps1 -Python $py -Translation .\local\MBAACC_CN_Steam.zip -Assets .\local\assets
```

程序会核对压缩包、生成安装清单，并校验 `dist\installer` 成品。切换到较少的素材时，请先移走旧的 `dist\installer`，避免混用。运行 `MBAACC-HD-CN.exe`，保留其旁边的 `Data`、`LICENSE` 和 `NOTICE.md`。核对游戏路径，选择窗口和抗锯齿选项，再点击安装。安装器支持校验、修复、还原和恢复中断操作。

安装器只接受[已核对的 Steam 文件版本和汉化压缩包](data/steam.json)。本地成品含用户提供的第三方文件，请勿上传到公开仓库。自备 PNG、动画或菜单素材的流程见[素材构建指南](docs/Assets.md)。

## 项目结构

| 目录 | 内容 |
| --- | --- |
| [renderer](renderer) | x86 Direct3D 9 渲染器、HLSL 着色器、贴图缓存和视频同步 |
| [installer](installer) | C# WinForms 安装器、配置读写、文件校验和回滚 |
| [tools](tools) | 贴图打包、视频帧处理、汉化整合、接口生成 |
| [tools/art](tools/art) | 字形描摹、UI、调色表、蒙版、立绘对位与差分处理 |
| [data](data) | Steam 版本校验值和 3,254 条贴图映射，去重后为 3,115 个纹理标识 |
| [tests](tests) | 合成数据测试、GPU 测试和可选的本地安装还原测试 |

## 授权与反馈

本项目自有代码和文档采用 [MIT](LICENSE) 许可证。修改、使用和再发布时请保留版权与许可声明。第三方游戏、汉化、素材和字体各自保留原有权利。请支持正版，并阅读 [NOTICE.md](NOTICE.md)。

报告问题时请提供 Windows 版本、显卡、显示模式和已去除个人信息的日志片段。请勿在 Issue 或 Pull Request 中附带游戏文件、存档、汉化文本或私人素材。
