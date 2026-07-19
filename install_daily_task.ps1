# WorkBuddy 每日领取积分任务安装脚本。
# 任务使用当前用户交互桌面运行，不需要管理员权限，也不会启动升级程序。

$ErrorActionPreference = "Stop"

$根目录 = Split-Path -Parent $MyInvocation.MyCommand.Path
$脚本路径 = Join-Path $根目录 "checkin.py"
$依赖文件 = Join-Path $根目录 "requirements.txt"
$运行环境目录 = Join-Path $根目录 ".venv"
$运行环境Python = Join-Path $运行环境目录 "Scripts\python.exe"
$运行环境Pythonw = Join-Path $运行环境目录 "Scripts\pythonw.exe"
$依赖镜像 = "https://mirrors.aliyun.com/pypi/simple"
$任务名称 = "WorkBuddy 每日领取积分"
$登录用户 = "$env:USERDOMAIN\$env:USERNAME"

$候选Python = @()
try {
    $系统Python = & py -3.13 -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $系统Python) {
        $候选Python += $系统Python.Trim()
    }
} catch {
    # 未安装 Python Launcher 时继续使用后备路径。
}
$候选Python += @(
    (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"),
    (Join-Path $env:USERPROFILE ".workbuddy\binaries\python\versions\3.13.12\python.exe")
)
$Python路径 = $候选Python | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

if (-not $Python路径) {
    throw "未找到可用 Python。请安装 Python 3.13 后重新运行本安装脚本。"
}
if (-not (Test-Path -LiteralPath $脚本路径)) {
    throw "未找到脚本：$脚本路径"
}
if (-not (Test-Path -LiteralPath $依赖文件)) {
    throw "未找到依赖文件：$依赖文件"
}

if (-not (Test-Path -LiteralPath $运行环境Python)) {
    Write-Host "正在创建项目专用运行环境：$运行环境目录"
    & $Python路径 -m venv --copies $运行环境目录
    if ($LASTEXITCODE -ne 0) {
        throw "创建项目专用运行环境失败。"
    }
}

& $运行环境Python -c "import pywinauto, PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "正在安装本机自动化依赖，仅在安装或修复时需要联网。"
    & $运行环境Python -m pip install --disable-pip-version-check --index-url $依赖镜像 -r $依赖文件
    if ($LASTEXITCODE -ne 0) {
        throw "安装自动化依赖失败，计划任务未更新。"
    }
}

$任务Python = if (Test-Path -LiteralPath $运行环境Pythonw) {
    $运行环境Pythonw
} else {
    $运行环境Python
}

$动作 = New-ScheduledTaskAction `
    -Execute $任务Python `
    -Argument ('"{0}"' -f $脚本路径) `
    -WorkingDirectory $根目录

# 登录后先尝试一次，并在每天 09:00 再尝试一次。
# 两个触发器都指向同一个本地脚本；脚本自身用日期状态避免同一天重复领取。
$登录触发器 = New-ScheduledTaskTrigger -AtLogOn -User $登录用户
$每日触发器 = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours(9))
$触发器 = @($登录触发器, $每日触发器)
$设置 = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$主体 = New-ScheduledTaskPrincipal `
    -UserId $登录用户 `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $任务名称 `
    -Action $动作 `
    -Trigger $触发器 `
    -Settings $设置 `
    -Principal $主体 `
    -Description "登录后和每天 09:00 自动领取 WorkBuddy 每日 100 积分；不执行升级和重启升级。" `
    -Force | Out-Null

Write-Host "已安装任务：$任务名称"
Write-Host "基础 Python：$Python路径"
Write-Host "任务运行环境：$运行环境Python"
Write-Host "任务执行程序：$任务Python"
Write-Host "脚本路径：$脚本路径"
Write-Host "触发条件：当前用户登录；每天 09:00；错过后在可用时启动"
Write-Host "验证命令：Get-ScheduledTask -TaskName '$任务名称'"
