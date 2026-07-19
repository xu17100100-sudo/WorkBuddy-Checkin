#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy 每日积分领取最终闭环脚本。

执行链路：
1. 找到或启动 WorkBuddy，并恢复、置前窗口；
2. 打开账户抽屉，读取领取前积分余额；
3. 只点击抽屉内的“立即领取”/“领取礼物”/“领取积分”；
4. 同时确认“今日已领”、成功提示和余额至少增加 100；
5. 写入本地结果、日志和截图，必要时发送 Windows 本地通知；
6. 成功后正常关闭 WorkBuddy，下一次从干净状态重新开始。

脚本本身不调用大模型、不访问网络、不使用浏览器。实际积分业务由 WorkBuddy
自身连接服务端完成，因此 WorkBuddy 领取时必须处于已登录且可联网状态。
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Optional


Desktop: Any = None
mouse: Any = None


脚本目录 = Path(__file__).resolve().parent
日志目录 = 脚本目录 / "logs"
状态文件 = 脚本目录 / "last_result.json"
旧状态文件 = 脚本目录 / "workbuddy_checkin_state.json"
默认程序路径 = Path(
    os.environ.get(
        "WORKBUDDY_EXE",
        Path.home() / "AppData" / "Local" / "Programs" / "WorkBuddy" / "WorkBuddy.exe",
    )
)

就绪文字 = ("立即领取", "领取礼物", "领取积分")
完成文字 = ("今日已领", "已领取", "今日已领取")
进行中文字 = ("领取中", "领取中...")
升级危险文字 = ("升级", "检查更新", "重启升级", "立即升级", "下载更新", "安装更新")
系统菜单文字 = {"WorkBuddy WorkBuddy", "编辑(E)", "窗口(W)", "帮助(H)"}
余额表达式 = re.compile(r"积分余额\s*[:：]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)")
积分卡进度表达式 = re.compile(
    r"本期已领\s*(\d+)\s*天.*?累计\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*通用积分",
    re.S,
)


class 领取异常(RuntimeError):
    """领取流程无法安全完成。"""


def 确保自动化依赖() -> None:
    """在写入运行日志后再加载 UI Automation，避免缺少依赖时无声退出。"""
    global Desktop, mouse
    if Desktop is not None and mouse is not None:
        return
    try:
        from pywinauto import Desktop as 桌面类, mouse as 鼠标模块
    except ImportError as 异常:
        raise 领取异常(
            "缺少 pywinauto 自动化依赖。请重新运行 install_daily_task.ps1 修复项目运行环境。"
        ) from 异常
    Desktop = 桌面类
    mouse = 鼠标模块


@dataclass
class 运行上下文:
    """记录本次运行使用的 WorkBuddy 窗口和启动归属。"""

    window: Any
    started_by_script: bool


def 记录(消息: str) -> None:
    """同时输出并保存中文日志。"""
    日志目录.mkdir(parents=True, exist_ok=True)
    行 = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {消息}"
    try:
        print(行, flush=True)
    except UnicodeEncodeError:
        编码 = getattr(sys.stdout, "encoding", None) or "utf-8"
        可输出 = 行.encode(编码, errors="replace").decode(编码, errors="replace")
        print(可输出, flush=True)
    日志文件 = 日志目录 / f"{datetime.now():%Y-%m-%d}.log"
    try:
        with 日志文件.open("a", encoding="utf-8") as 文件:
            文件.write(行 + "\n")
    except OSError:
        # 日志失败不应改变领取结果。
        pass


def 控件文字(控件: Any) -> str:
    """读取控件可见名称并压缩多余空白。"""
    for 读取 in (
        lambda: 控件.window_text(),
        lambda: 控件.element_info.name,
    ):
        try:
            文字 = str(读取() or "").strip()
        except Exception:
            文字 = ""
        if 文字:
            return " ".join(文字.split())
    return ""


def 控件矩形(控件: Any) -> Any:
    try:
        return 控件.rectangle()
    except Exception:
        return None


def 控件类型(控件: Any) -> str:
    try:
        return str(控件.element_info.control_type or "")
    except Exception:
        return ""


def 可见控件(窗口: Any, control_type: Optional[str] = None) -> Iterable[Any]:
    """返回当前窗口的可访问控件，单个失效控件不会中断扫描。"""
    try:
        控件列表 = 窗口.descendants(control_type=control_type) if control_type else 窗口.descendants()
    except Exception:
        return ()

    结果 = []
    for 控件 in 控件列表:
        try:
            if 控件.is_visible():
                结果.append(控件)
        except Exception:
            # Electron 页面刷新时可能产生短暂失效节点，跳过即可。
            continue
    return 结果


