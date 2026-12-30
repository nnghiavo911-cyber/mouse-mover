#!/usr/bin/env python3
"""
Mouse Mover (macOS) - app giao diện để tự động di chuyển chuột,
chuyển qua lại giữa các ứng dụng BẠN CHỌN, chuyển cửa sổ và tab.

Cài đặt:
    pip3 install pyautogui
    (Nếu dùng Python của Homebrew mà báo thiếu tkinter: brew install python-tk)

Cấp quyền (bắt buộc):
    System Settings > Privacy & Security > Accessibility  -> bật cho Terminal
    Lần đầu chuyển app, macOS sẽ hỏi quyền điều khiển "System Events" -> bấm OK.

Chạy:
    python3 mouse_mover_app.py
"""

import json
import os
import sys
import random
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import ttk, messagebox

try:
    import pyautogui
except ImportError:
    raise SystemExit("Thiếu thư viện. Chạy: pip3 install pyautogui")

# Không dùng failsafe: chuột ở góc màn hình không làm app dừng.
# Dừng bằng nút ■ Dừng, hết thời gian đã đặt, hoặc đóng cửa sổ.
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0.05

VERSION = "1.6.0"
APP_DIR = Path(__file__).resolve().parent
CONFIG = Path.home() / ".mouse_mover.json"
DEFAULTS = {
    "interval": 60, "jitter": 15, "offset": 150, "duration": 0,
    "move_mouse": True, "mouse_mode": "Trong cửa sổ app đang bật",
    "switch_app": False, "app_every": 3, "app_order": "Ngẫu nhiên",
    "open_on_start": True, "no_desktop": True,
    "skip_keywords": "",
    "switch_window": False, "window_every": 4,
    "switch_tab": False, "tab_every": 2,
    "scroll": False, "scroll_every": 1, "scroll_max": 5,
    "run_mode": "Theo chu kỳ",
    # Quy tắc riêng cho CapCut
    "cc_enabled": False, "cc_app": "CapCut",
    "cc_play_min": 8, "cc_play_max": 25, "cc_repeats": 3, "cc_load_wait": 6,
    "cc_home": None, "cc_projects": [],
    "cc_back_chance": 40, "cc_back_secs": 4,
    "cc_close_key": "", "cc_order": "Tuần tự", "cc_after": "Luân phiên",
    "cc_pick": "auto",       # auto = tự tìm project có sẵn; manual = vị trí đã ghi
    "blocked_apps": [],      # app được tick = KHÔNG bao giờ chuyển qua
}

# App không bao giờ được chuyển qua (Finder = màn hình desktop)
NEVER_APPS = {"Finder", "Python", "python3", "Python3"}

# Phím tắt trong CapCut (chỉnh ở đây nếu phiên bản CapCut của bạn khác)
CC_KEY_PREV_CLIP = "up"      # nhảy về điểm cắt / đoạn trước
CC_KEY_STEP_BACK = "left"    # lùi 1 khung hình
CC_KEY_HOME = "home"         # về đầu timeline
CC_KEY_CLOSE = "cmd+w"       # đóng project (dùng khi chưa đặt phím đóng lẫn nút về)

# Làm gì sau mỗi lượt trong CapCut: giá trị lưu -> chữ hiện trên giao diện
CC_AFTER = {
    "Luân phiên": "Luân phiên: đổi project ↔ sang app khác",
    "Project": "Chỉ đổi project",
    "Ứng dụng": "Chỉ sang app khác đang mở",
}

# Tên phím người dùng hay gõ -> tên pyautogui hiểu
KEY_ALIASES = {"cmd": "command", "⌘": "command", "control": "ctrl", "opt": "option", "⌥": "option"}


def parse_keys(text):
    """'cmd+w' -> ['command', 'w']"""
    keys = [k.strip().lower() for k in text.split("+") if k.strip()]
    return [KEY_ALIASES.get(k, k) for k in keys]


# ---------------- macOS helpers ----------------
def osa(script, timeout=None):
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def running_apps():
    out = osa('tell application "System Events" to get name of every application '
              'process whose background only is false')
    return sorted({n.strip() for n in out.split(",") if n.strip()}, key=str.lower)


def frontmost_app():
    return osa('tell application "System Events" to get name of first application '
               'process whose frontmost is true')


def front_window_title():
    """Tiêu đề cửa sổ phía trước (với trình duyệt = tiêu đề tab đang mở)."""
    try:
        return osa('tell application "System Events" to tell (first application process '
                   'whose frontmost is true) to get name of front window')
    except Exception:
        return ""


def front_window_bounds():
    """Trả về (x, y, w, h) của cửa sổ phía trước của app đang bật."""
    out = osa("""
tell application "System Events"
    set p to first application process whose frontmost is true
    set wl to (windows of p whose value of attribute "AXMinimized" is false)
    if (count of wl) = 0 then error "app không có cửa sổ đang mở"
    set w to item 1 of wl
    try
        set mains to (windows of p whose value of attribute "AXMain" is true)
        if (count of mains) > 0 then set w to item 1 of mains
    end try
    return (position of w) & (size of w)
end tell""")
    x, y, w, h = [int(float(v)) for v in out.replace(" ", "").split(",")]
    return x, y, w, h


def windowed_apps():
    """App đang chạy và có ít nhất 1 cửa sổ (kể cả đang thu nhỏ)."""
    out = osa("""
tell application "System Events"
    set res to {}
    repeat with p in (application processes whose background only is false)
        try
            if (count of windows of p) > 0 then set end of res to name of p
        end try
    end repeat
    set AppleScript's text item delimiters to ","
    return res as text
end tell""")
    return sorted({n.strip() for n in out.split(",") if n.strip()}, key=str.lower)


def own_app_name():
    try:
        return osa('tell application "System Events" to get name of first application '
                   f'process whose unix id is {os.getpid()}')
    except Exception:
        return None


def front_window_count():
    """Số cửa sổ đang hiển thị (không thu nhỏ) của app phía trước."""
    try:
        return int(osa("""
tell application "System Events"
    set p to first application process whose frontmost is true
    return count of (windows of p whose value of attribute "AXMinimized" is false)
end tell"""))
    except Exception:
        return 1   # không đọc được thì coi như ổn, tránh làm phiền


def capcut_tiles():
    """Đọc các ô project đang hiện ở màn hình chính CapCut (app phía trước).
    Trả về (khung cửa sổ, [{title, x, y, w, h}]); danh sách rỗng nếu không ở màn hình chính."""
    out = osa("""
tell application "System Events"
    set p to first application process whose frontmost is true
    set w to window 1 of p
    try
        set mains to (windows of p whose value of attribute "AXMain" is true)
        if (count of mains) > 0 then set w to item 1 of mains
    end try
    set {x, y} to position of w
    set {a, b} to size of w
    set res to "WIN" & tab & x & tab & y & tab & a & tab & b
    set els to entire contents of w
    repeat with e in els
        try
            set d to description of e
            if d starts with "HomePageDraft" then
                set {x, y} to position of e
                set {a, b} to size of e
                set res to res & linefeed & d & tab & x & tab & y & tab & a & tab & b
            end if
        end try
    end repeat
    return res
end tell""", timeout=20)
    return parse_tiles(out)


def parse_tiles(out):
    win, tiles, titles = None, [], []
    for line in out.splitlines():
        parts = line.rsplit("\t", 4)
        if len(parts) != 5:
            continue
        try:
            x, y, w, h = [int(float(v)) for v in parts[1:]]
        except ValueError:
            continue
        if parts[0] == "WIN":
            win = (x, y, w, h)
        elif parts[0] == "HomePageDraft":
            tiles.append({"title": "", "x": x, "y": y, "w": w, "h": h})
        elif parts[0].startswith("HomePageDraftTitle:"):
            titles.append((parts[0].split(":", 1)[1], x, y))
    for t in tiles:
        for name, x, y in titles:
            if t["x"] <= x < t["x"] + t["w"] and t["y"] <= y < t["y"] + t["h"]:
                t["title"] = name
    return win, tiles


