#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy "Buddy 加油站" 自动签到脚本
https://github.com/xu17100100-sudo/WorkBuddy-Checkin
"""

import sys, time, os, json
import pyautogui as pg
import win32gui
import cv2
import numpy as np
from PIL import ImageGrab

pg.FAILSAFE = True

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_DIR = os.path.join(SCRIPT_DIR, "images")
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
AVATAR_PATH = os.path.join(IMAGES_DIR, "avatar.png")
os.makedirs(IMAGES_DIR, exist_ok=True)

for pkg in ["pyautogui", "pywin32", "opencv-python-headless", "pillow", "numpy"]:
    try:
        name = pkg.replace("-", "_").replace("headless", "")
        if name == "pywin32": __import__("win32gui")
        elif name == "pillow": __import__("PIL")
        else: __import__(name)
    except ImportError:
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg, "-q"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def log(msg): print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def load_config():
    d = {"confidence": 0.75, "dark_threshold": 60, "btn_min_area": 800, "btn_max_area": 30000, "btn_min_ratio": 1.5, "btn_max_ratio": 5.0, "sidebar_ratio": 0.5, "btn_y_max_ratio": 0.6}
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f: d.update(json.load(f))
    return d

def focus_workbuddy():
    r = []
    def e(h, _):
        try:
            if "WorkBuddy" in win32gui.GetWindowText(h) and win32gui.IsWindowVisible(h): r.append(h)
        except: pass
    win32gui.EnumWindows(e, 0)
    if not r: return None
    h = r[0]
    win32gui.ShowWindow(h, 9)
    time.sleep(0.3)
    try: win32gui.SetForegroundWindow(h)
    except: pass
    time.sleep(1)
    return True

def click_avatar(cfg):
    if not os.path.exists(AVATAR_PATH): return None
    c = cfg.get("confidence")
    for _ in range(10):
        pos = None
        try: pos = pg.locateCenterOnScreen(AVATAR_PATH)
        except: pass
        if pos is None and c is not None:
            try: pos = pg.locateCenterOnScreen(AVATAR_PATH, confidence=c)
            except: pass
        if pos:
            pg.click(pos)
            time.sleep(2)
            return pos
        time.sleep(0.4)
    return None

def find_dark_button(cfg):
    img = np.array(ImageGrab.grab())
    h, w = img.shape[:2]
    left = img[:, :int(w * cfg["sidebar_ratio"]), :]
    gray = cv2.cvtColor(left, cv2.COLOR_RGB2GRAY)
    dark = (gray < cfg["dark_threshold"]).astype(np.uint8) * 255
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    cnts, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cand = []
    for c in cnts:
        x, y, bw, bh = cv2.boundingRect(c)
        a, ra = bw * bh, bw / bh if bh > 0 else 0
        if cfg["btn_min_area"] < a < cfg["btn_max_area"] and cfg["btn_min_ratio"] < ra < cfg["btn_max_ratio"] and y < h * cfg["btn_y_max_ratio"]:
            cand.append((a, x + bw // 2, y + bh // 2))
    if not cand: return None
    cand.sort(reverse=True)
    log(f"按钮 ({cand[0][1]}, {cand[0][2]})")
    pg.click(cand[0][1], cand[0][2])
    return (cand[0][1], cand[0][2])

def setup_mode():
    print("\n首次设置:\n")
    input("1. 鼠标移到头像上，按 Enter...")
    x, y = pg.position()
    ImageGrab.grab(bbox=(x-32, y-32, x+32, y+32)).save(AVATAR_PATH)
    pg.click(x, y)
    time.sleep(2)
    input("2. 鼠标移到签到按钮上，按 Enter...")
    bx, by = pg.position()
    ImageGrab.grab(bbox=(bx-56, by-28, bx+56, by+28)).save(os.path.join(IMAGES_DIR, "button_ref.png"))
    pg.click(x, y)
    cfg = load_config()
    cfg["confidence"] = 0.75
    with open(CONFIG_FILE, "w") as f: json.dump(cfg, f, indent=2, ensure_ascii=False)

def main():
    if "--setup" in sys.argv or "-s" in sys.argv:
        setup_mode()
        return
    cfg = load_config()
    if not os.path.exists(AVATAR_PATH):
        print("请运行 --setup")
        return
    log("签到开始")
    if not focus_workbuddy() or not click_avatar(cfg) or not find_dark_button(cfg):
        log("失败")
        return
    time.sleep(2)
    pg.screenshot(os.path.join(SCRIPT_DIR, f"r_{int(time.time())}.png"))
    click_avatar(cfg)
    log("完成")

if __name__ == "__main__":
    main()