def 包含祖先菜单(控件: Any) -> bool:
    """判断按钮是否位于账户上拉抽屉的 Menu 容器内。"""
    当前 = 控件
    for _ in range(5):
        try:
            当前 = 当前.parent()
        except Exception:
            return False
        if 当前 is None:
            return False
        if 控件类型(当前) == "Menu":
            return True
    return False


def 新版积分卡区域(窗口: Any) -> Any:
    """定位同时含 Buddy 加油站、每日可领和通用积分的新版每日积分卡。"""
    关键控件 = []
    for 控件 in 可见控件(窗口):
        文字 = 控件文字(控件)
        类型 = 控件类型(控件)
        矩形 = 控件矩形(控件)
        if not 矩形 or 类型 in {"Document", "Pane", "Window"} or len(文字) > 160:
            continue
        if (
            "Buddy加油站" in 文字
            or "每日可领" in 文字
            or re.search(r"\d+\s*通用积分", 文字)
        ):
            关键控件.append(矩形)
    if len(关键控件) < 3:
        return None
    左 = min(矩形.left for 矩形 in 关键控件)
    上 = min(矩形.top for 矩形 in 关键控件)
    右 = max(矩形.right for 矩形 in 关键控件)
    下 = max(矩形.bottom for 矩形 in 关键控件)
    return 左, 上, 右, 下


def 找到新版积分卡领取按钮(窗口: Any) -> tuple[Any, str] | tuple[None, str]:
    """只接受紧邻新版每日积分卡的领取按钮，避免点击其他同名入口。"""
    区域 = 新版积分卡区域(窗口)
    if 区域 is None:
        return None, ""
    左, 上, 右, 下 = 区域
    候选 = []
    for 控件 in 可见控件(窗口, control_type="Button"):
        文字 = 控件文字(控件)
        类型 = 领取按钮类型(文字)
        矩形 = 控件矩形(控件)
        if not 类型 or not 矩形:
            continue
        横向相邻 = 矩形.right >= 左 - 90 and 矩形.left <= 右 + 90
        纵向相邻 = 矩形.top >= 上 - 30 and 矩形.top <= 下 + 140
        if not (横向相邻 and 纵向相邻):
            continue
        try:
            可用 = 控件.is_enabled()
        except Exception:
            可用 = False
        优先级 = {"就绪": 3, "进行中": 2, "完成": 1}[类型]
        候选.append((优先级, 可用, 控件, 类型))
    if not 候选:
        return None, ""
    候选.sort(key=lambda 项: (项[0], 项[1]), reverse=True)
    _, _, 控件, 类型 = 候选[0]
    return 控件, 类型


def 等待(条件: Callable[[], Any], 超时: float, 间隔: float = 0.35) -> Any:
    """轮询条件，兼容 WorkBuddy 页面异步刷新。"""
    截止 = time.monotonic() + 超时
    最后异常: Optional[Exception] = None
    while time.monotonic() < 截止:
        try:
            结果 = 条件()
            if 结果:
                return 结果
        except Exception as 异常:
            最后异常 = 异常
        time.sleep(间隔)
    if 最后异常:
        raise 领取异常(f"等待界面状态超时：{最后异常}") from 最后异常
    return None


def 进程可执行文件名(进程ID: int) -> str:
    """读取窗口所属进程名，避免把控制台标题中的 WorkBuddy 误判为主程序。"""
    查询权限 = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
    句柄 = ctypes.windll.kernel32.OpenProcess(查询权限, False, 进程ID)
    if not 句柄:
        return ""
    try:
        缓冲区 = ctypes.create_unicode_buffer(32768)
        长度 = wintypes.DWORD(len(缓冲区))
        成功 = ctypes.windll.kernel32.QueryFullProcessImageNameW(
            句柄, 0, 缓冲区, ctypes.byref(长度)
        )
        return Path(缓冲区.value).name.lower() if 成功 else ""
    except Exception:
        return ""
    finally:
        ctypes.windll.kernel32.CloseHandle(句柄)


def 找到_workbuddy_window() -> Any:
    """从当前桌面返回最大的可见 WorkBuddy 窗口。"""
    确保自动化依赖()
    try:
        桌面 = Desktop(backend="uia")
        候选 = []
        for 窗口 in 桌面.windows():
            标题 = 控件文字(窗口)
            if "uninstall" in 标题.lower():
                continue
            try:
                进程ID = int(窗口.element_info.process_id)
            except Exception:
                continue
            if 进程可执行文件名(进程ID) != 默认程序路径.name.lower():
                continue
            try:
                if not 窗口.is_visible():
                    continue
                矩形 = 窗口.rectangle()
                面积 = max(0, 矩形.right - 矩形.left) * max(0, 矩形.bottom - 矩形.top)
            except Exception:
                面积 = 0
            候选.append((面积, 窗口))
        if 候选:
            候选.sort(key=lambda 项: 项[0], reverse=True)
            return 候选[0][1]
    except Exception as 异常:
        raise 领取异常(f"扫描 WorkBuddy 窗口失败：{异常}") from 异常
    raise 领取异常("没有找到 WorkBuddy 窗口。请确认程序已安装并允许当前用户使用桌面。")


