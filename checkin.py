#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy 每日领取积分自动化脚本。

本脚本基于原项目 WorkBuddy-Checkin 的流程重新实现：
1. 找到并置前 WorkBuddy 窗口；
2. 通过 Windows UI Automation 定位左下角账户菜单；
3. 打开账户抽屉后，只点击抽屉内的“立即领取”/“领取礼物”/“领取积分”；
4. 识别“今日已领”或领取成功状态后退出。

脚本不会点击“升级”“检查更新”“重启升级”等控件，也不会自动登录。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Optional


try:
    from pywinauto import Desktop, mouse
except ImportError as exc:
    print(
        "缺少 pywinauto。请使用 WorkBuddy 自带 Python 运行本脚本，或先安装 pywinauto。",
        file=sys.stderr,
    )
    raise SystemExit(2) from exc


脚本目录 = Path(__file__).resolve().parent
日志目录 = 脚本目录 / "logs"
状态文件 = 脚本目录 / "workbuddy_checkin_state.json"
默认程序路径 = Path(
    os.environ.get(
        "WORKBUDDY_EXE",
        Path.home() / "AppData" / "Local" / "Programs" / "WorkBuddy" / "WorkBuddy.exe",
    )
)

就绪文字 = ("立即领取", "领取礼物", "领取积分")
完成文字 = ("今日已领", "已领取", "今日已领取")
进行中文字 = ("领取中", "领取中...")
升级危险文字 = ("重启升级", "立即升级", "下载更新", "安装更新")
系统菜单文字 = {"WorkBuddy WorkBuddy", "编辑(E)", "窗口(W)", "帮助(H)"}


class 领取异常(RuntimeError):
    """领取流程无法安全完成。"""


def 记录(消息: str) -> None:
    """同时输出并保存中文日志。"""
    日志目录.mkdir(parents=True, exist_ok=True)
    行 = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {消息}"
    print(行, flush=True)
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
            # Electron 页面偶尔会在刷新时产生短暂失效节点，跳过即可。
            continue
    return 结果


def 控件类型(控件: Any) -> str:
    try:
        return str(控件.element_info.control_type or "")
    except Exception:
        return ""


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


def 找到_workbuddy_window() -> Any:
    """从当前桌面返回最大的可见 WorkBuddy 窗口。"""
    try:
        桌面 = Desktop(backend="uia")
        候选 = []
        for 窗口 in 桌面.windows():
            标题 = 控件文字(窗口)
            if "workbuddy" not in 标题.lower() or "uninstall" in 标题.lower():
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


def 获取_workbuddy_window(超时: float = 30) -> Any:
    """等待已打开的 WorkBuddy 窗口。"""
    窗口 = 等待(lambda: 找到_workbuddy_window(), 超时)
    try:
        窗口.restore()
        窗口.set_focus()
    except Exception as 异常:
        记录(f"窗口已找到，但置前操作返回提示：{异常}")
    return 窗口


def 启动或获取_workbuddy_window(超时: float = 30) -> Any:
    """优先复用现有窗口；不存在时只启动固定安装路径。"""
    try:
        return 获取_workbuddy_window(超时=2)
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
    return 获取_workbuddy_window(超时=超时)


def 升级提示文字(窗口: Any) -> list[str]:
    """只报告升级控件，不对其执行任何操作。"""
    结果 = []
    for 控件 in 可见控件(窗口):
        文字 = 控件文字(控件)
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
    """只接受账户 Menu 内的领取按钮，避免误点页面底部同名卡片。"""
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


def 抽屉状态(窗口: Any) -> tuple[Any, str]:
    return 找到账户抽屉领取按钮(窗口)


def 等待领取完成(超时: float = 15) -> tuple[Any, str]:
    """等待按钮从领取中变成今日已领，并兼容成功提示先出现的情况。"""
    def 检查() -> Any:
        窗口 = 获取_workbuddy_window(超时=3)
        控件, 类型 = 抽屉状态(窗口)
        if 类型 == "完成":
            return 窗口, 类型
        try:
            页面文字 = 窗口.window_text()
        except Exception:
            页面文字 = ""
        if "领取成功" in 页面文字 and ("100" in 页面文字 or "积分" in 页面文字):
            return 窗口, "成功提示"
        return None

    结果 = 等待(检查, 超时=超时, 间隔=0.5)
    return 结果


