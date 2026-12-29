#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$Zig,
    [string]$Python = 'python',
    [string]$Translation,
    [string]$Assets,
    [switch]$Smoke,
    [switch]$Diagnostics
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with status $LASTEXITCODE" }
}
if ($Assets -and !$Translation) { throw 'Use -Translation with -Assets for the local installer.' }
if ($Translation) { $Translation = (Resolve-Path -LiteralPath $Translation).ProviderPath }
if ($Assets) { $Assets = (Resolve-Path -LiteralPath $Assets).ProviderPath }
$Python = (Get-Command -Name $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
if (!$Zig) {
    $found = Get-Command zig -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $Zig = $found.Source }
    else { $Zig = & $Python -c "import pathlib,ziglang;print(pathlib.Path(ziglang.__file__).parent/'zig.exe')" }
}
if (!$Zig) { throw 'Install Zig 0.13.0 or pass -Zig <path to zig.exe>.' }
$Zig = (Resolve-Path -LiteralPath $Zig).ProviderPath
$version = & $Zig version
if ($version -ne '0.13.0') { throw "Expected Zig 0.13.0, found $version" }
$header = Join-Path (Split-Path -Parent $Zig) 'lib\libc\include\any-windows-any\d3d9.h'
$oldGlobal = $env:ZIG_GLOBAL_CACHE_DIR
$oldLocal = $env:ZIG_LOCAL_CACHE_DIR
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PSScriptRoot 'build\zig-global'
    $env:ZIG_LOCAL_CACHE_DIR = Join-Path $PSScriptRoot 'build\zig-local'
    foreach ($d in 'build','dist\renderer\MBAACC_HD') {
        [void][System.IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot $d))
    }
    Write-Host 'Generating Direct3D bindings and compiling pixel shaders'
    Invoke-Checked $Python @('-X','utf8','tools/bindings.py',$header,'build/device_api.h')
    $common = @('cc','-target','x86-windows-gnu','-O2','-std=c11','-s','-Wall',
        '-Wno-incompatible-pointer-types-discards-qualifiers','-Werror','-Wno-unused-function','-msse2')
    Invoke-Checked $Zig ($common + @('renderer/build_filters.c','-o','build/filters.exe','-ld3dcompiler_47'))
    Invoke-Checked '.\build\filters.exe' @('renderer/filters.hlsl','build/shaders.h')
    $render = $common + @('-Ibuild','-Irenderer')
    if ($Diagnostics) { $render += '-DMBA_RENDER_STATS' }
    Write-Host 'Building x86 renderer'
    Invoke-Checked $Zig ($render + @('renderer/display.c','renderer/device.def','-shared','-o','build/d3d9.dll','-lcabinet','-lole32'))
    Copy-Item -LiteralPath 'build\d3d9.dll' -Destination 'dist\renderer\d3d9.dll' -Force
    Copy-Item -LiteralPath 'config\settings.ini' -Destination 'dist\renderer\MBAACC_HD\settings.ini' -Force
    Copy-Item -LiteralPath 'LICENSE' -Destination 'dist\renderer\LICENSE' -Force
    Copy-Item -LiteralPath 'NOTICE.md' -Destination 'dist\renderer\NOTICE.md' -Force
    $toolchain = Split-Path -Parent $Zig
    Copy-Item -LiteralPath (Join-Path $toolchain 'LICENSE') -Destination 'dist\renderer\Zig-LICENSE.txt' -Force
    Copy-Item -LiteralPath (Join-Path $toolchain 'lib\libc\mingw\COPYING') -Destination 'dist\renderer\MinGW-w64-COPYING.txt' -Force
    Copy-Item -LiteralPath 'docs\QuickStart.md' -Destination 'dist\renderer\QuickStart.md' -Force
    Write-Host 'Ready in dist\renderer'
    if ($Smoke) {
        [void][System.IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot 'build\smoke\MBAACC_HD'))
        Invoke-Checked $Zig ($render + @('tests/smoke.c','-o','build/smoke/MBAA.exe','-luser32'))
        Copy-Item -LiteralPath 'build\d3d9.dll' -Destination 'build\smoke\d3d9.dll' -Force
        Copy-Item -LiteralPath 'config\settings.ini' -Destination 'build\smoke\MBAACC_HD\settings.ini' -Force
        Invoke-Checked '.\build\smoke\MBAA.exe' @()
    }
    if ($Translation) {
        $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
        if (!(Test-Path -LiteralPath $csc)) { $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe' }
        $pack = @('-X','utf8','tools/package.py','--translation',$Translation)
        if ($Assets) { $pack += @('--assets',$Assets) }
        Invoke-Checked $Python $pack
        $sources = @('installer\WindowConfig.cs','installer\Content.cs','installer\Changes.cs','installer\PatchEngine.cs')
        $options = @('/nologo','/utf8output','/codepage:65001','/optimize+','/platform:anycpu','/warn:4',
            '/r:System.Core.dll','/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll',
            '/r:System.Windows.Forms.dll','/r:System.Drawing.dll','/resource:build\content.idx,content.idx')
        Invoke-Checked $csc ($options + @('/target:winexe','/win32manifest:installer\Patch.manifest',
            '/out:dist\installer\MBAACC-HD-CN.exe','installer\App.cs') + $sources)
        Copy-Item -LiteralPath 'LICENSE' -Destination 'dist\installer\LICENSE' -Force
        Copy-Item -LiteralPath 'NOTICE.md' -Destination 'dist\installer\NOTICE.md' -Force
        Copy-Item -LiteralPath 'dist\renderer\Zig-LICENSE.txt','dist\renderer\MinGW-w64-COPYING.txt' -Destination 'dist\installer' -Force
        $p = Start-Process -FilePath '.\dist\installer\MBAACC-HD-CN.exe' -ArgumentList '--verify-payload' -WindowStyle Hidden -Wait -PassThru
        if ($p.ExitCode -ne 0) { throw 'Local payload verification failed.' }
        Write-Host 'Verified local build in dist\installer. Keep its Data folder private.'
    }
} finally {
    Pop-Location
    $env:ZIG_GLOBAL_CACHE_DIR = $oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR = $oldLocal
}