def 当前_workbuddy_window() -> Any:
    """快速获取窗口；不存在时返回空值。"""
    try:
        return 找到_workbuddy_window()
    except 领取异常:
        return None


def 获取_workbuddy_window(超时: float = 30) -> Any:
    """等待已打开的 WorkBuddy 窗口，并恢复、置前。"""
    窗口 = 等待(lambda: 找到_workbuddy_window(), 超时)
    try:
        窗口.restore()
        窗口.set_focus()
    except Exception as 异常:
        记录(f"窗口已找到，但恢复或置前操作返回提示：{异常}")
    return 窗口


def 启动或获取_workbuddy_window(超时: float = 30) -> 运行上下文:
    """优先复用现有窗口；不存在时只启动固定安装路径。"""
    try:
        return 运行上下文(获取_workbuddy_window(超时=2), False)
    except 领取异常:
        pass

    if not 默认程序路径.exists():
        raise 领取异常(f"未找到 WorkBuddy 程序：{默认程序路径}")

    记录(f"未发现运行中的 WorkBuddy，启动现有程序：{默认程序路径}")
    try:
        subprocess.Popen(
            [str(默认程序路径)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except OSError as 异常:
        raise 领取异常(f"启动 WorkBuddy 失败：{异常}") from 异常
    return 运行上下文(获取_workbuddy_window(超时=超时), True)


def 升级提示文字(窗口: Any) -> list[str]:
    """只报告升级控件，不对其执行任何操作。"""
    结果 = []
    for 控件 in 可见控件(窗口):
        文字 = 控件文字(控件)
        类型 = 控件类型(控件)
        # Electron 的 Document 或 Pane 可能返回整页文本，其中会混入升级活动内容；
        # 只检查短小的实际控件名称，避免把整页文本当成危险按钮。
        if 类型 in {"Document", "Pane", "Window"} or len(文字) > 120:
            continue
        if 文字 and any(关键词 in 文字 for 关键词 in 升级危险文字):
            if 文字 not in 结果:
                结果.append(文字)
    return 结果


def 报告升级提示(窗口: Any) -> None:
    提示 = 升级提示文字(窗口)
    if 提示:
        记录("检测到升级提示，但按安全规则跳过：" + "、".join(提示))


def 找到账户控件(窗口: Any) -> Any:
    """按底部 MenuItem 找账户，不依赖姓名或固定屏幕坐标。"""
    try:
        窗口矩形 = 窗口.rectangle()
        窗口高度 = max(1, 窗口矩形.bottom - 窗口矩形.top)
        底部起点 = 窗口矩形.bottom - max(160, int(窗口高度 * 0.20))
    except Exception:
        底部起点 = -1

    候选 = []
    for 控件 in 可见控件(窗口, control_type="MenuItem"):
        文字 = 控件文字(控件)
        矩形 = 控件矩形(控件)
        if not 文字 or 文字 in 系统菜单文字 or not 矩形:
            continue
        if 矩形.top < 底部起点:
            continue
        if 文字 in {"筛选", "技能"}:
            continue
        候选.append(控件)

    if not 候选:
        return None
    候选.sort(key=lambda 控件: (控件矩形(控件).top, 控件矩形(控件).left), reverse=True)
    return 候选[0]


def 点击账户入口兜底(窗口: Any) -> None:
    """UIA 短暂为空时，只点击窗口相对的左下角账户区域。"""
    try:
        矩形 = 窗口.rectangle()
        宽度 = 矩形.right - 矩形.left
        高度 = 矩形.bottom - 矩形.top
        x = 矩形.left + int(宽度 * 0.08)
        y = 矩形.bottom - int(高度 * 0.04)
    except Exception as 异常:
        raise 领取异常(f"无法计算账户入口兜底位置：{异常}") from 异常
    记录(f"UIA 暂无账户节点，使用窗口相对左下角兜底位置：({x}, {y})")
    try:
        mouse.click(coords=(x, y))
    except Exception as 异常:
        raise 领取异常(f"点击账户入口兜底位置失败：{异常}") from 异常


def 领取按钮类型(文字: str) -> str:
    无空白 = re.sub(r"\s+", "", 文字)
    if any(无空白.startswith(候选) for 候选 in 完成文字):
        return "完成"
    if any(无空白.startswith(候选) for 候选 in 进行中文字):
        return "进行中"
    if any(无空白.startswith(候选) for 候选 in 就绪文字):
        return "就绪"
    return ""


def 找到账户抽屉领取按钮(窗口: Any) -> tuple[Any, str] | tuple[None, str]:
    """优先处理新版每日积分卡，旧版仍只接受账户 Menu 内的领取按钮。"""
    新版按钮, 新版类型 = 找到新版积分卡领取按钮(窗口)
    if 新版按钮 is not None:
        return 新版按钮, 新版类型
    候选 = []
    for 控件 in 可见控件(窗口, control_type="Button"):
        文字 = 控件文字(控件)
        类型 = 领取按钮类型(文字)
        if not 类型 or not 包含祖先菜单(控件):
            continue
        矩形 = 控件矩形(控件)
        try:
            可用 = 控件.is_enabled()
        except Exception:
            可用 = False
        优先级 = {"就绪": 3, "进行中": 2, "完成": 1}[类型]
        候选.append((优先级, -(矩形.top if 矩形 else 0), 可用, 控件, 类型))

    if not 候选:
        return None, ""
    候选.sort(key=lambda 项: (项[0], 项[1], 项[2]), reverse=True)
    _, _, _, 控件, 类型 = 候选[0]
    return 控件, 类型


def 账户抽屉已打开(窗口: Any) -> bool:
    """通过抽屉内领取按钮或设置按钮判断抽屉是否已经打开。"""
    控件, _ = 找到账户抽屉领取按钮(窗口)
    if 控件 is not None:
        return True
    for 控件 in 可见控件(窗口, control_type="Button"):
        if 控件文字(控件) in {"设置", "检查更新", "退出登录"} and 包含祖先菜单(控件):
            return True
    return False


def 打开账户抽屉(窗口: Any) -> Any:
    """打开账户抽屉并等待领取控件出现。"""
    当前窗口 = 获取_workbuddy_window(超时=10)
    报告升级提示(当前窗口)
    if 账户抽屉已打开(当前窗口):
        return 当前窗口

    账户 = 找到账户控件(当前窗口)
    if 账户 is None:
        点击账户入口兜底(当前窗口)
    else:
        记录(f"打开账户抽屉：{控件文字(账户)}")
        try:
            账户.click_input()
        except Exception as 异常:
            raise 领取异常(f"点击账户控件失败：{异常}") from 异常

    def 等待抽屉() -> Any:
        新窗口 = 获取_workbuddy_window(超时=3)
        return 新窗口 if 账户抽屉已打开(新窗口) else None

    return 等待(等待抽屉, 超时=12, 间隔=0.45)


def 读取积分余额(窗口: Any) -> Optional[float]:
    """从账户抽屉的积分余额控件读取数值。"""
    for 控件 in 可见控件(窗口):
        if not 包含祖先菜单(控件):
            continue
        文字 = 控件文字(控件)
        if "积分余额" not in 文字:
            continue
        匹配 = 余额表达式.search(文字)
        if 匹配:
            try:
                return float(匹配.group(1).replace(",", ""))
            except ValueError:
                continue
    return None


def 读取新版积分卡进度(窗口: Any) -> Optional[tuple[int, float]]:
    """读取新版积分卡的已领天数和累计积分，用于确认本次确实增加 100 积分。"""
    if 新版积分卡区域(窗口) is None:
        return None
    try:
        候选文字 = [窗口.window_text()]
    except Exception:
        候选文字 = []
    候选文字.extend(
        控件文字(控件)
        for 控件 in 可见控件(窗口)
        if "本期已领" in 控件文字(控件) and "累计" in 控件文字(控件)
    )
    for 页面文字 in 候选文字:
        匹配 = 积分卡进度表达式.search(页面文字)
        if not 匹配:
            continue
        try:
            return int(匹配.group(1)), float(匹配.group(2).replace(",", ""))
        except ValueError:
            continue
    return None


def 等待积分余额(窗口: Any, 超时: float = 10) -> float:
    """等待账户余额从加载中变成可解析数字。"""
    余额 = 等待(lambda: 读取积分余额(获取_workbuddy_window(超时=3)), 超时, 0.5)
    if 余额 is None:
        raise 领取异常("无法读取账户抽屉中的积分余额。")
    return float(余额)


def 抽屉状态(窗口: Any) -> tuple[Any, str]:
    return 找到账户抽屉领取按钮(窗口)


def 成功文字出现(窗口: Any) -> bool:
    try:
        页面文字 = 窗口.window_text()
    except Exception:
        页面文字 = ""
    return "领取成功" in 页面文字 and ("100" in 页面文字 or "积分" in 页面文字)


def 等待领取完成(余额前: float, 超时: float = 25) -> tuple[Any, float, float]:
    """等待完成按钮、成功提示和余额增加至少 100。"""
    def 检查() -> Any:
        窗口 = 获取_workbuddy_window(超时=3)
        控件, 类型 = 抽屉状态(窗口)
        余额后 = 读取积分余额(窗口)
        if 余额后 is None:
            return None
        增量 = 余额后 - 余额前
        状态完成 = 类型 == "完成"
        提示完成 = 成功文字出现(窗口)
        if 增量 >= 99.99 and (状态完成 or 提示完成):
            return 窗口, 余额后, 增量
        return None

    结果 = 等待(检查, 超时=超时, 间隔=0.6)
    if not 结果:
        raise 领取异常(f"领取后未确认按钮完成且余额增加 100：领取前余额 {余额前}")
    return 结果


def 等待新版积分卡领取完成(
    进度前: tuple[int, float], 超时: float = 25
) -> tuple[Any, Optional[tuple[int, float]], Optional[float]]:
    """确认新版积分卡的数值增长，或确认领取入口已连续消失。"""
    天数前, 累计积分前 = 进度前
    连续缺失次数 = 0

    def 检查() -> Any:
        nonlocal 连续缺失次数
        窗口 = 获取_workbuddy_window(超时=3)
        进度后 = 读取新版积分卡进度(窗口)
        if 进度后 is None:
            按钮, 类型 = 抽屉状态(窗口)
            if 新版积分卡区域(窗口) is None or 按钮 is None or 类型 != "就绪":
                连续缺失次数 += 1
                if 连续缺失次数 >= 3:
                    return 窗口, None, None
            return None
        连续缺失次数 = 0
        天数后, 累计积分后 = 进度后
        增量 = 累计积分后 - 累计积分前
        if 天数后 >= 天数前 + 1 and 增量 >= 99.99:
            return 窗口, 进度后, 增量
        return None

    结果 = 等待(检查, 超时=超时, 间隔=0.6)
    if not 结果:
        raise 领取异常(
            f"新版积分卡未确认数值增加，也未确认领取入口消失："
            f"领取前为第 {天数前} 天、累计 {累计积分前:.2f}"
        )
    return 结果


def 领取每日积分(上下文: 运行上下文) -> dict[str, Any]:
    """领取一次并返回带余额证据的结果。"""
    当前窗口 = 打开账户抽屉(上下文.window)
    报告升级提示(当前窗口)
    按钮, 类型 = 抽屉状态(当前窗口)
    余额当前 = 读取积分余额(当前窗口)
    积分卡进度当前 = 读取新版积分卡进度(当前窗口)

    if 类型 == "完成":
        记录("检测到“今日已领”，本次安全退出，不重复点击。")
        结果 = {
            "status": "今日已领取",
            "message": "界面已明确显示今日已领，未重复点击。",
            "balance_before": 余额当前,
            "balance_after": 余额当前,
            "balance_delta": 0.0,
            "verified_by_balance": False,
        }
        if 积分卡进度当前 is not None:
            天数, 累计积分 = 积分卡进度当前
            结果.update(
                {
                    "card_days_before": 天数,
                    "card_days_after": 天数,
                    "card_points_before": 累计积分,
                    "card_points_after": 累计积分,
                    "verified_by_card": True,
                }
            )
        return 结果

    if 类型 == "进行中":
        记录("检测到领取请求正在处理中，等待余额确认。")
        if 积分卡进度当前 is not None:
            _, 进度后, 增量 = 等待新版积分卡领取完成(积分卡进度当前)
            天数前, 累计积分前 = 积分卡进度当前
            if 进度后 is None:
                return {
                    "status": "成功",
                    "message": "新版每日积分卡已连续消失，停止重试以避免重复领取。",
                    "balance_before": None,
                    "balance_after": None,
                    "balance_delta": None,
                    "verified_by_balance": False,
                    "verified_by_card": False,
                    "verified_by_card_visibility": True,
                    "card_days_before": 天数前,
                    "card_points_before": 累计积分前,
                }
            天数后, 累计积分后 = 进度后
            return {
                "status": "成功",
                "message": "已确认新版积分卡的已领天数和累计积分分别增加。",
                "balance_before": None,
                "balance_after": None,
                "balance_delta": None,
                "verified_by_balance": False,
                "verified_by_card": True,
                "card_days_before": 天数前,
                "card_days_after": 天数后,
                "card_points_before": 累计积分前,
                "card_points_after": 累计积分后,
                "card_points_delta": 增量,
            }
        if 余额当前 is None:
            raise 领取异常("领取请求处理中，但无法读取领取前积分余额。")
        _, 余额后, 增量 = 等待领取完成(余额当前)
        return {
            "status": "成功",
            "message": "接续完成了已在处理中的领取请求。",
            "balance_before": 余额当前,
            "balance_after": 余额后,
            "balance_delta": 增量,
            "verified_by_balance": True,
        }

    if 类型 != "就绪" or 按钮 is None:
        raise 领取异常("未找到可安全点击的每日积分领取按钮。")
    if 积分卡进度当前 is not None:
        天数前, 累计积分前 = 积分卡进度当前
        try:
            if not 按钮.is_enabled():
                raise 领取异常(f"新版积分卡领取按钮当前不可用：{控件文字(按钮)}")
            记录(
                f"点击新版积分卡领取按钮：{控件文字(按钮)}；"
                f"领取前第 {天数前} 天、累计 {累计积分前:.2f} 积分。"
            )
            按钮.click_input()
        except 领取异常:
            raise
        except Exception as 异常:
            raise 领取异常(f"点击新版积分卡领取按钮失败：{异常}") from 异常
        _, 进度后, 增量 = 等待新版积分卡领取完成(积分卡进度当前)
        if 进度后 is None:
            return {
                "status": "成功",
                "message": "新版每日积分卡已连续消失，按领取入口已消耗处理并停止重试。",
                "balance_before": None,
                "balance_after": None,
                "balance_delta": None,
                "verified_by_balance": False,
                "verified_by_card": False,
                "verified_by_card_visibility": True,
                "card_days_before": 天数前,
                "card_points_before": 累计积分前,
            }
        天数后, 累计积分后 = 进度后
        记录(
            f"新版积分卡领取成功：已领天数 {天数前}->{天数后}，"
            f"累计积分 {累计积分前:.2f}->{累计积分后:.2f}。"
        )
        return {
            "status": "成功",
            "message": "已确认新版积分卡已领天数增加且累计积分增加 100。",
            "balance_before": None,
            "balance_after": None,
            "balance_delta": None,
            "verified_by_balance": False,
            "verified_by_card": True,
            "card_days_before": 天数前,
            "card_days_after": 天数后,
            "card_points_before": 累计积分前,
            "card_points_after": 累计积分后,
            "card_points_delta": 增量,
        }
    if 余额当前 is None:
        余额当前 = 等待积分余额(当前窗口)

    try:
        if not 按钮.is_enabled():
            raise 领取异常(f"领取按钮当前不可用：{控件文字(按钮)}")
        记录(f"点击账户抽屉领取按钮：{控件文字(按钮)}；领取前余额：{余额当前:.2f}")
        按钮.click_input()
    except 领取异常:
        raise
    except Exception as 异常:
        raise 领取异常(f"点击领取按钮失败：{异常}") from 异常

    _, 余额后, 增量 = 等待领取完成(余额当前)
    记录(f"领取成功，余额由 {余额当前:.2f} 增加到 {余额后:.2f}，增量 {增量:.2f}。")
    return {
        "status": "成功",
        "message": "已确认今日已领、成功提示或完成状态，并确认余额增加至少 100。",
        "balance_before": 余额当前,
        "balance_after": 余额后,
        "balance_delta": 增量,
        "verified_by_balance": True,
    }


def 关闭账户抽屉() -> bool:
    """用同一个账户入口关闭抽屉；找不到时不触碰其他按钮。"""
    try:
        窗口 = 获取_workbuddy_window(超时=5)
        if 新版积分卡区域(窗口) is not None:
            return True
        if not 账户抽屉已打开(窗口):
            return True
        账户 = 找到账户控件(窗口)
        if 账户 is None:
            return False
        账户.click_input()
        等待(lambda: not 账户抽屉已打开(获取_workbuddy_window(超时=3)), 超时=5, 间隔=0.4)
        记录("账户抽屉已关闭。")
        return True
    except Exception as 异常:
        记录(f"关闭账户抽屉未完成，保留当前界面：{异常}")
        return False


def 关闭_workbuddy(上下文: 运行上下文, 超时: float = 12) -> bool:
    """通过 WorkBuddy 自己的系统菜单正常退出，不强制结束进程。"""
    窗口 = 当前_workbuddy_window()
    if 窗口 is None:
        return True

    def 找到系统菜单入口() -> Any:
        for 控件 in 可见控件(窗口, control_type="MenuItem"):
            文字 = 控件文字(控件)
            if 文字 == "WorkBuddy WorkBuddy":
                return 控件
        return None

    def 找到退出菜单项() -> Any:
        try:
            桌面 = Desktop(backend="uia")
            for 顶层窗口 in 桌面.windows():
                for 控件 in 可见控件(顶层窗口, control_type="MenuItem"):
                    文字 = 控件文字(控件)
                    if 文字.startswith("退出 WorkBuddy"):
                        return 控件
        except Exception:
            return None
        return None

    通过系统菜单 = False
    try:
        菜单入口 = 找到系统菜单入口()
        if 菜单入口 is not None:
            菜单入口.click_input()
        else:
            矩形 = 窗口.rectangle()
            mouse.click(coords=(矩形.left + 40, 矩形.top + 12))

        退出菜单项 = 等待(找到退出菜单项, 超时=3, 间隔=0.15)
        if 退出菜单项 is not None:
            记录("通过 WorkBuddy 系统菜单选择“退出 WorkBuddy”，跳过检查更新和升级入口。")
            退出菜单项.click_input()
            通过系统菜单 = True
        else:
            记录("未找到系统菜单中的退出项，改用窗口正常关闭请求。")
            窗口.close()
    except Exception as 异常:
        记录(f"系统菜单退出未完成，改用窗口正常关闭请求：{异常}")
        try:
            窗口.close()
        except Exception as 关闭异常:
            记录(f"请求关闭 WorkBuddy 失败：{关闭异常}")
            return False

    截止 = time.monotonic() + 超时
    while time.monotonic() < 截止:
        if 当前_workbuddy_window() is None:
            if 通过系统菜单:
                记录("WorkBuddy 已通过系统菜单正常退出，窗口已消失。")
            else:
                记录("WorkBuddy 窗口已正常关闭。")
            return True
        time.sleep(0.5)
    记录("WorkBuddy 退出请求已发送，但窗口仍存在；未强制结束进程。")
    return False


def 读取状态() -> dict[str, Any]:
    """读取新版结果文件，兼容上一版日期状态文件。"""
    for 路径 in (状态文件, 旧状态文件):
        try:
            内容 = json.loads(路径.read_text(encoding="utf-8"))
            if isinstance(内容, dict):
                return 内容
        except (OSError, json.JSONDecodeError):
            continue
    return {}


def 保存结果(结果: dict[str, Any]) -> None:
    """保存最后一次完整结果，便于任务计划和人工检查。"""
    数据 = dict(结果)
    数据["date"] = datetime.now().date().isoformat()
    数据["time"] = datetime.now().isoformat(timespec="seconds")
    try:
        状态文件.write_text(json.dumps(数据, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as 异常:
        记录(f"保存本地结果失败：{异常}")


def 保存截图(前缀: str) -> Optional[Path]:
    """保存本地结果或失败截图；桌面不可捕获时只记录日志。"""
    try:
        from PIL import ImageGrab

        日志目录.mkdir(parents=True, exist_ok=True)
        路径 = 日志目录 / f"{前缀}_{datetime.now():%Y%m%d_%H%M%S}.png"
        ImageGrab.grab().save(路径)
        return 路径
    except Exception as 异常:
        记录(f"{前缀}截图未保存：{异常}")
        return None


def 本地通知(标题: str, 内容: str, 启用: bool = True) -> None:
    """用 Windows 自带 msg.exe 尝试发送本地通知，不访问网络。"""
    if not 启用:
        return
    try:
        subprocess.run(
            ["msg", "*", "/TIME:30", f"{标题}\n{内容}"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as 异常:
        记录(f"Windows 本地通知未发送，不影响结果文件：{异常}")


def 检查模式() -> int:
    """只读取界面，不点击账户、领取或升级控件。"""
    try:
        窗口 = 获取_workbuddy_window(超时=5)
    except 领取异常 as 异常:
        记录(f"检查失败：{异常}")
        return 1
    报告升级提示(窗口)
    账户 = 找到账户控件(窗口)
    按钮, 类型 = 抽屉状态(窗口)
    余额 = 读取积分余额(窗口)
    记录(
        f"检查结果：账户控件={'已找到' if 账户 else '未找到'}，"
        f"账户抽屉领取状态={类型 or '未打开'}，积分余额={余额 if 余额 is not None else '未读取'}"
    )
    if 按钮 is not None:
        记录(f"检查到领取控件：{控件文字(按钮)}")
    return 0


def 应跳过当天(强制: bool) -> bool:
    if 强制:
        return False
    状态 = 读取状态()
    今天 = datetime.now().date().isoformat()
    return 状态.get("date", 状态.get("日期")) == 今天 and 状态.get("status", 状态.get("结果")) in {
        "成功",
        "今日已领取",
        "已领取",
    }


def 主程序() -> int:
    解析器 = argparse.ArgumentParser(description="WorkBuddy 每日领取 100 积分最终闭环脚本")
    解析器.add_argument("--force", action="store_true", help="忽略当天状态，但仍不点击已经领取的按钮")
    解析器.add_argument("--inspect", action="store_true", help="只扫描界面，不执行点击")
    解析器.add_argument("--keep-app-open", action="store_true", help="成功后保持 WorkBuddy 主程序打开")
    解析器.add_argument("--no-notify", action="store_true", help="不发送 Windows 本地通知")
    解析器.add_argument("--no-screenshot", action="store_true", help="不保存结果或失败截图")
    解析器.add_argument("--max-attempts", type=int, default=3, help="失败后的最大尝试次数")
    解析器.add_argument("--retry-delay", type=float, default=30, help="重试之间等待秒数")
    参数 = 解析器.parse_args()

    if 参数.inspect:
        return 检查模式()
    if 参数.max_attempts < 1:
        记录("[失败] --max-attempts 必须大于等于 1。")
        return 1

    if 应跳过当天(参数.force):
        记录("本地结果显示今天已经完成，跳过重复领取。")
        return 0

    最后错误 = ""
    for 尝试次数 in range(1, 参数.max_attempts + 1):
        上下文: Optional[运行上下文] = None
        try:
            记录(f"=== WorkBuddy 每日闭环开始：第 {尝试次数}/{参数.max_attempts} 次 ===")
            上下文 = 启动或获取_workbuddy_window()
            报告升级提示(上下文.window)
            结果 = 领取每日积分(上下文)
            结果["attempt"] = 尝试次数
            结果["started_by_script"] = 上下文.started_by_script
            结果["app_closed"] = False

            if not 参数.no_screenshot:
                截图 = 保存截图("success")
                结果["screenshot"] = str(截图) if 截图 else None

            抽屉已关 = 关闭账户抽屉()
            结果["drawer_closed"] = 抽屉已关
            if 参数.keep_app_open:
                结果["app_closed"] = False
                结果["message"] += " 已按参数保持 WorkBuddy 打开。"
            else:
                结果["app_closed"] = 关闭_workbuddy(上下文)
                if not 结果["app_closed"]:
                    结果["status"] = "成功但关闭失败"
                    结果["error"] = "领取已确认，但 WorkBuddy 窗口未能在超时内关闭。"

            保存结果(结果)
            if 结果["status"] in {"成功", "今日已领取"}:
                本地通知("WorkBuddy 每日积分", 结果["message"], not 参数.no_notify)
                记录("=== WorkBuddy 每日闭环成功结束 ===")
                return 0
            最后错误 = 结果.get("error", "领取成功但关闭失败")
            记录(f"[失败] {最后错误}")
            return 1
        except 领取异常 as 异常:
            最后错误 = str(异常)
            记录(f"[失败] 第 {尝试次数} 次：{最后错误}")
            失败结果: dict[str, Any] = {
                "status": "失败",
                "message": "本次没有确认领取成功。",
                "attempt": 尝试次数,
                "error": 最后错误,
                "started_by_script": 上下文.started_by_script if 上下文 else False,
                "app_closed": False,
            }
            if not 参数.no_screenshot:
                截图 = 保存截图("failure")
                失败结果["screenshot"] = str(截图) if 截图 else None
            保存结果(失败结果)
            if 上下文 and 上下文.started_by_script:
                失败结果["app_closed"] = 关闭_workbuddy(上下文)
                保存结果(失败结果)
            if 尝试次数 >= 参数.max_attempts:
                本地通知("WorkBuddy 每日积分失败", 最后错误, not 参数.no_notify)
                return 1
            记录(f"将在 {参数.retry_delay:.0f} 秒后重试。")
            time.sleep(max(0, 参数.retry_delay))
        except Exception as 异常:
            最后错误 = f"{type(异常).__name__}: {异常}"
            记录(f"[未预期错误] 第 {尝试次数} 次：{最后错误}")
            失败结果 = {
                "status": "失败",
                "message": "脚本出现未预期错误。",
                "attempt": 尝试次数,
                "error": 最后错误,
                "started_by_script": 上下文.started_by_script if 上下文 else False,
                "app_closed": False,
            }
            保存结果(失败结果)
            if 尝试次数 >= 参数.max_attempts:
                本地通知("WorkBuddy 每日积分失败", 最后错误, not 参数.no_notify)
                return 1
            time.sleep(max(0, 参数.retry_delay))

    记录(f"[失败] {最后错误 or '未确认结果'}")
    return 1


if __name__ == "__main__":
    raise SystemExit(主程序())