def 领取每日积分(窗口: Any, 强制: bool = False) -> str:
    """执行一次领取；默认不会重复点击已领取按钮。"""
    当前窗口 = 打开账户抽屉(窗口)
    报告升级提示(当前窗口)
    按钮, 类型 = 抽屉状态(当前窗口)

    if 类型 == "完成":
        记录("检测到“今日已领”，本次安全退出，不重复点击。")
        return "已领取"
    if 类型 == "进行中":
        记录("检测到领取请求正在处理中，等待最终状态。")
        _, 最终类型 = 等待领取完成()
        return "已领取" if 最终类型 in {"完成", "成功提示"} else 最终类型
    if 类型 != "就绪" or 按钮 is None:
        raise 领取异常("账户抽屉内没有可安全点击的领取按钮。")

    try:
        if not 按钮.is_enabled():
            raise 领取异常(f"领取按钮当前不可用：{控件文字(按钮)}")
        记录(f"点击账户抽屉领取按钮：{控件文字(按钮)}")
        按钮.click_input()
    except 领取异常:
        raise
    except Exception as 异常:
        raise 领取异常(f"点击领取按钮失败：{异常}") from 异常

    _, 最终类型 = 等待领取完成()
    if 最终类型 not in {"完成", "成功提示"}:
        raise 领取异常(f"领取后未出现完成状态：{最终类型}")
    记录("领取流程完成，已确认按钮为“今日已领”或出现成功提示。")
    return "已领取"


def 关闭账户抽屉() -> None:
    """用同一个账户入口关闭抽屉；找不到时保持现状，不触碰其他按钮。"""
    try:
        窗口 = 获取_workbuddy_window(超时=5)
        if not 账户抽屉已打开(窗口):
            return
        账户 = 找到账户控件(窗口)
        if 账户 is None:
            return
        账户.click_input()
        等待(lambda: not 账户抽屉已打开(获取_workbuddy_window(超时=3)), 超时=5, 间隔=0.4)
        记录("账户抽屉已关闭。")
    except Exception as 异常:
        记录(f"关闭账户抽屉未完成，保留当前界面：{异常}")


def 读取状态() -> dict[str, Any]:
    try:
        return json.loads(状态文件.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def 保存成功状态(结果: str) -> None:
    try:
        状态文件.write_text(
            json.dumps(
                {
                    "日期": datetime.now().date().isoformat(),
                    "结果": 结果,
                    "时间": datetime.now().isoformat(timespec="seconds"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError as 异常:
        记录(f"保存本地状态失败，不影响本次领取：{异常}")


def 保存截图() -> Optional[Path]:
    """保存本地结果截图；桌面不可捕获时只记录日志。"""
    try:
        from PIL import ImageGrab

        日志目录.mkdir(parents=True, exist_ok=True)
        路径 = 日志目录 / f"result_{datetime.now():%Y%m%d_%H%M%S}.png"
        ImageGrab.grab().save(路径)
        return 路径
    except Exception as 异常:
        记录(f"结果截图未保存：{异常}")
        return None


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
    记录(f"检查结果：账户控件={'已找到' if 账户 else '未找到'}，账户抽屉领取状态={类型 or '未打开'}")
    if 按钮 is not None:
        记录(f"检查到领取控件：{控件文字(按钮)}")
    return 0


def 主程序() -> int:
    解析器 = argparse.ArgumentParser(description="WorkBuddy 每日领取 100 积分")
    解析器.add_argument("--force", action="store_true", help="忽略本地日期状态，但仍不点击已领取按钮")
    解析器.add_argument("--inspect", action="store_true", help="只扫描界面，不执行点击")
    解析器.add_argument("--keep-open", action="store_true", help="完成后保持账户抽屉打开")
    解析器.add_argument("--no-screenshot", action="store_true", help="不保存结果截图")
    参数 = 解析器.parse_args()

    if 参数.inspect:
        return 检查模式()

    今天 = datetime.now().date().isoformat()
    if not 参数.force and 读取状态().get("日期") == 今天:
        记录("本地状态显示今天已经执行过，跳过重复运行。")
        return 0

    try:
        窗口 = 启动或获取_workbuddy_window()
        报告升级提示(窗口)
        结果 = 领取每日积分(窗口, 强制=参数.force)
        保存成功状态(结果)
        if not 参数.no_screenshot:
            截图 = 保存截图()
            if 截图:
                记录(f"结果截图：{截图}")
        if not 参数.keep_open:
            关闭账户抽屉()
        记录("=== WorkBuddy 每日领取流程结束 ===")
        return 0
    except 领取异常 as 异常:
        记录(f"[失败] {异常}")
        return 1
    except Exception as 异常:
        记录(f"[未预期错误] {type(异常).__name__}: {异常}")
        return 1


if __name__ == "__main__":
    raise SystemExit(主程序())