def activate_app(name):
    """Đưa app lên trước; nếu mọi cửa sổ đang thu nhỏ thì mở lại 1 cửa sổ."""
    safe = name.replace('"', '\\"')
    osa(f"""
tell application "System Events"
    set p to process "{safe}"
    set frontmost of p to true
    try
        if (count of (windows of p whose value of attribute "AXMinimized" is false)) = 0 then
            set value of attribute "AXMinimized" of window 1 of p to false
        end if
    end try
end tell""")


# ---------------- Worker ----------------
class Worker(threading.Thread):
    def __init__(self, cfg, log):
        super().__init__(daemon=True)
        self.cfg, self.log = cfg, log
        self.stop_event = threading.Event()
        self.rr_index = 0
        self.cc_index = -1
        self.cc_last = "app"        # việc vừa làm sau lượt CapCut trước: "project" / "app"
        self.cc_opened = []         # tên project đã mở gần đây (để không mở lặp lại)
        self.cc_away = False        # đang tạm rời CapCut sang app khác
        self.last_good = None
        self.own = own_app_name()

    def stop(self):
        self.stop_event.set()

    def move_mouse(self):
        sw, sh = pyautogui.size()
        x, y = pyautogui.position()
        where = ""
        if self.cfg["mouse_mode"] == "Trong cửa sổ app đang bật":
            try:
                wx, wy, ww, wh = front_window_bounds()
                # Chừa lề, bỏ thanh tiêu đề (~40px) để tránh nút đóng/thu nhỏ
                left, right = max(wx + 20, 40), min(wx + ww - 20, sw - 40)
                top, bottom = max(wy + 40, 40), min(wy + wh - 20, sh - 40)
                if right > left and bottom > top:
                    nx, ny = random.randint(left, right), random.randint(top, bottom)
                    where = " (trong cửa sổ)"
                else:
                    raise ValueError("cửa sổ nằm ngoài màn hình")
            except Exception as e:
                msg = str(e).split(":")[-1].strip()[:60]
                self.log(f"Không lấy được cửa sổ ({msg}) → di chuyển trong vùng giữa màn hình")
                nx = random.randint(100, max(101, sw - 100))
                ny = random.randint(100, max(101, sh - 100))   # xa góc màn hình (hot corner)
        else:
            nx = ny = None
        if nx is None:
            off = self.cfg["offset"]
            nx = min(max(x + random.randint(-off, off), 40), sw - 40)
            ny = min(max(y + random.randint(-off, off), 40), sh - 40)
        self.human_move(nx, ny)
        self.log(f"Chuột ({x},{y}) → ({nx},{ny}){where}")
        # Dừng nghỉ như đang đọc
        if random.random() < 0.4 and self.cfg["interval"] > 8:
            pause = random.uniform(2, 6)
            self.log(f"Dừng đọc {pause:.0f}s")
            self.stop_event.wait(pause)

    def human_move(self, nx, ny):
        """Đi theo đường cong Bezier; đôi khi vượt quá điểm đến rồi quay lại."""
        sw, sh = pyautogui.size()
        clamp = lambda v, hi: min(max(v, 40), hi - 40)
        x0, y0 = pyautogui.position()
        tx, ty = nx, ny
        overshoot = random.random() < 0.35 and abs(nx - x0) + abs(ny - y0) > 150
        if overshoot:
            d = max(1.0, ((nx - x0) ** 2 + (ny - y0) ** 2) ** 0.5)
            k = random.uniform(20, 60)
            tx = clamp(int(nx + (nx - x0) / d * k), sw)
            ty = clamp(int(ny + (ny - y0) / d * k), sh)
        self._bezier(x0, y0, tx, ty, random.uniform(0.5, 1.3))
        if overshoot:
            time.sleep(random.uniform(0.1, 0.3))
            self._bezier(tx, ty, nx, ny, random.uniform(0.15, 0.35), bend=0.05)

    def _bezier(self, x0, y0, x1, y1, duration, bend=0.25):
        dist = max(1.0, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
        # điểm điều khiển lệch khỏi đường thẳng -> đường cong
        px, py = -(y1 - y0) / dist, (x1 - x0) / dist
        off = random.uniform(-bend, bend) * dist
        cx = (x0 + x1) / 2 + px * off
        cy = (y0 + y1) / 2 + py * off
        steps = max(8, int(duration * 60))
        sw, sh = pyautogui.size()
        for i in range(1, steps + 1):
            if self.stop_event.is_set():
                return
            t = i / steps
            t = t * t * (3 - 2 * t)             # chậm đầu, chậm cuối
            u = 1 - t
            x = u * u * x0 + 2 * u * t * cx + t * t * x1
            y = u * u * y0 + 2 * u * t * cy + t * t * y1
            pyautogui.moveTo(min(max(x, 2), sw - 2), min(max(y, 2), sh - 2), _pause=False)
            time.sleep(duration / steps)

    # ---- bỏ qua trang/cửa sổ theo từ khoá ----
    def keywords(self):
        return [k.strip().lower() for k in self.cfg["skip_keywords"].split(",") if k.strip()]

    def is_blocked(self, title):
        t = title.lower()
        return any(k in t for k in self.keywords())

    def avoid_blocked(self, keys, label, max_tries=15):
        """Nếu cửa sổ/tab hiện tại chứa từ khoá bị chặn thì bấm phím tiếp để qua cái khác."""
        if not self.keywords():
            return
        for _ in range(max_tries):
            time.sleep(0.35)
            title = front_window_title()
            if not self.is_blocked(title):
                return
            self.log(f"Bỏ qua {label}: {title[:60]}")
            pyautogui.hotkey(*keys)
        self.log(f"Mọi {label} đều chứa từ khoá bị chặn")

    # ---- chống về màn hình desktop ----
    def bad_app(self, name):
        return (not name) or name in NEVER_APPS or name in self.cfg["blocked_apps"]

    def candidates(self):
        """App được phép chuyển qua: đang mở, có cửa sổ, không bị tick cấm, không phải Finder/desktop."""
        try:
            apps = windowed_apps()
        except Exception as e:
            self.log(f"Không lấy được danh sách app: {e}")
            return []
        return [a for a in apps if not self.bad_app(a) and a != self.own]

    def guard(self):
        """Nếu đang ở desktop/Finder/app bị cấm/app không còn cửa sổ → quay lại app hợp lệ."""
        if not self.cfg["no_desktop"]:
            return
        try:
            f = frontmost_app()
        except Exception:
            return
        if f == self.own:
            return                      # đang ở cửa sổ của chính app này, không phải desktop
        if not self.bad_app(f) and front_window_count() > 0:
            self.last_good = f
            return
        target = self.last_good if not self.bad_app(self.last_good) else None
        if target not in self.candidates():
            cands = self.candidates()
            target = random.choice(cands) if cands else None
        if not target:
            self.log("Cảnh báo: đang ở desktop nhưng không còn app nào hợp lệ để quay lại")
            return
        try:
            activate_app(target)
            self.log(f"Chống về desktop: quay lại {target}")
        except Exception as e:
            self.log(f"Không quay lại được {target}: {e}")

    def switch_app(self):
        try:
            current = frontmost_app()
        except Exception:
            current = None
        apps = self.candidates()
        if not apps:
            self.log("Không có ứng dụng nào để chuyển (mọi app đều bị tick cấm hoặc không có cửa sổ)")
            return
        if self.cfg["app_order"] == "Lần lượt":
            target = apps[self.rr_index % len(apps)]
            self.rr_index += 1
            if target == current and len(apps) > 1:
                target = apps[self.rr_index % len(apps)]
                self.rr_index += 1
        else:
            choices = [a for a in apps if a != current] or apps
            target = random.choice(choices)
        try:
            activate_app(target)
            self.last_good = target
            self.log(f"Chuyển sang ứng dụng: {target}")
            if self.is_capcut(target):
                self.capcut_turn()
                return
            self.avoid_blocked(("command", "`"), "cửa sổ")
            self.guard()
        except Exception as e:
            self.log(f"Không chuyển được sang {target} (app đã tắt?): {e}")

    # ---------------- Quy tắc CapCut ----------------
    def is_capcut(self, name):
        c = self.cfg
        return bool(c["cc_enabled"]) and c["cc_app"].strip().lower() in (name or "").lower()

    def capcut_front(self):
        try:
            return self.is_capcut(frontmost_app())
        except Exception:
            return False

    def can_switch_app(self):
        """Người dùng có cho đổi app không (chế độ ngẫu nhiên mà chưa tick gì thì mặc định có)."""
        c = self.cfg
        if c["switch_app"]:
            return True
        return c["run_mode"] == "Ngẫu nhiên" and not (
            c["switch_tab"] or c["switch_window"] or c["scroll"])

    def finish_capcut(self):
        """Xong một lượt CapCut: ở lại để đổi project (chu kỳ sau) hoặc sang app khác."""
        if self.stop_event.is_set() or not self.capcut_front():
            return
        others = [a for a in self.candidates() if not self.is_capcut(a)]
        has_projects = self.cc_has_projects()
        mode = self.cfg["cc_after"]
        if mode == "Project":
            action = "project"
        elif mode == "Ứng dụng":
            action = "app"
        else:
            action = "project" if self.cc_last == "app" else "app"
        # Việc được chọn không làm được thì làm việc còn lại
        if action == "project" and not has_projects and others:
            self.log("CapCut: chưa ghi vị trí project → sang app khác")
            action = "app"
        elif action == "app" and not others:
            self.log("CapCut: không có app khác đang mở → đổi project")
            action = "project"
        self.cc_last = action
        if action == "project":
            self.log("CapCut: xong lượt → lượt sau đổi project" if has_projects else
                     "CapCut: chưa ghi project và không có app khác → ở lại project này")
            return
        target = random.choice(others)
        try:
            activate_app(target)
            self.last_good = target
            self.cc_away = True
            self.log(f"CapCut: xong lượt → sang {target}")
            self.avoid_blocked(("command", "`"), "cửa sổ")
            self.guard()
        except Exception as e:
            self.log(f"Không chuyển được sang {target}: {e}")

    def capcut_turn(self):
        """Một lượt CapCut trọn vẹn, thay cho cuộn/đổi tab thường."""
        self.cc_away = False
        self.capcut_session()
        self.finish_capcut()

    def back_to_capcut(self):
        """Khi không bật 'Chuyển ứng dụng' thì tự quay lại CapCut sau 1 chu kỳ ở app khác."""
        if not self.cc_away or self.can_switch_app():
            return
        self.cc_away = False
        for name in self.candidates():
            if self.is_capcut(name):
                try:
                    activate_app(name)
                    self.last_good = name
                    self.log(f"Quay lại {name}")
                except Exception as e:
                    self.log(f"Không quay lại được {name}: {e}")
                return

    def cc_wait(self, seconds):
        """Chờ nhưng vẫn dừng ngay nếu bấm Dừng; trả về True nếu bị dừng."""
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.wait(min(0.5, end - time.time())):
                return True
        return False

    def cc_click(self, pt, label):
        pyautogui.moveTo(pt[0], pt[1], duration=random.uniform(0.4, 1.0),
                         tween=pyautogui.easeInOutQuad)
        pyautogui.click()
        self.log(f"CapCut: click {label} ({pt[0]},{pt[1]})")

    def cc_has_projects(self):
        return self.cfg["cc_pick"] == "auto" or bool(self.cfg["cc_projects"])

    def cc_tiles(self):
        try:
            if self.capcut_front():
                return capcut_tiles()
        except Exception:
            pass                    # không đọc được = coi như không ở màn hình chính
        return None, []

    def cc_close_project(self):
        """Thoát project về màn hình chính. Trả về False nếu phải dừng."""
        c = self.cfg
        close_key = c["cc_close_key"].strip()
        if not close_key and not c["cc_home"]:
            close_key = CC_KEY_CLOSE    # không có cách thoát nào được đặt -> dùng phím mặc định
        if not self.capcut_front():
            self.log("CapCut không còn ở phía trước → bỏ qua")
            return False
        keys = parse_keys(close_key)
        if keys:
            pyautogui.hotkey(*keys)
            self.log(f"CapCut: đóng project ({close_key})")
            if self.cc_wait(2):
                return False
            if not self.capcut_front() or front_window_count() == 0:
                # đã đóng luôn cửa sổ cuối (vd đang ở sẵn màn hình project) -> mở lại
                self.log("CapCut: mở lại màn hình project")
                subprocess.run(["open", "-a", c["cc_app"].strip()], capture_output=True)
                if self.cc_wait(3):
                    return False
        if c["cc_home"]:
            self.cc_click(c["cc_home"], "về màn hình project")
            if self.cc_wait(3):
                return False
        return True

    def cc_next_project(self):
        """Đóng project hiện tại rồi mở project khác. Trả về False nếu phải dừng."""
        if self.cfg["cc_pick"] != "auto":
            return self.cc_close_project() and self.cc_open_recorded()
        win, tiles = self.cc_tiles()
        if not tiles:                   # đang ở trong project
            if not self.cc_close_project():
                return False
            for _ in range(4):          # chờ màn hình chính hiện ra
                win, tiles = self.cc_tiles()
                if tiles:
                    break
                if self.cc_wait(1.5):
                    return False
        if tiles:
            return self.cc_open_random(win, tiles)
        if self.cfg["cc_projects"]:
            self.log("CapCut: không đọc được danh sách project → dùng vị trí đã ghi")
            return self.cc_open_recorded()
        self.log("CapCut: không thấy project nào ở màn hình chính → bỏ qua lượt này")
        return False

    @staticmethod
    def cc_tile_point(win, t):
        """Điểm click trên ảnh bìa của ô project; None nếu ô nằm ngoài phần nhìn thấy."""
        x, y = t["x"] + t["w"] // 2, t["y"] + int(t["h"] * 0.4)
        sw, sh = pyautogui.size()
        ok = (max(win[0], 0) < x < min(win[0] + win[2], sw)
              and max(win[1], 0) + 60 < y < min(win[1] + win[3], sh) - 10)
        return (x, y) if ok else None

    def cc_reveal(self, win, tiles, idx):
        """Cuộn tới khi ô idx nhìn thấy được. Trả về (win, tiles, điểm click hoặc None)."""
        for _ in range(8):
            if idx >= len(tiles):
                break
            point = self.cc_tile_point(win, tiles[idx])
            if point:
                return win, tiles, point
            down = tiles[idx]["y"] > win[1] + win[3] // 2
            pyautogui.moveTo(win[0] + win[2] // 2, win[1] + win[3] - 60, duration=0.4)
            pyautogui.scroll(-5 if down else 5)
            if self.cc_wait(0.8):
                break
            win, tiles = self.cc_tiles()
        return win, tiles, None

    def cc_open_random(self, win, tiles):
        """Mở ngẫu nhiên 1 project có sẵn, ưu tiên cái chưa mở gần đây; cuộn tới nếu bị khuất."""
        order = list(range(len(tiles)))
        random.shuffle(order)
        idx = point = None
        for i in order:
            if i < len(tiles) and tiles[i]["title"] in self.cc_opened:
                continue
            win, tiles, pt = self.cc_reveal(win, tiles, i)
            if self.stop_event.is_set():
                return False
            if not tiles:
                self.log("CapCut: mất màn hình chính khi đang cuộn → bỏ qua lượt này")
                return False
            # ô bị khuất chỉ biết tên sau khi cuộn tới -> kiểm tra lại
            if pt and tiles[i]["title"] not in self.cc_opened:
                idx, point = i, pt
                break
        if point is None:               # đã mở hết một vòng -> làm lại, chỉ tránh cái vừa mở
            self.cc_opened = self.cc_opened[-1:]
            seen = [i for i, t in enumerate(tiles) if self.cc_tile_point(win, t)]
            seen = [i for i in seen if tiles[i]["title"] not in self.cc_opened] or seen
            if not seen:
                self.log("CapCut: không có project nào nhìn thấy được → bỏ qua lượt này")
                return False
            idx = random.choice(seen)
            point = self.cc_tile_point(win, tiles[idx])
        if not self.capcut_front():
            self.log("CapCut không còn ở phía trước → bỏ qua")
            return False
        title = tiles[idx]["title"]
        if title:
            self.cc_opened.append(title)
        self.cc_click(point, f"mở project “{title or idx + 1}”")
        return not self.cc_wait(self.cfg["cc_load_wait"])

    def cc_open_recorded(self):
        """Mở project theo vị trí đã ghi tay."""
        c = self.cfg
        projects = c["cc_projects"]
        n = len(projects)
        if c["cc_order"] == "Ngẫu nhiên" and n > 1:
            idx = random.choice([i for i in range(n) if i != self.cc_index])
        else:
            idx = (self.cc_index + 1) % n
        self.cc_index = idx
        if not self.capcut_front():
            self.log("CapCut không còn ở phía trước → bỏ qua")
            return False
        self.cc_click(projects[idx], f"mở project #{idx + 1}/{n}")
        return not self.cc_wait(c["cc_load_wait"])

    def cc_rewind(self):
        """Quay lại đoạn trước thay vì chỉ chạy tới. Trả về True nếu bị dừng."""
        mode = random.choice(["prev", "scrub", "scrub", "home"])
        if mode == "prev":
            n = random.randint(1, 3)
            for _ in range(n):
                if not self.capcut_front():
                    return False
                pyautogui.press(CC_KEY_PREV_CLIP)
                if self.cc_wait(0.4):
                    return True
            self.log(f"CapCut: về đoạn trước (↑ ×{n})")
        elif mode == "home":
            pyautogui.press(CC_KEY_HOME)
            self.log("CapCut: về đầu timeline")
        else:
            secs = random.uniform(self.cfg["cc_back_secs"] * 0.5, self.cfg["cc_back_secs"] * 1.5)
            end, presses = time.time() + secs, 0
            while time.time() < end:
                if self.stop_event.is_set():
                    return True
                if not self.capcut_front():
                    return False
                pyautogui.press(CC_KEY_STEP_BACK, _pause=False)
                presses += 1
                time.sleep(0.02)
            self.log(f"CapCut: chạy ngược (← {presses} khung hình, {secs:.0f}s)")
        return self.cc_wait(random.uniform(0.5, 1.5))

    def capcut_session(self):
        c = self.cfg
        time.sleep(1.0)
        # 1) Đóng project hiện tại, mở project khác (nếu đã ghi vị trí)
        if self.cc_has_projects() and c["cc_after"] != "Ứng dụng" and not self.cc_next_project():
            return
        # 2) Lùi lại đoạn trước (ngẫu nhiên) + Space phát một lúc rồi dừng, lặp lại
        for r in range(max(1, c["cc_repeats"])):
            if not self.capcut_front():
                self.log("CapCut không còn ở phía trước → ngừng bấm phím")
                return
            if random.random() * 100 < c["cc_back_chance"] and self.cc_rewind():
                return
            dur = random.uniform(c["cc_play_min"], max(c["cc_play_min"], c["cc_play_max"]))
            pyautogui.press("space")
            self.log(f"CapCut: Space ▶ phát {dur:.0f}s (lần {r + 1}/{c['cc_repeats']})")
            stopped = self.cc_wait(dur)
            if self.capcut_front():
                pyautogui.press("space")
                self.log("CapCut: Space ■ dừng")
            if stopped or self.cc_wait(random.uniform(1, 3)):
                return

    def switch_window(self):
        if front_window_count() < 2:
            self.log("App chỉ có 1 cửa sổ → giữ nguyên (không về desktop)")
            return
        keys = ("command", "shift", "`") if random.random() < 0.3 else ("command", "`")
        pyautogui.hotkey(*keys)
        self.log("Chuyển cửa sổ (" + "+".join(keys).replace("command", "Cmd") + ")")
        self.avoid_blocked(keys, "cửa sổ")
        self.guard()

    def switch_tab(self):
        before = front_window_title()
        keys = ("ctrl", "shift", "tab") if random.random() < 0.3 else ("ctrl", "tab")
        pyautogui.hotkey(*keys)
        self.log("Chuyển tab (" + "+".join(keys).title() + ")")
        time.sleep(0.35)
        if before and front_window_title() == before:
            self.log("Tab không đổi (có thể app chỉ có 1 tab) → giữ nguyên")
        self.avoid_blocked(keys, "tab")
        self.guard()

    def do_scroll(self, steps=None):
        """Cuộn theo từng đợt: vài đợt xuống (nghỉ đọc giữa các đợt), thỉnh thoảng cuộn ngược lên một chút."""
        mx = max(1, self.cfg["scroll_max"])
        bursts = steps or random.randint(2, 4)
        down = 0
        for _ in range(bursts):
            if self.stop_event.is_set():
                return
            for _ in range(random.randint(2, 4)):          # 1 đợt = vài nấc nhỏ liên tiếp
                amount = random.randint(1, mx)
                pyautogui.scroll(-amount)
                down += amount
                time.sleep(random.uniform(0.05, 0.15))
            if self.stop_event.wait(random.uniform(0.8, 2.5)):   # dừng đọc
                return
        self.log(f"Cuộn xuống {down} nấc ({bursts} đợt)")
        if random.random() < 0.35:
            up = 0
            for _ in range(random.randint(1, 2)):
                for _ in range(random.randint(1, 3)):
                    amount = random.randint(1, mx)
                    pyautogui.scroll(amount)
                    up += amount
                    time.sleep(random.uniform(0.05, 0.15))
                if self.stop_event.wait(random.uniform(0.6, 1.5)):
                    return
            self.log(f"Cuộn ngược lên {up} nấc")

    def random_step(self):
        """Chế độ ngẫu nhiên: mỗi lượt chọn ngẫu nhiên 1-2 hành động trong số đã tick."""
        c = self.cfg
        pool = {"app": 20, "tab": 25, "window": 10, "scroll": 45}   # trọng số
        enabled = {k: w for k, w in pool.items() if c[{"app": "switch_app", "tab": "switch_tab",
                   "window": "switch_window", "scroll": "scroll"}[k]]}
        if not enabled:   # chưa tick gì -> dùng scroll, tab, app
            enabled = {"app": 20, "tab": 30, "scroll": 50}
        k = random.choice([1, 1, 2]) if len(enabled) > 1 else 1
        picked = set()
        while len(picked) < k:
            picked.add(random.choices(list(enabled), weights=list(enabled.values()))[0])
        if "app" in picked:
            self.switch_app()
            time.sleep(random.uniform(0.5, 1.2))
            if self.capcut_front():     # ở lại CapCut: không đổi tab/cuộn trong project
                if c["move_mouse"]:
                    self.move_mouse()
                return
        if "window" in picked:
            self.switch_window()
            time.sleep(random.uniform(0.3, 0.8))
        if "tab" in picked:
            self.switch_tab()
            time.sleep(random.uniform(0.3, 0.8))
        if c["move_mouse"] or "scroll" in picked:
            self.move_mouse()   # đưa chuột vào cửa sổ trước khi cuộn
        if "scroll" in picked:
            time.sleep(random.uniform(0.2, 0.6))
            self.do_scroll(steps=random.randint(1, 4))

    def run(self):
        c = self.cfg
        end_at = datetime.now() + timedelta(minutes=c["duration"]) if c["duration"] > 0 else None
        self.log("Bắt đầu" + (f", tự dừng lúc {end_at:%H:%M}" if end_at else ""))
        if self.stop_event.wait(0.5):
            return
        count = 0
        try:
            if c["open_on_start"]:
                self.switch_app()      # mở ngay 1 app được phép, không chờ chu kỳ đầu
            while not self.stop_event.is_set():
                if end_at and datetime.now() >= end_at:
                    self.log("Hết thời gian đã đặt.")
                    break
                count += 1
                self.guard()
                if count > 1:
                    self.back_to_capcut()
                if self.capcut_front():
                    self.capcut_turn()
                    if c["move_mouse"] and not self.stop_event.is_set():
                        self.move_mouse()
                    wait = max(1.0, c["interval"] + random.uniform(-c["jitter"], c["jitter"]))
                    if self.stop_event.wait(wait):
                        break
                    continue
                if c["run_mode"] == "Ngẫu nhiên":
                    self.random_step()
                    wait = max(1.0, c["interval"] + random.uniform(-c["jitter"], c["jitter"]))
                    if self.stop_event.wait(wait):
                        break
                    continue
                if c["switch_app"] and count % c["app_every"] == 0:
                    self.switch_app()
                    time.sleep(0.6)
                in_cc = self.capcut_front()     # ở lại CapCut: không đổi tab/cuộn trong project
                if c["switch_window"] and not in_cc and count % c["window_every"] == 0:
                    self.switch_window()
                    time.sleep(0.4)
                if c["switch_tab"] and not in_cc and count % c["tab_every"] == 0:
                    self.switch_tab()
                    time.sleep(0.4)
                if c["move_mouse"]:
                    self.move_mouse()
                if c["scroll"] and not in_cc and count % c["scroll_every"] == 0:
                    time.sleep(0.3)
                    self.do_scroll()
                wait = max(1.0, c["interval"] + random.uniform(-c["jitter"], c["jitter"]))
                if self.stop_event.wait(wait):
                    break
        except Exception as e:
            self.log(f"Lỗi: {e}")
        self.log("Đã dừng.")


# ---------------- GUI ----------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Mouse Mover v{VERSION}")
        self.minsize(560, 420)
        sh = self.winfo_screenheight()
        self.geometry(f"620x{min(900, sh - 120)}")
        self.worker = None
        self.cfg = self.load_cfg()
        self.build()
        self.refresh_apps()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll_worker()

    # config
    def load_cfg(self):
        cfg = dict(DEFAULTS)
        try:
            cfg.update(json.loads(CONFIG.read_text()))
        except Exception:
            pass
        return cfg

    def save_cfg(self):
        try:
            CONFIG.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=2))
        except Exception:
            pass

    # UI
    def build(self):
        pad = {"padx": 8, "pady": 4}
        # --- Thanh trên cùng: nút Bắt đầu/Dừng luôn hiển thị ---
        b = ttk.Frame(self, padding=(10, 8))
        b.pack(side="top", fill="x")
        self.btn = ttk.Button(b, text="▶ Bắt đầu", command=self.toggle)
        self.btn.pack(side="left")
        self.status = ttk.Label(b, text="Đang dừng", foreground="gray")
        self.status.pack(side="left", padx=10)
        self.btn_update = ttk.Button(b, text="⟳ Cập nhật", command=self.check_update)
        self.btn_update.pack(side="right")
        ttk.Label(b, text=f"v{VERSION}", foreground="gray").pack(side="right", padx=6)
        ttk.Separator(self).pack(side="top", fill="x")

        # --- Phần cài đặt cuộn được ---
        outer = ttk.Frame(self)
        outer.pack(side="top", fill="both", expand=True)
        self.main_canvas = tk.Canvas(outer, highlightthickness=0, yscrollincrement=1)
        msb = ttk.Scrollbar(outer, orient="vertical", command=self.main_canvas.yview)
        self.main_canvas.configure(yscrollcommand=msb.set)
        msb.pack(side="right", fill="y")
        self.main_canvas.pack(side="left", fill="both", expand=True)
        root = ttk.Frame(self.main_canvas, padding=10)
        win = self.main_canvas.create_window((0, 0), window=root, anchor="nw")
        root.bind("<Configure>", lambda e: self.main_canvas.configure(
            scrollregion=self.main_canvas.bbox("all")))
        self.main_canvas.bind("<Configure>", lambda e: self.main_canvas.itemconfigure(
            win, width=e.width))
        # Cuộn bằng con lăn chuột và touchpad (2 ngón)
        self.bind_all("<MouseWheel>", self.on_wheel)
        self.bind_all("<Shift-MouseWheel>", lambda e: "break")
        try:   # Tk 9 (Python mới) gửi sự kiện riêng cho touchpad
            self.bind_all("<TouchpadScroll>", self.on_touchpad)
        except tk.TclError:
            pass
        # Không cho con lăn vô tình đổi giá trị ô số / ô chọn khi đang cuộn
        for cls in ("TSpinbox", "TCombobox", "Spinbox"):
            try:
                self.unbind_class(cls, "<MouseWheel>")
            except tk.TclError:
                pass

        # Thời gian
        t = ttk.LabelFrame(root, text="Thời gian", padding=8)
        t.pack(fill="x", **pad)
        self.v_interval = tk.DoubleVar(value=self.cfg["interval"])
        self.v_jitter = tk.DoubleVar(value=self.cfg["jitter"])
        self.v_duration = tk.DoubleVar(value=self.cfg["duration"])
        for r, (lbl, var, hint) in enumerate([
            ("Mỗi (giây):", self.v_interval, ""),
            ("Lệch ngẫu nhiên ± (giây):", self.v_jitter, ""),
            ("Tự dừng sau (phút):", self.v_duration, "0 = chạy mãi"),
        ]):
            ttk.Label(t, text=lbl).grid(row=r, column=0, sticky="w")
            ttk.Spinbox(t, textvariable=var, from_=0, to=100000, width=8).grid(row=r, column=1, sticky="w", padx=6)
            ttk.Label(t, text=hint, foreground="gray").grid(row=r, column=2, sticky="w")

        # Hành động
        h = ttk.LabelFrame(root, text="Hành động", padding=8)
        h.pack(fill="x", **pad)
        self.v_run_mode = tk.StringVar(value=self.cfg["run_mode"])
        top_h = ttk.Frame(h)
        top_h.grid(row=10, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(top_h, text="Kiểu chạy:").pack(side="left")
        ttk.Combobox(top_h, textvariable=self.v_run_mode, state="readonly", width=14,
                     values=["Theo chu kỳ", "Ngẫu nhiên"]).pack(side="left", padx=6)
        ttk.Label(h, text="   Ngẫu nhiên: mỗi lượt tự chọn 1-2 việc trong các việc đã tick "
                          "(bỏ qua \"cứ mỗi N lần\"); cuộn ngẫu nhiên 1-6 lần.",
                  foreground="gray", wraplength=520).grid(row=11, column=0, columnspan=3, sticky="w")
        self.v_move = tk.BooleanVar(value=self.cfg["move_mouse"])
        self.v_offset = tk.IntVar(value=self.cfg["offset"])
        self.v_mouse_mode = tk.StringVar(value=self.cfg["mouse_mode"])
        ttk.Checkbutton(h, text="Di chuyển chuột:", variable=self.v_move).grid(row=0, column=0, sticky="w")
        ttk.Combobox(h, textvariable=self.v_mouse_mode, state="readonly", width=26,
                     values=["Trong cửa sổ app đang bật", "Quanh vị trí hiện tại"]
                     ).grid(row=0, column=1, columnspan=2, sticky="w")
        self.v_scroll = tk.BooleanVar(value=self.cfg["scroll"])
        self.v_scroll_every = tk.IntVar(value=self.cfg["scroll_every"])
        self.v_scroll_max = tk.IntVar(value=self.cfg["scroll_max"])
        ttk.Checkbutton(h, text="Cuộn trang (scroll), cứ mỗi", variable=self.v_scroll
                        ).grid(row=4, column=0, sticky="w")
        ttk.Spinbox(h, textvariable=self.v_scroll_every, from_=1, to=100, width=4
                    ).grid(row=4, column=1, sticky="w")
        ttk.Label(h, text="lần").grid(row=4, column=2, sticky="w", padx=4)
        ttk.Label(h, text="   Mỗi lần cuộn tối đa (nấc):").grid(row=6, column=0, sticky="w")
        ttk.Spinbox(h, textvariable=self.v_scroll_max, from_=1, to=50, width=6
                    ).grid(row=6, column=1, sticky="w")
        ttk.Label(h, text="   Khoảng cách tối đa khi di chuyển quanh vị trí hiện tại (px):"
                  ).grid(row=5, column=0, sticky="w")
        ttk.Spinbox(h, textvariable=self.v_offset, from_=5, to=2000, width=6).grid(row=5, column=1, sticky="w")

        self.v_sw_app = tk.BooleanVar(value=self.cfg["switch_app"])
        self.v_app_every = tk.IntVar(value=self.cfg["app_every"])
        self.v_sw_win = tk.BooleanVar(value=self.cfg["switch_window"])
        self.v_win_every = tk.IntVar(value=self.cfg["window_every"])
        self.v_sw_tab = tk.BooleanVar(value=self.cfg["switch_tab"])
        self.v_tab_every = tk.IntVar(value=self.cfg["tab_every"])
        for r, (lbl, b, n) in enumerate([
            ("Chuyển ứng dụng (trong danh sách bên dưới), cứ mỗi", self.v_sw_app, self.v_app_every),
            ("Chuyển cửa sổ cùng app (Cmd+`), cứ mỗi", self.v_sw_win, self.v_win_every),
            ("Chuyển tab (Ctrl+Tab), cứ mỗi", self.v_sw_tab, self.v_tab_every),
        ], start=1):
            ttk.Checkbutton(h, text=lbl, variable=b).grid(row=r, column=0, sticky="w")
            ttk.Spinbox(h, textvariable=n, from_=1, to=100, width=4).grid(row=r, column=1, sticky="w")
            ttk.Label(h, text="lần").grid(row=r, column=2, sticky="w", padx=4)

        self.v_open_start = tk.BooleanVar(value=self.cfg["open_on_start"])
        self.v_no_desktop = tk.BooleanVar(value=self.cfg["no_desktop"])
        ttk.Checkbutton(h, text="Bấm Bắt đầu là mở ngay 1 app được phép (không chờ chu kỳ)",
                        variable=self.v_open_start).grid(row=8, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(h, text="Không bao giờ để rơi về màn hình desktop (tự quay lại app)",
                        variable=self.v_no_desktop).grid(row=9, column=0, columnspan=3, sticky="w")

        # Ứng dụng
        a = ttk.LabelFrame(root, text="Danh sách ứng dụng: TICK = KHÔNG chuyển qua app đó", padding=8)
        a.pack(fill="both", expand=True, **pad)
        top = ttk.Frame(a)
        top.pack(fill="x")
        ttk.Button(top, text="↻ Làm mới danh sách", command=self.refresh_apps).pack(side="left")
        ttk.Label(top, text="  Thứ tự:").pack(side="left")
        self.v_order = tk.StringVar(value=self.cfg["app_order"])
        ttk.Combobox(top, textvariable=self.v_order, values=["Ngẫu nhiên", "Lần lượt"],
                     width=11, state="readonly").pack(side="left")
        ttk.Button(top, text="Chọn hết", command=lambda: self.set_all(True)).pack(side="left", padx=(10, 0))
        ttk.Button(top, text="Bỏ chọn hết", command=lambda: self.set_all(False)).pack(side="left")
        self.mode_hint = ttk.Label(a, foreground="gray")
        self.mode_hint.pack(anchor="w", pady=(4, 0))

        lf = ttk.Frame(a)
        lf.pack(fill="both", expand=True, pady=(6, 0))
        self.app_canvas = tk.Canvas(lf, height=170, highlightthickness=0, yscrollincrement=1)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.app_canvas.yview)
        self.app_frame = ttk.Frame(self.app_canvas)
        self.app_frame.bind("<Configure>", lambda e: self.app_canvas.configure(
            scrollregion=self.app_canvas.bbox("all")))
        self.app_canvas.create_window((0, 0), window=self.app_frame, anchor="nw")
        self.app_canvas.configure(yscrollcommand=sb.set)
        self.app_canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.app_vars = {}

        k = ttk.LabelFrame(root, text="Bỏ qua trang / cửa sổ có tiêu đề chứa (phân cách bằng dấu phẩy)",
                           padding=8)
        k.pack(fill="x", **pad)
        self.v_keywords = tk.StringVar(value=self.cfg["skip_keywords"])
        ttk.Entry(k, textvariable=self.v_keywords).pack(fill="x")
        ttk.Label(k, text="Ví dụ: facebook, youtube, messenger, zalo", foreground="gray").pack(anchor="w")

        # Quy tắc CapCut
        cc = ttk.LabelFrame(root, text="Quy tắc riêng: CapCut", padding=8)
        cc.pack(fill="x", **pad)
        self.v_cc_on = tk.BooleanVar(value=self.cfg["cc_enabled"])
        self.v_cc_app = tk.StringVar(value=self.cfg["cc_app"])
        self.v_cc_min = tk.DoubleVar(value=self.cfg["cc_play_min"])
        self.v_cc_max = tk.DoubleVar(value=self.cfg["cc_play_max"])
        self.v_cc_rep = tk.IntVar(value=self.cfg["cc_repeats"])
        self.v_cc_load = tk.DoubleVar(value=self.cfg["cc_load_wait"])
        self.cc_home = self.cfg["cc_home"]
        self.cc_projects = list(self.cfg["cc_projects"])
        self.v_cc_back = tk.DoubleVar(value=self.cfg["cc_back_chance"])
        self.v_cc_backs = tk.DoubleVar(value=self.cfg["cc_back_secs"])
        self.v_cc_close = tk.StringVar(value=self.cfg["cc_close_key"])
        self.v_cc_order = tk.StringVar(value=self.cfg["cc_order"])
        self.v_cc_after = tk.StringVar(
            value=CC_AFTER.get(self.cfg["cc_after"], CC_AFTER["Luân phiên"]))

        def row(parent):
            f = ttk.Frame(parent)
            f.pack(fill="x", pady=2)
            return f

        def text(parent, t):
            ttk.Label(parent, text=t).pack(side="left")

        def spin(parent, var, lo, hi):
            ttk.Spinbox(parent, textvariable=var, from_=lo, to=hi, width=5).pack(side="left", padx=3)

        ttk.Checkbutton(cc, text="Bật quy tắc này", variable=self.v_cc_on).pack(anchor="w")
        f = row(cc)
        text(f, "1. Mỗi lượt: phát video")
        spin(f, self.v_cc_min, 1, 3600)
        text(f, "đến")
        spin(f, self.v_cc_max, 1, 3600)
        text(f, "giây, lặp")
        spin(f, self.v_cc_rep, 1, 100)
        text(f, "lần")
        f = row(cc)
        text(f, "2. Xong lượt thì:")
        ttk.Combobox(f, textvariable=self.v_cc_after, state="readonly", width=36,
                     values=list(CC_AFTER.values())).pack(side="left", padx=4)
        self.v_cc_pick = tk.StringVar(value="manual" if self.cfg["cc_pick"] == "manual" else "auto")
        f = row(cc)
        text(f, "3. Chọn project:")
        ttk.Radiobutton(f, text="Ngẫu nhiên, có sẵn trong CapCut", value="auto",
                        variable=self.v_cc_pick, command=self.cc_show_pick).pack(side="left", padx=4)
        ttk.Radiobutton(f, text="Tự ghi vị trí", value="manual",
                        variable=self.v_cc_pick, command=self.cc_show_pick).pack(side="left")
        holder = ttk.Frame(cc)
        holder.pack(fill="x")
        ttk.Frame(holder, height=1).pack()      # giữ khung co lại khi ẩn phần ghi tay
        self.cc_manual = man = ttk.Frame(holder)
        f = row(man)
        ttk.Button(f, text="+ Thêm project",
                   command=lambda: self.record_point("project")).pack(side="left")
        ttk.Button(f, text="Xoá hết", command=self.cc_clear).pack(side="left", padx=4)
        ttk.Label(man, foreground="gray", wraplength=540,
                  text="Mở màn hình danh sách project của CapCut, bấm “+ Thêm project” rồi đưa chuột "
                       "lên ô project và giữ yên 3 giây. Làm lại cho từng project (nên có từ 2)."
                  ).pack(anchor="w")
        self.cc_info = ttk.Label(cc, wraplength=540)
        self.cc_info.pack(anchor="w", pady=2)

        # Phần ít dùng: ẩn sẵn, bấm mới hiện
        self.cc_adv_btn = ttk.Button(cc, text="▸ Nâng cao", command=self.cc_toggle_adv)
        self.cc_adv_btn.pack(anchor="w", pady=(4, 0))
        self.cc_adv = adv = ttk.Frame(cc)
        f = row(adv)
        text(f, "Tên ứng dụng:")
        ttk.Entry(f, textvariable=self.v_cc_app, width=12).pack(side="left", padx=4)
        text(f, "Thứ tự (khi tự ghi):")
        ttk.Combobox(f, textvariable=self.v_cc_order, state="readonly", width=11,
                     values=["Tuần tự", "Ngẫu nhiên"]).pack(side="left", padx=4)
        f = row(adv)
        text(f, "Chờ project mở:")
        spin(f, self.v_cc_load, 1, 120)
        text(f, "giây")
        f = row(adv)
        text(f, "Tua ngược trước khi phát:")
        spin(f, self.v_cc_back, 0, 100)
        text(f, "% số lần, khoảng")
        spin(f, self.v_cc_backs, 1, 60)
        text(f, "giây")
        f = row(adv)
        text(f, "Cách đóng project: phím")
        ttk.Entry(f, textvariable=self.v_cc_close, width=10).pack(side="left", padx=4)
        text(f, "hoặc")
        ttk.Button(f, text="Ghi nút về trang chủ",
                   command=lambda: self.record_point("home")).pack(side="left", padx=4)
        ttk.Label(adv, text="Để trống cả hai thì tự dùng Cmd+W.", foreground="gray").pack(anchor="w")
        self.cc_show_pick()

        # Log
        ttk.Label(root, text="Nhật ký:").pack(anchor="w", padx=8)
        self.logbox = tk.Text(root, height=8, state="disabled", font=("Menlo", 11))
        self.logbox.pack(fill="both", expand=False, **pad)

    def cc_toggle_adv(self):
        if self.cc_adv.winfo_manager():
            self.cc_adv.pack_forget()
            self.cc_adv_btn.config(text="▸ Nâng cao")
        else:
            self.cc_adv.pack(fill="x")
            self.cc_adv_btn.config(text="▾ Nâng cao")

    def cc_show_pick(self):
        if self.v_cc_pick.get() == "manual":
            self.cc_manual.pack(fill="x")
        else:
            self.cc_manual.pack_forget()
        self.cc_update_info()

    def cc_update_info(self, extra=""):
        n = len(self.cc_projects)
        auto = self.v_cc_pick.get() == "auto"
        msg = ("App tự tìm các project ở màn hình chính CapCut, không cần ghi gì"
               if auto else f"Đã ghi {n} project")
        if auto:
            pass
        elif n == 0:
            msg += " → chưa đổi project được, sẽ chỉ sang app khác"
        elif n == 1:
            msg += " → cần thêm ít nhất 1 project nữa để đổi qua lại"
        if self.cc_home:
            msg += f" | Nút về trang chủ: ({self.cc_home[0]},{self.cc_home[1]})"
        self.cc_info.config(text=f"{msg} {extra}")

    def record_point(self, kind, left=3):
        if left > 0:
            self.cc_update_info(f"→ ghi sau {left}s… đưa chuột tới vị trí")
            self.after(1000, lambda: self.record_point(kind, left - 1))
            return
        x, y = pyautogui.position()
        if kind == "home":
            self.cc_home = [x, y]
        else:
            self.cc_projects.append([x, y])
        self.cc_update_info(f"→ đã ghi ({x},{y})")
        self.bell()

    def cc_clear(self):
        self.cc_home = None
        self.cc_projects = []
        self.cc_update_info()

    def scroll_target(self, e):
        """Canvas cần cuộn tại vị trí chuột: danh sách app, nhật ký (None) hoặc cả cửa sổ."""
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except Exception:
            w = None
        while w is not None:
            if w is self.logbox:
                return None
            if w is self.app_canvas:
                return self.app_canvas
            if w is self.main_canvas:
                break
            w = w.master
        return self.main_canvas

    def scroll_px(self, canvas, px):
        if canvas is None or px == 0:
            return
        # Không cuộn khi nội dung đã vừa khung
        first, last = canvas.yview()
        if first <= 0 and last >= 1:
            return
        canvas.yview_scroll(int(px), "units")   # 1 unit = 1 pixel

    # ---------------- Cập nhật từ GitHub ----------------
    def check_update(self):
        if not (APP_DIR / ".git").exists():
            messagebox.showinfo("Cập nhật", "Thư mục app không phải bản lấy từ GitHub (git clone),\n"
                                            "nên không tự cập nhật được.")
            return
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Cập nhật", "Hãy bấm Dừng trước khi cập nhật.")
            return
        self.btn_update.config(state="disabled", text="Đang kiểm tra…")
        threading.Thread(target=self._do_update, daemon=True).start()

    def _do_update(self):
        try:
            env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
            r = subprocess.run(["git", "-C", str(APP_DIR), "pull", "--ff-only"],
                               capture_output=True, text=True, timeout=60, env=env,
                               stdin=subprocess.DEVNULL)
            out = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0
            updated = ok and "Already up to date" not in out and "Đã cập nhật" not in out
            if updated:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r",
                                str(APP_DIR / "requirements.txt")],
                               capture_output=True, timeout=300)
        except Exception as e:
            ok, updated, out = False, False, str(e)
        self.after(0, self._update_done, ok, updated, out)

    def _update_done(self, ok, updated, out):
        self.btn_update.config(state="normal", text="⟳ Cập nhật")
        if not ok:
            low = out.lower()
            if ("could not read username" in low or "authentication" in low
                    or "terminal prompts disabled" in low or "403" in low):
                messagebox.showinfo(
                    "Cập nhật",
                    "GitHub từ chối truy cập khi tải bản mới.\n\n"
                    "Cách cập nhật: mở GitHub Desktop → Fetch origin → Pull origin,\n"
                    "rồi đóng và mở lại Mouse Mover.")
            elif "could not resolve host" in low or "unable to access" in low:
                messagebox.showerror("Cập nhật", "Không kết nối được GitHub. Kiểm tra mạng rồi thử lại.")
            else:
                messagebox.showerror("Cập nhật", f"Không cập nhật được:\n\n{out[-500:]}")
        elif not updated:
            messagebox.showinfo("Cập nhật", f"Bạn đang dùng bản mới nhất (v{VERSION}).")
        elif messagebox.askyesno("Cập nhật", "Đã tải bản mới. Khởi động lại app ngay?"):
            cfg = self.collect()
            if cfg:
                self.cfg = cfg
                self.save_cfg()
            os.execv(sys.executable, [sys.executable, str(APP_DIR / "mouse_mover_app.py")])

    def on_wheel(self, e):
        """Con lăn chuột (và touchpad trên Tk 8.6)."""
        d = e.delta
        if abs(d) >= 120:          # Tk 9 / chuột thường: bội số của 120
            px = -d / 120 * 40
        else:                      # Tk 8.6 trên macOS: số dòng nhỏ, có thể mịn
            px = -d * 12
        self.scroll_px(self.scroll_target(e), px)
        return "break"

    def on_touchpad(self, e):
        """Touchpad 2 ngón trên Tk 9: delta tính bằng pixel."""
        try:
            dx, dy = self.tk.splitlist(self.tk.call("tk::PreciseScrollDeltas", e.delta))
            dy = float(dy)
        except Exception:
            return "break"
        self.scroll_px(self.scroll_target(e), -dy)
        return "break"

    def refresh_apps(self):
        selected = set(self.selected_apps()) if self.app_vars else set(self.cfg["blocked_apps"])
        try:
            apps = running_apps()
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không lấy được danh sách ứng dụng.\n"
                                        f"Hãy cấp quyền Automation/Accessibility.\n\n{e}")
            apps = []
        # giữ lại các app đã tick kể cả khi tạm thời không chạy
        apps = sorted((set(apps) | selected) - NEVER_APPS, key=str.lower)
        for w in self.app_frame.winfo_children():
            w.destroy()
        self.app_vars = {}
        for name in apps:
            v = tk.BooleanVar(value=name in selected)
            ttk.Checkbutton(self.app_frame, text=name, variable=v,
                            command=self.on_apps_changed).pack(anchor="w", pady=1)
            self.app_vars[name] = v
        self.on_apps_changed()

    def set_all(self, value):
        for v in self.app_vars.values():
            v.set(value)
        self.on_apps_changed()

    def selected_apps(self):
        return [n for n, v in self.app_vars.items() if v.get()]

    def on_apps_changed(self):
        """Cập nhật gợi ý, và áp dụng ngay cho lần chạy hiện tại (không cần Dừng/Bắt đầu lại)."""
        sel = self.selected_apps()
        self.mode_hint.config(text=f"Sẽ KHÔNG chuyển qua {len(sel)} app đã tick" if sel
                              else "Chưa tick app nào → chuyển qua mọi app đang mở")
        if self.worker and self.worker.is_alive():
            self.worker.cfg["blocked_apps"] = sel

    def log(self, msg):
        line = f"[{datetime.now():%H:%M:%S}] {msg}\n"
        self.after(0, self._append_log, line)

    def _append_log(self, line):
        self.logbox.config(state="normal")
        self.logbox.insert("end", line)
        if int(self.logbox.index("end-1c").split(".")[0]) > 300:
            self.logbox.delete("1.0", "50.0")
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def collect(self):
        try:
            cfg = {
                "interval": float(self.v_interval.get()),
                "jitter": float(self.v_jitter.get()),
                "duration": float(self.v_duration.get()),
                "offset": int(self.v_offset.get()),
                "move_mouse": self.v_move.get(),
                "mouse_mode": self.v_mouse_mode.get(),
                "switch_app": self.v_sw_app.get(),
                "app_every": max(1, int(self.v_app_every.get())),
                "app_order": self.v_order.get(),
                "open_on_start": self.v_open_start.get(),
                "no_desktop": self.v_no_desktop.get(),
                "skip_keywords": self.v_keywords.get(),
                "switch_window": self.v_sw_win.get(),
                "window_every": max(1, int(self.v_win_every.get())),
                "switch_tab": self.v_sw_tab.get(),
                "tab_every": max(1, int(self.v_tab_every.get())),
                "scroll": self.v_scroll.get(),
                "run_mode": self.v_run_mode.get(),
                "cc_enabled": self.v_cc_on.get(),
                "cc_app": self.v_cc_app.get().strip() or "CapCut",
                "cc_play_min": float(self.v_cc_min.get()),
                "cc_play_max": float(self.v_cc_max.get()),
                "cc_repeats": max(1, int(self.v_cc_rep.get())),
                "cc_load_wait": float(self.v_cc_load.get()),
                "cc_home": self.cc_home,
                "cc_projects": self.cc_projects,
                "scroll_every": max(1, int(self.v_scroll_every.get())),
                "scroll_max": max(1, int(self.v_scroll_max.get())),
                "blocked_apps": self.selected_apps(),
                "cc_back_chance": min(100.0, max(0.0, float(self.v_cc_back.get()))),
                "cc_back_secs": max(1.0, float(self.v_cc_backs.get())),
                "cc_close_key": self.v_cc_close.get().strip(),
                "cc_order": self.v_cc_order.get(),
                "cc_pick": self.v_cc_pick.get(),
                "cc_after": next((k for k, v in CC_AFTER.items() if v == self.v_cc_after.get()),
                                 "Luân phiên"),
            }
        except (tk.TclError, ValueError):
            messagebox.showerror("Lỗi", "Giá trị nhập không hợp lệ.")
            return None
        if cfg["interval"] <= 0:
            messagebox.showerror("Lỗi", "Khoảng thời gian phải > 0.")
            return None
        return cfg

    def toggle(self):
        if self.worker and self.worker.is_alive():
            self.worker.stop()
            return
        cfg = self.collect()
        if not cfg:
            return
        self.cfg = cfg
        self.save_cfg()
        self.worker = Worker(cfg, self.log)
        self.worker.start()

    def poll_worker(self):
        running = bool(self.worker and self.worker.is_alive())
        self.btn.config(text="■ Dừng" if running else "▶ Bắt đầu")
        self.status.config(text="Đang chạy" if running else "Đang dừng",
                           foreground="green" if running else "gray")
        self.after(500, self.poll_worker)

    def on_close(self):
        cfg = self.collect()
        if cfg:
            self.cfg = cfg
            self.save_cfg()
        if self.worker:
            self.worker.stop()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
