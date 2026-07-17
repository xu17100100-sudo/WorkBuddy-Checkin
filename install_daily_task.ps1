# WorkBuddy 每日领取积分任务安装脚本。
# 任务只在当前用户登录后运行，不需要管理员权限，也不会启动升级程序。

$ErrorActionPreference = "Stop"

$根目录 = Split-Path -Parent $MyInvocation.MyCommand.Path
$脚本路径 = Join-Path $根目录 "checkin.py"
$任务名称 = "WorkBuddy 每日领取积分"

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

# 登录后触发；脚本自身会等待 WorkBuddy 窗口，并用日期状态避免重复领取。
$触发器 = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$设置 = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$主体 = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $任务名称 `
    -Action $动作 `
    -Trigger $触发器 `
    -Settings $设置 `
    -Principal $主体 `
    -Description "登录后自动领取 WorkBuddy 每日 100 积分；不执行升级和重启升级。" `
    -Force | Out-Null

Write-Host "已安装任务：$任务名称"
Write-Host "使用的 Python：$Python路径"
Write-Host "脚本路径：$脚本路径"
Write-Host "验证命令：Get-ScheduledTask -TaskName '$任务名称'"

