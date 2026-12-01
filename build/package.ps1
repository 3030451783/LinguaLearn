# LinguaLearn 一键打包脚本
# 用法：
#   powershell -ExecutionPolicy Bypass -File build\package.ps1
#
# 可选代码签名（不设置环境变量则自动跳过）：
#   $env:LINGUALEARN_SIGN_PFX      = "C:\path\to\cert.pfx"
#   $env:LINGUALEARN_SIGN_PASSWORD = "证书密码"
#
# 产物：
#   release\LinguaLearn.exe        单文件版（听力音频外置到 release\audio）
#   release\LinguaLearn\           目录版（音频内置）
#   release\installer\LinguaLearn-Setup-*.exe
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# ---------- 0. 版本统一：以 config.py 为唯一来源并校验三处一致 ----------
$configText = Get-Content "config.py" -Raw -Encoding UTF8
if ($configText -match 'APP_VERSION\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"') {
    $appVersion = $Matches[1]
} else {
    throw "0x01 无法从 config.py 读取 APP_VERSION"
}

$issText = Get-Content "build\installer.iss" -Raw -Encoding UTF8
if ($issText -match '#define\s+MyAppVersion\s+"([^"]+)"') {
    if ($Matches[1] -ne $appVersion) {
        throw "0x02 版本不一致：installer.iss=$($Matches[1])，config.py=$appVersion"
    }
}

$latestVersion = (Get-Content "latest.json" -Raw -Encoding UTF8 | ConvertFrom-Json).version
if ($latestVersion -ne $appVersion) {
    throw "0x03 版本不一致：latest.json=$latestVersion，config.py=$appVersion"
}

Write-Host "[build] 版本 $appVersion 三处一致，校验通过"

# ---------- 1. 关闭正在运行的旧版本，避免文件被占用 ----------
$running = Get-Process -Name LinguaLearn -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "[build] 关闭正在运行的 LinguaLearn"
    $running | Stop-Process -Force
    Start-Sleep -Milliseconds 800
}

# ---------- 2. 打包单文件版 + 目录版 ----------
Write-Host "[build] PyInstaller 单文件版"
python -m PyInstaller "build\LinguaLearn-onefile.spec" --distpath release --workpath build\LinguaLearn-onefile --noconfirm
if ($LASTEXITCODE -ne 0) { throw "单文件打包失败" }

Write-Host "[build] PyInstaller 目录版"
python -m PyInstaller "build\LinguaLearn.spec" --distpath release --workpath build\LinguaLearn --noconfirm
if ($LASTEXITCODE -ne 0) { throw "目录版打包失败" }

# ---------- 3. 听力音频外置：static\audio -> release\audio ----------
$audioSrc = Join-Path $root "static\audio"
$audioDst = Join-Path $root "release\audio"
if (Test-Path $audioSrc) {
    if (Test-Path $audioDst) { Remove-Item $audioDst -Recurse -Force }
    Copy-Item -Path $audioSrc -Destination $audioDst -Recurse -Force
    $count = (Get-ChildItem -Path $audioDst -Recurse -File | Measure-Object).Count
    Write-Host "[build] 音频已外置到 release\audio（$count 个文件）"
}

# ---------- 4. 可选代码签名 ----------
function Find-SignTool {
    $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $sdk = Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"
    if (Test-Path $sdk) {
        $hit = Get-ChildItem $sdk -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match '\\x64\\' } |
            Sort-Object FullName -Descending |
            Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

$pfx = $env:LINGUALEARN_SIGN_PFX
$pfxPassword = $env:LINGUALEARN_SIGN_PASSWORD
$signtool = $null
if ($pfx) {
    if (-not (Test-Path $pfx)) { throw "找不到签名证书: $pfx" }
    $signtool = Find-SignTool
    if (-not $signtool) {
        Write-Warning "[sign] 未找到 signtool.exe（需安装 Windows SDK），已跳过签名"
    }
}

if ($pfx -and $signtool) {
    $targets = @(
        (Join-Path $root "release\LinguaLearn\LinguaLearn.exe"),
        (Join-Path $root "release\LinguaLearn.exe")
    )
    foreach ($file in $targets) {
        if (-not (Test-Path $file)) { continue }
        Write-Host "[sign] 签名 $file"
        $signArgs = @("sign", "/fd", "SHA256", "/f", $pfx,
                      "/tr", "http://timestamp.digicert.com", "/td", "SHA256")
        if ($pfxPassword) { $signArgs += @("/p", $pfxPassword) }
        $signArgs += $file
        & $signtool @signArgs
        if ($LASTEXITCODE -ne 0) { throw "签名失败: $file" }
    }
} else {
    Write-Host "[sign] 未配置 LINGUALEARN_SIGN_PFX，跳过代码签名"
}

# ---------- 5. 生成安装包 ----------
$iscc = $env:LINGUALEARN_ISCC
if (-not $iscc) {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    $iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($iscc) {
    Write-Host "[build] Inno Setup 安装包 $appVersion"
    & $iscc "/DMyAppVersion=$appVersion" "build\installer.iss"
    if ($LASTEXITCODE -ne 0) { throw "安装包编译失败" }
    $setup = Get-ChildItem "release\installer\LinguaLearn-Setup-*.exe" |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($setup -and $pfx -and $signtool) {
        Write-Host "[sign] 签名 $($setup.FullName)"
        $signArgs = @("sign", "/fd", "SHA256", "/f", $pfx,
                      "/tr", "http://timestamp.digicert.com", "/td", "SHA256")
        if ($pfxPassword) { $signArgs += @("/p", $pfxPassword) }
        $signArgs += $setup.FullName
        & $signtool @signArgs
        if ($LASTEXITCODE -ne 0) { throw "安装包签名失败" }
    }
} else {
    Write-Warning "[build] 未找到 Inno Setup 的 ISCC.exe，跳过安装包"
}

Write-Host "[build] 完成：release\LinguaLearn.exe / release\LinguaLearn\ / release\installer\"
