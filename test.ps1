#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$Python = 'python',
    [switch]$WithMedia
)
$ErrorActionPreference = 'Stop'
$old = $env:MBAACC_MEDIA_TESTS
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:MBAACC_MEDIA_TESTS = if ($WithMedia) { '1' } else { '0' }
    & $Python -X utf8 -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Python tests failed' }
    [void][IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot 'build'))
    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    if (!(Test-Path -LiteralPath $csc)) { $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe' }
    $options = @('/nologo','/utf8output','/codepage:65001','/optimize+','/target:exe','/warn:4',
        '/r:System.Core.dll','/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll',
        '/r:System.Windows.Forms.dll','/r:System.Drawing.dll','/out:build\InstallerTests.exe',
        'tests\InstallerTests.cs','installer\WindowConfig.cs','installer\Content.cs','installer\Changes.cs',
        'installer\PatchEngine.cs')
    & $csc @options
    if ($LASTEXITCODE -ne 0) { throw 'Installer test compilation failed' }
    & .\build\InstallerTests.exe
    if ($LASTEXITCODE -ne 0) { throw 'Installer tests failed' }
} finally {
    $env:MBAACC_MEDIA_TESTS = $old
    Pop-Location
}
