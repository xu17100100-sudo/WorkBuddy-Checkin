# WorkBuddy 每日领取积分最终闭环脚本

本项目以 [WorkBuddy-Checkin](https://github.com/xu17100100-sudo/WorkBuddy-Checkin) 原项目为基础，针对当前 WorkBuddy 界面重新验证并升级为每日闭环版。

## 先说清楚运行方式

- 脚本本身是纯本机自动化：不调用大模型、不使用浏览器、不主动访问网络，也不需要每天重新扫描或标定页面。
- 积分领取是 WorkBuddy 的在线业务，所以 WorkBuddy 在领取时必须已登录并能联网；脚本无法在离线状态凭空领取积分。
- 脚本使用 Windows UI Automation 找窗口和控件，窗口被移动、缩放或最小化后会先恢复并置前，不依赖固定屏幕坐标。只有 UI Automation 暂时没有账户节点时，才使用窗口相对左下角的安全兜底位置。

## 每日完整闭环

1. WorkBuddy 没有运行时，脚本启动已安装的 WorkBuddy；已经运行时，脚本恢复并置前原窗口。
2. 点击左下角账户，打开上拉抽屉。
3. 读取领取前积分余额，只点击账户抽屉内的“立即领取”“领取礼物”或“领取积分”。
4. 领取后等待“今日已领”或成功提示，并确认余额至少增加 100；失败会自动重试，默认最多 3 次。
5. 写入结果 JSON、中文日志和成功/失败截图，并尝试发送 Windows 本地通知。
6. 关闭账户抽屉，再通过正常窗口关闭 WorkBuddy；不强制结束进程。

如果当天已经领取，脚本识别“今日已领”后不会重复点击，也会完成抽屉和窗口收尾。

## 当前界面验证

在本机当前 WorkBuddy `v5.0.5` 上已验证：

- 左下角账户入口可用；
- 抽屉显示每日 100 通用积分；
- 成功后按钮变为“今日已领”，余额由 `1624.67` 增加到 `1724.67`；
- 真实闭环回放识别到“今日已领”，未重复点击，结果文件记录 `app_closed: true`，窗口已消失；
- 遇到“升级”“立即升级”“重启升级”“下载更新”“安装更新”等提示时，只记录并跳过，不会点击升级或重启。

## 手动运行

推荐使用 WorkBuddy 自带 Python：

```powershell
& "$env:USERPROFILE\.workbuddy\binaries\python\versions\3.13.12\python.exe" .\checkin.py
```

只扫描当前界面、不点击账户、领取或升级控件：

```powershell
& "$env:USERPROFILE\.workbuddy\binaries\python\versions\3.13.12\python.exe" .\checkin.py --inspect
```

忽略本地日期状态重新运行一次：

```powershell
& "$env:USERPROFILE\.workbuddy\binaries\python\versions\3.13.12\python.exe" .\checkin.py --force
```

`--force` 仍然不会点击已经显示“今日已领”的按钮。调试时可以使用 `--keep-app-open` 保持程序打开；每日任务不使用这个参数。

## 安装每日自动任务

在脚本目录执行：

```powershell
pwsh -ExecutionPolicy Bypass -File .\install_daily_task.ps1
```

安装器会创建当前用户交互任务 `WorkBuddy 每日领取积分`，包含两个触发器：

- 当前用户登录后尝试一次；
- 每天 09:00 尝试一次；如果电脑当时不可用，设置为在条件满足时启动。

两个触发器共用日期状态和“同一时间只运行一个实例”设置，不会造成同一天重复领取。

查看任务：

```powershell
Get-ScheduledTask -TaskName 'WorkBuddy 每日领取积分'
Get-ScheduledTask -TaskName 'WorkBuddy 每日领取积分' | Get-ScheduledTaskInfo
```

如需移除任务：

```powershell
Unregister-ScheduledTask -TaskName 'WorkBuddy 每日领取积分' -Confirm:$false
```

## 结果、异常和排查

- `last_result.json`：最后一次完整结果，包含状态、领取前后余额、增量、尝试次数、截图路径、抽屉是否关闭、WorkBuddy 是否关闭和错误信息。
- `logs`：按日期保存中文执行日志。
- `logs\success_*.png`、`logs\failure_*.png`：成功或失败时的桌面证据截图。
- 进程退出码为 `0` 表示已确认成功或当天已领，退出码为 `1` 表示没有确认成功；计划任务中可用 `LastTaskResult` 检查。
- 未登录、窗口加载超时、控件改版、网络业务失败等情况不会输入账号密码；脚本会记录失败原因并重试，最终把失败状态和截图留下。
- 脚本不会自动升级 WorkBuddy，也不会点击升级、检查更新或重启升级入口。
