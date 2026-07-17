# WorkBuddy 每日领取积分脚本

这个版本以 GitHub 项目 [WorkBuddy-Checkin](https://github.com/xu17100100-sudo/WorkBuddy-Checkin) 的流程为基础，针对当前 WorkBuddy 界面重新验证并改写。

## 当前验证结果

- 当前 WorkBuddy 界面版本显示为 `v5.0.5`。
- 点击左下角账户“徐宏达”后，出现账户上拉抽屉。
- 抽屉中显示“每日可领 100 通用积分”。
- 实测点击后出现“领取成功！获得 100 Credits”，余额增加 100，按钮变为禁用的“今日已领”。
- 检测到新版本提示时，脚本只记录并跳过，不会点击“更新日志”“升级”或“重启升级”。

## 和旧脚本的主要区别

旧脚本依赖头像图片、固定比例和 OpenCV 深色矩形检测。新版优先使用 Windows UI Automation：

1. 通过窗口标题找到 WorkBuddy，不依赖窗口固定位置。
2. 通过底部 `MenuItem` 找到账户，不依赖姓名文字和固定坐标。
3. 账户抽屉内的领取按钮必须位于 `Menu` 容器中，避免误点页面底部同名卡片。
4. 领取完成后必须看到“今日已领”或成功提示才记为成功。
5. 本地日期状态文件防止同一天多次登录时重复运行。

## 手动运行

推荐使用 WorkBuddy 自带 Python：

```powershell
& "$env:USERPROFILE\.workbuddy\binaries\python\versions\3.13.12\python.exe" .\checkin.py
```

只扫描当前界面、不点击任何控件：

```powershell
& "$env:USERPROFILE\.workbuddy\binaries\python\versions\3.13.12\python.exe" .\checkin.py --inspect
```

需要忽略本地日期状态重新检查时：

```powershell
& "$env:USERPROFILE\.workbuddy\binaries\python\versions\3.13.12\python.exe" .\checkin.py --force
```

`--force` 仍然不会点击已经是“今日已领”的禁用按钮。

## 安装登录后每日任务

在本目录执行：

```powershell
pwsh -ExecutionPolicy Bypass -File .\install_daily_task.ps1
```

任务名称为 `WorkBuddy 每日领取积分`，触发条件是当前用户登录。任务只启动 WorkBuddy 正常程序和领取脚本，不会启动更新安装包。

查看任务：

```powershell
Get-ScheduledTask -TaskName 'WorkBuddy 每日领取积分'
```

如需移除任务：

```powershell
Unregister-ScheduledTask -TaskName 'WorkBuddy 每日领取积分' -Confirm:$false
```

## 日志与安全行为

- 日志目录：`logs`。
- 成功后默认保存本地结果截图。
- 状态文件：`workbuddy_checkin_state.json`。
- 未登录、窗口未加载或账户控件找不到时，脚本失败退出，不会尝试输入账号密码。
- 任何包含“重启升级”“立即升级”“下载更新”“安装更新”的控件只记录，不点击。

