# WorkBuddy 每日自动签到

> WorkBuddy "Buddy 加油站" 每日自动领取 150 积分。图像识别 + OpenCV 自动化，零配置。

[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows-0078D4)]()

## 功能

- ✅ **每日自动签到** — 自动领取 Buddy 加油站 150 积分
- ✅ **零配置** — 第一次使用只需把鼠标移到头像上按回车
- ✅ **窗口自适应** — WorkBuddy 窗口在任何位置/大小都能工作
- ✅ **无需校准** — 不依赖固定坐标，OpenCV 自动检测签到按钮
- ✅ **安全** — 只在本地操作，不联网不上传任何数据

## 工作原理

```
┌─────────────┐    ┌────────────────┐    ┌──────────────────┐
│ pyautogui   │    │ win32gui 找到  │    │ OpenCV 检测      │
│ 识别头像    │ →  │ 窗口并置前    │ →  │ 侧边栏深色按钮  │ → 点击签到
└─────────────┘    └────────────────┘    └──────────────────┘
```

1. **定位窗口** — `win32gui` 找到 WorkBuddy 窗口并激活
2. **点击头像** — `pyautogui` 图像识别左下角头像，打开侧边栏
3. **检测按钮** — 截屏后用 OpenCV 在左侧检测深色矩形按钮（"立即领取"）
4. **点击签到** — 自动点击并保存结果截图

## 安装

### 前置要求

- Windows 10+
- Python 3.8+
- WorkBuddy 已安装并登录

### 下载

```bash
git clone https://github.com/shinesu/WorkBuddy-Checkin.git
cd WorkBuddy-Checkin
```

或者直接下载 [checkin.py](checkin.py) 单个文件。

### 依赖

运行脚本时会**自动安装**依赖，无需手动操作：

- `pyautogui` — 屏幕截图与鼠标控制
- `pywin32` — Windows 窗口管理
- `opencv-python-headless` — 按钮检测
- `pillow` — 图像处理
- `numpy` — 数值计算

## 使用

### 首次使用 — 配置头像

```bash
python checkin.py --setup
```

按提示操作：

1. 将鼠标移到 WorkBuddy 左下角**头像**上 → 按 Enter
2. 脚本自动点击头像展开侧边栏
3. 将鼠标移到**签到按钮**（"立即领取"或"今日已领"）中央 → 按 Enter
4. 配置完成！

### 每日签到

```bash
python checkin.py
```

脚本会自动：
- ✅ 找到 WorkBuddy 窗口
- ✅ 点击头像打开侧边栏
- ✅ 检测并点击签到按钮
- ✅ 保存结果截图

### 配置参数

<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
配置文件 `config.json` 可手动调整：
```json
{
  "confidence": 0.75,        // 头像识别置信度 (0-1)
  "dark_threshold": 60,      // 按钮深色阈值 (0-255)
  "btn_min_area": 800,       // 按钮最小面积
  "btn_max_area": 30000,     // 按钮最大面积
  "btn_min_ratio": 1.5,      // 按钮最小宽高比
  "btn_max_ratio": 5.0,      // 按钮最大宽高比
  "sidebar_ratio": 0.5,      // 侧边栏占屏幕宽度比例
  "btn_y_max_ratio": 0.6     // 按钮最大 Y 位置比例
}
```
<!-- markdownlint-enable -->
<!-- prettier-ignore-end -->

## 常见问题

### Q: 脚本找不到头像？
运行 `python checkin.py --setup` 重新截取头像。确保 WorkBuddy 窗口可见，头像在屏幕上。

### Q: 找不到签到按钮？
- 确保侧边栏已展开（头像已点击）
- 尝试降低 `config.json` 中的 `dark_threshold`（如改为 50）
- 或降低 `btn_min_area`（如改为 500）

### Q: 窗口在右侧屏幕？
修改 `config.json` 中 `sidebar_ratio` 为适合右侧的值。

## 文件结构

```
WorkBuddy-Checkin/
├── checkin.py        # 签到脚本
├── config.json       # 用户配置（首次运行 --setup 自动生成）
├── images/           # 参考图片（自动生成）
│   ├── avatar.png    # 头像截图
│   └── button_ref.png # 按钮参考图
├── README.md
└── LICENSE
```

## 免责声明

本脚本仅供学习交流使用。使用自动化工具可能违反 WorkBuddy 服务条款，请自行承担风险。

## License

[MIT](LICENSE)
