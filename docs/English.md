# MBAACC HD Remaster

[简体中文](../README.md) · [Download the renderer](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/releases/latest) · [MIT](../LICENSE) · [Credits and removal requests](../NOTICE.md)

An unofficial Direct3D 9 renderer, asset toolset and local installer for the Windows Steam edition of *MELTY BLOOD Actress Again Current Code*. The default 3× setting draws the central 4:3 view at 1920 × 1440 in a 2560 × 1440 window. The original side panels, game coordinates and combat timing are preserved. The renderer smooths sprites, scenery and the final composite.

**Simplified Chinese text comes from [Cloud2333 / MBAACC Story All-in-One v2.2](https://github.com/Cloud2333/MBAACC-Story-All-In-One/releases/tag/v2.2).** The [upstream notes](https://github.com/Cloud2333/MBAACC-Story-All-In-One/blob/v2.2/README.zh-CN.md) describe the translations as AI-produced. Obtain that package directly from its author. Original authors and rights holders can [contact the maintainer](https://github.com/mingtaoxie145-creator/MBAACC-HD-Remaster/issues/new) to request removal. The maintainer will review reports promptly and remove infringing material or links.

## Playing

1. Exit the game and back up any existing `d3d9.dll`, `MBAACC_HD` and `System\_App.ini` before installing. If you used a previous integrated installer, restore the installation through that installer first.
2. Place the released `d3d9.dll` and `MBAACC_HD` folder next to `MBAA.exe`. Never place this DLL in the Windows system directory.
3. Set the window dimensions in the game. For 1440p, you can also edit the existing `[System]` section of `System\_App.ini` with the game closed. Set `Windowed=1`, `ScreenW=2560`, `ScreenH=1440`, `Bpp=32`, `AspectRatio=0`. Leave all other settings intact.
4. Launch the game through Steam. Check `MBAACC_HD/display.log` for `internal=1920x1440 multiplier=3 AA=2`. A value of `rows=0` is expected without a custom texture pack.
5. If needed, lower `RenderScale` to 2 in `MBAACC_HD/settings.ini`. Set `Enabled=0` to disable the renderer. To uninstall, move the added files out of the game folder and restore your backups.

This release contains no game files, translations, redrawn art, fonts or videos. Without extra files the renderer uses the original textures. Optional `artwork.mbh` files add texture replacements. Optional MBV files display enhanced video frames while the game controls audio and playback.

## Build on Windows

Use Python 3.12 x64 and Zig 0.13.0. Run PowerShell from the repository root.

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install ziglang==0.13.0
.\build.ps1 -Python $py
.\test.ps1 -Python $py
```

The redistributable renderer is generated under `dist\renderer`. Run `.\build.ps1 -Python $py -Smoke` to test the compiled DLL with a hidden Direct3D window, synthetic shapes, pixel readback and device reset. To test the optional authoring tools, install `requirements.txt` and run `.\test.ps1 -Python $py -WithMedia`.

The WinForms installer uses .NET Framework 4.8. It requires the original v2.2 Steam ZIP. The optional `-Assets` folder accepts your own MBH and MBV files.

```powershell
.\build.ps1 -Python $py -Translation local/MBAACC_CN_Steam.zip
.\build.ps1 -Python $py -Translation local/MBAACC_CN_Steam.zip -Assets local/assets
```

The installer is generated in `dist\installer`. Keep its adjacent `Data` folder private. It contains third-party material. The Chinese-language installer validates the Steam build, preserves saves, supports rollback and can restore a previous installation. See the [asset guide](Assets.md) for local texture and video commands and the [architecture guide](Architecture.md) for format details.

## License

The project's original source and documentation are released under the [MIT license](../LICENSE). Keep the copyright and license notice when redistributing. Third-party works remain subject to their own terms. See [NOTICE.md](../NOTICE.md).
