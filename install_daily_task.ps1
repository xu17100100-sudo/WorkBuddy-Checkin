# WorkBuddy 每日领取积分任务安装脚本。
# 任务使用当前用户交互桌面运行，不需要管理员权限，也不会启动升级程序。

$ErrorActionPreference = "Stop"

$根目录 = Split-Path -Parent $MyInvocation.MyCommand.Path
$脚本路径 = Join-Path $根目录 "checkin.py"
$任务名称 = "WorkBuddy 每日领取积分"
$登录用户 = "$env:USERDOMAIN\$env:USERNAME"

$候选Python = @(
    (Join-Path $env:USERPROFILE ".workbuddy\binaries\python\versions\3.13.12\python.exe"),
    (Join-Path $env:USERPROFILE ".workbuddy\binaries\python\versions\3.13.12\pythonw.exe")
)
$Python路径 = $候选Python | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

if (-not $Python路径) {
    throw "未找到 WorkBuddy 自带 Python，请先确认 WorkBuddy 已安装。"
}
if (-not (Test-Path -LiteralPath $脚本路径)) {
    throw "未找到脚本：$脚本路径"
}

$动作 = New-ScheduledTaskAction `
    -Execute $Python路径 `
    -Argument ('"{0}"' -f $脚本路径)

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
Write-Host "使用的 Python：$Python路径"
Write-Host "脚本路径：$脚本路径"
Write-Host "触发条件：当前用户登录；每天 09:00；错过后在可用时启动"
Write-Host "验证命令：Get-ScheduledTask -TaskName '$任务名称'"
