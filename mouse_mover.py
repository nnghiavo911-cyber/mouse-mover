#!/usr/bin/env python3
"""
mouse_mover.py - Tự động di chuyển chuột, chuyển ứng dụng/cửa sổ/tab trên macOS.

Cài đặt:
    pip3 install pyautogui

Cấp quyền (bắt buộc trên macOS):
    System Settings > Privacy & Security > Accessibility
    -> bật cho Terminal (hoặc iTerm / VS Code, tuỳ app bạn dùng để chạy script)

Ví dụ chạy:
    python3 mouse_mover.py                         # mặc định: 60s di chuyển chuột 1 lần
    python3 mouse_mover.py -i 30                   # 30 giây / lần
    python3 mouse_mover.py -i 45 -j 15             # 45s ± 15s ngẫu nhiên
    python3 mouse_mover.py -i 60 --app 3 --tab 2   # cứ 3 lần thì Cmd+Tab, 2 lần thì Ctrl+Tab
    python3 mouse_mover.py -i 60 --window 4        # cứ 4 lần thì Cmd+` (đổi cửa sổ cùng app)
    python3 mouse_mover.py -d 120                  # tự dừng sau 120 phút

Dừng: nhấn Ctrl+C trong Terminal.
"""

import argparse
import random
import sys
import time
from datetime import datetime, timedelta

try:
    import pyautogui
except ImportError:
    sys.exit("Thiếu thư viện. Chạy: pip3 install pyautogui")

pyautogui.FAILSAFE = False   # không dừng khi chuột ở góc màn hình
pyautogui.PAUSE = 0.05


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def move_mouse(max_offset):
    """Di chuyển chuột mượt tới một điểm gần vị trí hiện tại, như tay người."""
    w, h = pyautogui.size()
    x, y = pyautogui.position()
    nx = min(max(x + random.randint(-max_offset, max_offset), 20), w - 20)
    ny = min(max(y + random.randint(-max_offset, max_offset), 20), h - 20)
    pyautogui.moveTo(nx, ny, duration=random.uniform(0.3, 1.2),
                     tween=pyautogui.easeInOutQuad)
    log(f"Di chuyển chuột ({x},{y}) -> ({nx},{ny})")


def switch_app():
    """Cmd+Tab: chuyển sang ứng dụng khác (có thể Tab nhiều lần)."""
    steps = random.randint(1, 2)
    pyautogui.keyDown("command")
    for _ in range(steps):
        pyautogui.press("tab")
        time.sleep(0.15)
    pyautogui.keyUp("command")
    log(f"Chuyển ứng dụng (Cmd+Tab x{steps})")


def switch_window():
    """Cmd+`: chuyển giữa các cửa sổ của cùng một ứng dụng."""
    pyautogui.hotkey("command", "`")
    log("Chuyển cửa sổ (Cmd+`)")


def switch_tab():
    """Ctrl+Tab: chuyển tab (Chrome, Safari, VS Code, Finder...)."""
    pyautogui.hotkey("ctrl", "tab")
    log("Chuyển tab (Ctrl+Tab)")


def main():
    p = argparse.ArgumentParser(description="Tự động di chuyển chuột / chuyển app, cửa sổ, tab (macOS)")
    p.add_argument("-i", "--interval", type=float, default=60,
                   help="Số giây giữa mỗi lần hoạt động (mặc định 60)")
    p.add_argument("-j", "--jitter", type=float, default=0,
                   help="Độ lệch ngẫu nhiên ± giây cho interval (mặc định 0)")
    p.add_argument("-o", "--offset", type=int, default=150,
                   help="Khoảng cách chuột di chuyển tối đa, pixel (mặc định 150)")
    p.add_argument("--app", type=int, default=0,
                   help="Cứ N lần thì chuyển ứng dụng Cmd+Tab (0 = tắt)")
    p.add_argument("--window", type=int, default=0,
                   help="Cứ N lần thì chuyển cửa sổ Cmd+` (0 = tắt)")
    p.add_argument("--tab", type=int, default=0,
                   help="Cứ N lần thì chuyển tab Ctrl+Tab (0 = tắt)")
    p.add_argument("-d", "--duration", type=float, default=0,
                   help="Tự dừng sau N phút (0 = chạy mãi)")
    p.add_argument("--delay", type=float, default=5,
                   help="Chờ N giây trước khi bắt đầu (mặc định 5)")
    a = p.parse_args()

    if a.interval <= 0:
        sys.exit("interval phải > 0")

    end_at = datetime.now() + timedelta(minutes=a.duration) if a.duration > 0 else None

    log(f"Bắt đầu sau {a.delay:.0f}s | interval={a.interval}s ±{a.jitter}s | "
        f"app={a.app or 'tắt'} window={a.window or 'tắt'} tab={a.tab or 'tắt'}"
        + (f" | dừng lúc {end_at:%H:%M}" if end_at else ""))
    log("Dừng: Ctrl+C")
    time.sleep(a.delay)

    count = 0
    try:
        while True:
            if end_at and datetime.now() >= end_at:
                log("Hết thời gian đã đặt. Dừng.")
                break

            count += 1
            move_mouse(a.offset)
            if a.app and count % a.app == 0:
                time.sleep(0.5)
                switch_app()
            if a.window and count % a.window == 0:
                time.sleep(0.5)
                switch_window()
            if a.tab and count % a.tab == 0:
                time.sleep(0.5)
                switch_tab()

            wait = max(1.0, a.interval + random.uniform(-a.jitter, a.jitter))
            time.sleep(wait)
    except KeyboardInterrupt:
        log("Đã dừng (Ctrl+C).")


if __name__ == "__main__":
    main()
