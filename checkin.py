#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy "Buddy 加油站" 自动签到脚本
https://github.com/shinesu/WorkBuddy-Checkin

原理：
  1. 图像识别定位头像并点击（打开侧边栏）
  2. 截屏后用 OpenCV 在侧边栏区域检测深色按钮（"立即领取"/"今日已领"）
  3. 点击按钮完成签到

首次使用：python checkin.py --setup
日常签到：python checkin.py
"""

import sys
import time
import os
import json

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_DIR = os.path.join(SCRIPT_DIR, "images")
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
os.makedirs(IMAGES_DIR, exist_ok=True)

AVATAR_PATH = os.path.join(IMAGES_DIR, "avatar.png")

# ---------- 依赖安装 ----------
REQUIRED_PKGS = ["pyautogui", "pywin32", "opencv-python-headless", "pillow", "numpy"]

for pkg in REQUIRED_PKGS:
    try:
        name = pkg.replace("-", "_").replace("headless", "")
        if name == "pywin32":
            __import__("win32gui")
        elif name == "pillow":
            __import__("PIL")
        else:
            __import__(name)
    except ImportError:
        import subprocess
        print(f"[SETUP] 安装 {pkg}...")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", pkg, "-q"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

import pyautogui as pg
import win32gui
import cv2
import numpy as np
from PIL import ImageGrab, Image

pg.FAILSAFE = True


# ========== 工具函数 ==========

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_config():
    """加载用户配置，无文件则返回默认值"""
    defaults = {
        "confidence": 0.75,          # 头像识别置信度
        "dark_threshold": 60,        # 按钮深色阈值 (0-255)
        "btn_min_area": 800,         # 按钮最小面积
        "btn_max_area": 30000,       # 按钮最大面积
        "btn_min_ratio": 1.5,        # 按钮最小宽高比 (宽/高)
        "btn_max_ratio": 5.0,        # 按钮最大宽高比
        "sidebar_ratio": 0.5,        # 侧边栏占屏幕宽度比例（从左开始）
        "btn_y_max_ratio": 0.6,      # 按钮最大 Y 占屏幕比例
    }
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            saved = json.load(f)
            defaults.update(saved)
    return defaults


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    print(f"[SETUP] 配置已保存: {CONFIG_FILE}")


# ========== 核心功能 ==========

def focus_workbuddy():
    """找到 WorkBuddy 窗口并置前"""
    results = []
    def enum(h, _):
        try:
            if "WorkBuddy" in win32gui.GetWindowText(h) and win32gui.IsWindowVisible(h):
                results.append(h)
        except: pass
    win32gui.EnumWindows(enum, 0)
    if not results:
        return None
    hwnd = results[0]
    win32gui.ShowWindow(hwnd, 9)
    time.sleep(0.3)
    try: win32gui.SetForegroundWindow(hwnd)
    except: pass
    time.sleep(1)
    return True


def click_avatar(cfg):
    """图像识别点击头像"""
    if not os.path.exists(AVATAR_PATH):
        log("[ERROR] 缺少头像图片，请先运行: python checkin.py --setup")
        return None
    c = cfg["confidence"]
    log(f"查找头像 (confidence={c})...")
    for _ in range(10):
        try:
            pos = pg.locateCenterOnScreen(AVATAR_PATH, confidence=c)
        except Exception:
            try:
                pos = pg.locateCenterOnScreen(AVATAR_PATH)
            except Exception:
                pos = None
        if pos:
            log(f"点击头像 ({pos[0]}, {pos[1]})")
            pg.click(pos)
            time.sleep(2)
            return pos
        time.sleep(0.4)
    log("[ERROR] 找不到头像")
    return None


def find_dark_button(cfg):
    """
    侧边栏展开后，在屏幕左侧检测深色按钮。
    用 OpenCV 找深色矩形区域，按面积降序筛选。
    """
    img = np.array(ImageGrab.grab())
    h, w = img.shape[:2]

    # 搜索范围：屏幕左侧（侧边栏区域）
    side_w = int(w * cfg["sidebar_ratio"])
    left_half = img[:, :side_w, :]

    gray = cv2.cvtColor(left_half, cv2.COLOR_RGB2GRAY)
    dark_mask = (gray < cfg["dark_threshold"]).astype(np.uint8) * 255

    # 闭运算合并相邻暗区
    kernel = np.ones((5, 5), np.uint8)
    dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(dark_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidates = []
    max_y = h * cfg["btn_y_max_ratio"]
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        area = bw * bh
        ratio = bw / bh if bh > 0 else 0
        if (cfg["btn_min_area"] < area < cfg["btn_max_area"]
                and cfg["btn_min_ratio"] < ratio < cfg["btn_max_ratio"]
                and y < max_y):
            candidates.append((area, x, y, bw, bh))

    if not candidates:
        log("[WARN] 未检测到签到按钮")
        return None

    candidates.sort(key=lambda t: t[0], reverse=True)
    area, x, y, bw, bh = candidates[0]
    cx, cy = x + bw // 2, y + bh // 2
    log(f"找到按钮: ({cx}, {cy}) {bw}x{bh} area={area}")
    pg.click(cx, cy)
    return (cx, cy)


# ========== 设置模式 ==========

def setup_mode():
    """引导用户完成首次配置"""
    print("\n" + "=" * 50)
    print("  WorkBuddy 签到脚本 - 首次设置")
    print("=" * 50)
    print()
    print("步骤 1: 截取头像")
    print("  请将鼠标移到 WorkBuddy 左下角【头像】上")
    print("  然后按 Enter 键，脚本会自动截取头像区域")
    input("按 Enter 继续...")
    time.sleep(1)

    x, y = pg.position()
    # 截取以鼠标为中心的 60x60 区域
    bbox = (x - 32, y - 32, x + 32, y + 32)
    img = ImageGrab.grab(bbox=bbox)
    img.save(AVATAR_PATH)
    print(f"  ✓ 头像已保存: {AVATAR_PATH} ({img.size[0]}x{img.size[1]})")

    print("\n步骤 2: 点击头像展开侧边栏")
    pg.click(x, y)
    time.sleep(2)

    print("\n步骤 3: 截取签到按钮")
    print("  将鼠标移到【立即领取】或【今日已领】按钮中央")
    input("  然后按 Enter...")
    time.sleep(1)

    bx, by = pg.position()
    bbox = (bx - 56, by - 28, bx + 56, by + 28)
    btn_img = ImageGrab.grab(bbox=bbox)
    btn_path = os.path.join(IMAGES_DIR, "button_ref.png")
    btn_img.save(btn_path)
    print(f"  ✓ 按钮参考图已保存: {btn_path}")

    # 关闭侧边栏
    pg.click(x, y)
    time.sleep(0.5)

    print("\n步骤 4: 验证")
    print("  现在可以运行: python checkin.py")
    print("  脚本会自动完成每日签到。")

    # 建议生成的配置
    cfg = load_config()
    cfg["confidence"] = 0.75
    save_config(cfg)
    print("\n  首次设置完成！")


# ========== 主流程 ==========

def main():
    if "--setup" in sys.argv or "-s" in sys.argv:
        setup_mode()
        return

    cfg = load_config()

    if not os.path.exists(AVATAR_PATH):
        print("[ERROR] 请先运行: python checkin.py --setup")
        sys.exit(1)

    log("=== WorkBuddy 自动签到 ===")

    if not focus_workbuddy():
        log("[ERROR] 未找到 WorkBuddy 窗口，请先启动")
        sys.exit(1)

    if not click_avatar(cfg):
        log("[ERROR] 无法点击头像，请重新运行 --setup 截取头像")
        sys.exit(1)

    if not find_dark_button(cfg):
        log("[ERROR] 未检测到签到按钮")
        sys.exit(1)

    time.sleep(2)
    result_path = os.path.join(SCRIPT_DIR, f"result_{int(time.time())}.png")
    pg.screenshot(result_path)
    log(f"结果截图: {result_path}")

    click_avatar(cfg)   # 关闭侧边栏
    log("=== 签到完成 ===")


if __name__ == "__main__":
    main()
