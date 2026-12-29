# 制作本地高清素材包

[返回首页](../README.md) · [文件格式](Architecture.md) · [汉化出处与侵权处理](../NOTICE.md)

本页面向已有素材的制作者。安装渲染器无需运行这些步骤。[Play 游玩包](Play.md) 已含可用的贴图库。需要修改单张图片时，从 [Releases](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/releases/tag/v2.0.1) 下载 Images，解压后将其中的 `MBAACC_HD` 文件夹放到 `local` 下并重命名为 `png`，或用 `--png` 指向该文件夹。请只处理有权使用的文件，保留第三方许可。

## 准备环境

在 Windows 仓库根目录执行以下命令。下列路径使用仓库内默认忽略的 `local` 目录。不要把原作、汉化包或个人美术文件提交到 Git。

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install ziglang==0.13.0
& $py -m pip install -r requirements.txt
.\test.ps1 -Python $py -WithMedia
```

如已按首页建立虚拟环境，可直接安装可选的 `requirements.txt`。图像处理使用 Pillow、NumPy、OpenCV、AggDraw、ContourPy 和 SciPy，视频读取使用 PyAV。合成与打包在本机完成。

| 本地路径 | 应放入的内容 |
| --- | --- |
| `local/images/` | 按游戏相对路径排列、预先转换为 PNG 的原图，用于 UI 与对位 |
| `local/masters/` | 对应文件名的个人重绘底稿 |
| `local/prepared/` | 单张处理结果，供人工检查 |
| `local/png/` | 审核后的高清 PNG 树，只做部分替换也可以 |
| `local/originals/` | 保持原扩展名的 BMP、DDS、PNG 树，用于原始透明度和汉化覆盖 |
| `local/ui_hd/` | 可选菜单背景 `menu_bg.png` 和 `opt_bg.png`，均为 1920 × 1440 |
| `local/MBAACC_CN_Steam.zip` | [Cloud2333 v2.2 发布的 Steam 汉化 ZIP](https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2) |
| `local/assets/` | 生成的 `artwork.mbh` 和视频覆盖文件 |

### 最小替换示例

打开 [textures.csv](../data/textures.csv)，寻找 `source=stock` 的行，按 `png` 列提供文件。例如把一张自己制作的 **64 × 32** RGBA PNG 放到 `local/png/grp/win_AA/win_line00.png`。这张图在游戏中的逻辑尺寸为 16 × 8。

```powershell
& $py tools/artwork.py --png local/png
& $py tools/artwork.py --verify local/assets/artwork.mbh
```

把生成的 `artwork.mbh` 放到游戏的 `MBAACC_HD` 下。未提供的纹理继续使用原图。不要更改绘制区域的宽高比，最小建议为原宽高的两倍。对于带专用遮罩的 BMP，建议加上 `--originals local/originals` 以恢复原始透明通道。

同一纹理 ID 可能指向多个文件，表中顺序靠前的可用条目优先。相同 ID 不能按文件名分别替换。游戏在运行时使用图形纹理标识匹配资源，无需访问解包日志、绝对路径或个人进度表。

## UI 和人物处理

`prepare.py` 从原图树读取资源，保留相对路径，结果写入独立的 `local/prepared`。重复处理请用 `--output` 指定另一个空目录。确认边缘、裁切、表情和文字后，将需要的结果按相同目录层级放入 `local/png`。

```powershell
& $py tools/prepare.py letters story/st_name/jpn/st_name00_23.png
& $py tools/prepare.py palette grp/c_sel_AA/Palette/color_c00.png
& $py tools/prepare.py hud grp/gauge_AA/gauge00.png
& $py tools/prepare.py geometry grp/win_AA/win_line00.png
& $py tools/prepare.py align grp/gauge_AA/face/face00_00.png
```

| 模式 | 处理范围 |
| --- | --- |
| `align` | 读取原图与重绘底稿，对齐头像、裁切、透明通道和保留区域。可用 `--master` 指定单个底稿 |
| `letters` | 描摹单色透明字形，检查笔画覆盖和细小部件 |
| `palette` | 调色表和渐变遮罩，校验每个原始采样点 |
| `hud`、`geometry`、`effects`、`masks` | 血条、仪表、线条、光效和功能蒙版 |
| `type`、`rank`、`system`、`staff`、`logos` | 标题、系统字库、排行、署名和菜单图层 |
| `card`、`card-symbols` | 处理已有 640 × 2880 卡片的界面与指令图标，保留人物面板。后者还需要标题图层和原卡片模板 |

这些处理方法针对已知版式。部分模式依靠同组完整原图的排序，个别字形依赖本机已安装的字体。项目不附带字体，也不生成新的人物原画。对位工具需要另行绘制的底稿。重复处理已经对位的结果可能改变边缘。特定的配色、剪影、胜利图层等辅助函数见 [tools/art](../tools/art)。

## 完整贴图与汉化覆盖

```powershell
& $py tools/artwork.py --png local/png --originals local/originals --translation local/MBAACC_CN_Steam.zip --menu local/ui_hd --strict --jobs 4
```

`--strict` 会拒绝缺少的必需输入。省略这个开关可构建子集。传入汉化 ZIP 时必须同时提供原始纹理树。程序用上游路由查找中文版本，对比原始贴图后合成文字区域。启用菜单背景时需将对应的原始 DDS 放在 `local/originals` 下。

公开的 Images 包包含 2,704 张 PNG。Play 包按原版纹理标识去重后包含 2,591 项。完整的本地构建额外使用两张菜单背景和汉化 ZIP，按 v2.2 路由合成并去重后共 3,115 项。菜单背景与汉化覆盖层由使用者在本地提供，公开的两个图片包均不含这些额外输入。

### 重建图片下载包

[release.py](../tools/release.py) 只处理映射表中 `source=stock` 的图片，也可以用编译好的原版贴图库和渲染器生成 Play。下面的命令在仓库根目录运行。先准备完整的 `local/png` 和 `local/originals`，并按[首页](../README.md)构建渲染器。

```powershell
& $py tools/artwork.py --png local/png --originals local/originals --strict --jobs 4 --output local/stock/artwork.mbh
& $py tools/release.py --png local/png --artwork local/stock/artwork.mbh --renderer dist/renderer --output dist/downloads
```

只生成一个包时，可单独传入 `--png` 或 `--artwork`。脚本按清单读取固定路径，忽略额外文件。编译包须恰好包含 2,591 项原版映射。请另选空的输出目录，已有同名 ZIP 会保留。程序写完会逐项回读校验并输出 SHA-256。重新编译的渲染器、不同原始透明度或不同构建环境可能改变压缩包校验值。发布前应另行审核每张图的内容和元数据。

可选的 [dxcheck.c](../tools/dxcheck.c) 在 Windows 上用 Direct3D 9 和 D3DX9_36 测量已导出图像的纹理信息。构建默认渲染器无需它。安装对应的旧版 DirectX 运行库后，可在已创建 `build` 目录的情况下执行以下命令。

```powershell
& $py -m ziglang cc -target x86-windows-gnu -O2 -Irenderer tools/dxcheck.c -municode -ld3d9 -ld3dx9_36 -luser32 -o build/dxcheck.exe
.\build\dxcheck.exe local/paths.txt local/result.tsv
```

输入为无 BOM 的 UTF-8 文件，每行一个本地图像路径。输出依次为序号、HRESULT、原始宽高、原始格式、纹理宽高、纹理格式、裁切标识、全图标识、最小与最大透明度及半透明像素数。路径表留在本机。

## 片头与过场

五种 `.mbv` 都只保存图像、校验值和同步用的亮度采样。声音、播放速度和跳过操作均由游戏控制。脚本只解码视频轨道，原文件保持不变。

| 名称 | 本地来源 | 帧数 |
| --- | --- | ---: |
| `muji` | 上游汉化 ZIP 的 `muji_op.mpg` | 2,592 |
| `mbac` | 上游汉化 ZIP 的 `mbac_op.mpg` | 1,050 |
| `mbaa` | 游戏 `Movie/MBAA_OP.mpeg` | 1,951 |
| `ttl` | 游戏 `dat/dat_m_ttl.d` | 420 |
| `vs` | 游戏 `dat/dat_m_vs.d` | 300 |

使用自己准备的 1920 × 1440 PNG 帧序列，放在 `local/frames/<名称>/00000.png` 起的连续编号目录。也可指定本地 [Real-ESRGAN ncnn Vulkan](https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan) 及其自带的 `realesr-animevideov3` 模型，工具不自动下载程序或模型。

```powershell
$game = Read-Host 'Steam game folder'
& $py tools/movies.py mbaa --game $game --frames local/frames
& $py tools/movies.py ttl vs --game $game --upscaler local/sr/realesrgan-ncnn-vulkan.exe
& $py tools/movies.py muji mbac --translation local/MBAACC_CN_Steam.zip --upscaler local/sr/realesrgan-ncnn-vulkan.exe
& $py tools/movies.py muji mbac mbaa ttl vs --verify --game $game --translation local/MBAACC_CN_Steam.zip
```

可按需只处理其中一段。完整构建会使用较大的临时磁盘空间。校验时省略全部源参数会检查文件结构、每块 CRC 和 JPEG 尺寸，提供相应源参数还会逐帧核对 300 个同步采样点。渲染器找不到匹配帧时继续使用游戏原有画面。

## 本机安装测试

构建本地安装器后，可运行 `& $py tests/integration.py --game $game`。它从游戏目录只读复制 11 个版本文件到临时测试目录，使用模拟存档完成安装、校验、故障回退、切换分辨率和还原。请退出游戏并预留足够空间，完整测试建议在构建目录所在分区另留 10 GB。测试结束会清理自己创建的临时副本。
