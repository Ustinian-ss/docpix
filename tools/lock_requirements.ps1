#Requires -Version 5.1
<#
.SYNOPSIS
    重新生成 requirements.lock（完整环境锁定）。

.DESCRIPTION
    把当前 .venv 里所有依赖的精确版本冻结进 requirements.lock。

    正确用法：先在一个**干净**的 .venv 里按 requirements.txt +
    requirements-ocr.txt 装一遍、跑通测试，然后再执行本脚本 —— 这样锁出来的
    才是「已经验证过」的组合。

.NOTES
    本文件必须保存为 UTF-8 with BOM，否则 PowerShell 5.1 会按 ANSI 解析中文注释。
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Lock = Join-Path $Root 'requirements.lock'

if (-not (Test-Path -LiteralPath $Python)) {
    throw "找不到虚拟环境解释器：$Python`n请先执行：python -m venv .venv"
}

$frozen = & $Python -m pip freeze --exclude-editable --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw 'pip freeze 失败' }

# 这三个不锁：由解释器/打包器自行决定，锁死反而容易和别的环境打架；
# 本地项目自身也不能锁。
$skip = '^(pip|setuptools|wheel|docpix)=='
$pinned = @($frozen | Where-Object { $_ -and $_ -notmatch $skip } | Sort-Object)

if ($pinned.Count -eq 0) { throw 'pip freeze 没有返回任何包，检查虚拟环境是否装好依赖' }

$pyVersion = & $Python -c "import sys; print('%d.%d.%d' % sys.version_info[:3])"

$header = @(
    '# docpix 完整环境锁定 —— 由 tools/lock_requirements.ps1 生成，请勿手改'
    '#'
    "#   Python   : $pyVersion"
    "#   平台     : Windows x64"
    "#   生成时间 : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    '#'
    '# 用法：pip install -r requirements.lock 可以复现出与验证时一致的依赖组合。'
    '# 范围：既含运行时（含 ocrmypdf/OCR），也含 pytest / ruff / pyinstaller 等'
    '#       开发与打包工具；只要最小运行时请用 requirements.txt。'
    '#'
    '# 为什么需要锁：requirements.txt 用的是 >= 约束，上游一旦发破坏性大版本'
    '#（例如 pypdf 7.0 移除 replace_contents），代码就会在别人机器上直接崩，'
    '# 而本地因为装的是旧版看不出问题。'
    ''
)

# 用不带 BOM 的 UTF-8 写：pip 解析带 BOM 的 requirements 文件会报错
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$lines = @($header) + $pinned
[System.IO.File]::WriteAllLines($Lock, $lines, $utf8NoBom)

Write-Host "已写入 $Lock（$($pinned.Count) 个包，Python $pyVersion）"
