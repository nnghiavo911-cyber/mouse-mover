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

VERSION = "1.3.1"
APP_DIR = Path(__file__).resolve().parent
CONFIG = Path.home() / ".mouse_mover.json"
DEFAULTS = {
    "interval": 60, "jitter": 15, "offset": 150, "duration": 0,
    "move_mouse": True, "mouse_mode": "Trong cửa sổ app đang bật",
    "switch_app": False, "app_every": 3, "app_order": "Ngẫu nhiên",
    "app_mode": "Chỉ các app đã chọn",
    "skip_keywords": "",
    "switch_window": False, "window_every": 4,
    "switch_tab": False, "tab_every": 2,
    "scroll": False, "scroll_every": 1, "scroll_max": 5,
    "run_mode": "Theo chu kỳ",
    # Quy tắc riêng cho CapCut
    "cc_enabled": False, "cc_app": "CapCut",
    "cc_play_min": 8, "cc_play_max": 25, "cc_repeats": 3, "cc_load_wait": 6,
    "cc_home": None, "cc_projects": [],
    "allowed_apps": [],
}


# ---------------- macOS helpers ----------------
def osa(script):
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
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


def activate_app(name):
    safe = name.replace('"', '\\"')
    osa(f'tell application "System Events" to set frontmost of process "{safe}" to true')


# ---------------- Worker ----------------
class Worker(threading.Thread):
    def __init__(self, cfg, log):
        super().__init__(daemon=True)
        self.cfg, self.log = cfg, log
        self.stop_event = threading.Event()
        self.rr_index = 0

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
                left, right = max(wx + 20, 5), min(wx + ww - 20, sw - 5)
                top, bottom = max(wy + 40, 5), min(wy + wh - 20, sh - 5)
                if right > left and bottom > top:
                    nx, ny = random.randint(left, right), random.randint(top, bottom)
                    where = " (trong cửa sổ)"
                else:
                    raise ValueError("cửa sổ nằm ngoài màn hình")
            except Exception as e:
                msg = str(e).split(":")[-1].strip()[:60]
                self.log(f"Không lấy được cửa sổ ({msg}) → di chuyển trong vùng giữa màn hình")
                nx = random.randint(100, max(101, sw - 100))
                ny = random.randint(100, max(101, sh - 100))
        else:
            nx = ny = None
        if nx is None:
            off = self.cfg["offset"]
            nx = min(max(x + random.randint(-off, off), 20), sw - 20)
            ny = min(max(y + random.randint(-off, off), 20), sh - 20)
        pyautogui.moveTo(nx, ny, duration=random.uniform(0.3, 1.2),
                         tween=pyautogui.easeInOutQuad)
        self.log(f"Chuột ({x},{y}) → ({nx},{ny}){where}")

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

    def switch_app(self):
        selected = self.cfg["allowed_apps"]
        try:
            current = frontmost_app()
        except Exception:
            current = None
        if self.cfg["app_mode"] == "Mọi app, trừ app đã chọn":
            try:
                apps = [a for a in running_apps() if a not in selected and a != "Python"]
            except Exception as e:
                self.log(f"Không lấy được danh sách app: {e}")
                return
        else:
            try:
                running = set(running_apps())
                apps = [a for a in selected if a in running]   # chỉ app đang mở sẵn
            except Exception:
                apps = list(selected)
        if not apps:
            self.log("Không có ứng dụng nào để chuyển")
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
            self.log(f"Chuyển sang ứng dụng: {target}")
            if self.is_capcut(target):
                self.capcut_session()
                return
            self.avoid_blocked(("command", "`"), "cửa sổ")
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

    def capcut_session(self):
        c = self.cfg
        time.sleep(1.0)
        projects = c["cc_projects"]
        # 1) Mở project tiếp theo (nếu đã ghi vị trí)
        if projects:
            if c["cc_home"]:
                self.cc_click(c["cc_home"], "về màn hình project")
                if self.cc_wait(3):
                    return
            idx = getattr(self, "cc_index", -1) + 1
            self.cc_index = idx % len(projects)
            if not self.capcut_front():
                self.log("CapCut không còn ở phía trước → bỏ qua")
                return
            self.cc_click(projects[self.cc_index], f"project #{self.cc_index + 1}")
            if self.cc_wait(c["cc_load_wait"]):
                return
        # 2) Space phát một lúc rồi dừng, lặp lại
        for r in range(max(1, c["cc_repeats"])):
            if not self.capcut_front():
                self.log("CapCut không còn ở phía trước → ngừng bấm Space")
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
        pyautogui.hotkey("command", "`")
        self.log("Chuyển cửa sổ (Cmd+`)")
        self.avoid_blocked(("command", "`"), "cửa sổ")

    def switch_tab(self):
        pyautogui.hotkey("ctrl", "tab")
        self.log("Chuyển tab (Ctrl+Tab)")
        self.avoid_blocked(("ctrl", "tab"), "tab")

    def do_scroll(self, steps=None):
        """Cuộn lên/xuống vài lần nhỏ tại vị trí chuột, giống người đang đọc."""
        mx = max(1, self.cfg["scroll_max"])
        # Nghiêng về cuộn xuống (đọc tiếp), thỉnh thoảng cuộn ngược lên
        direction = -1 if random.random() < 0.7 else 1
        steps = steps or random.randint(1, 3)
        total = 0
        for _ in range(steps):
            amount = random.randint(1, mx) * direction
            pyautogui.scroll(amount)
            total += amount
            time.sleep(random.uniform(0.2, 0.8))
        self.log(f"Cuộn {'xuống' if direction < 0 else 'lên'} {abs(total)} nấc")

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
            self.do_scroll(steps=random.randint(1, 6))

    def run(self):
        c = self.cfg
        end_at = datetime.now() + timedelta(minutes=c["duration"]) if c["duration"] > 0 else None
        self.log("Bắt đầu sau 3 giây" + (f", tự dừng lúc {end_at:%H:%M}" if end_at else ""))
        if self.stop_event.wait(3):
            return
        count = 0
        try:
            while not self.stop_event.is_set():
                if end_at and datetime.now() >= end_at:
                    self.log("Hết thời gian đã đặt.")
                    break
                count += 1
                if c["run_mode"] == "Ngẫu nhiên":
                    self.random_step()
                    wait = max(1.0, c["interval"] + random.uniform(-c["jitter"], c["jitter"]))
                    if self.stop_event.wait(wait):
                        break
                    continue
                if c["switch_app"] and count % c["app_every"] == 0:
                    self.switch_app()
                    time.sleep(0.6)
                if c["switch_window"] and count % c["window_every"] == 0:
                    self.switch_window()
                    time.sleep(0.4)
                if c["switch_tab"] and count % c["tab_every"] == 0:
                    self.switch_tab()
                    time.sleep(0.4)
                if c["move_mouse"]:
                    self.move_mouse()
                if c["scroll"] and count % c["scroll_every"] == 0:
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

        # Ứng dụng
        a = ttk.LabelFrame(root, text="Danh sách ứng dụng (tick để chọn)", padding=8)
        a.pack(fill="both", expand=True, **pad)
        mode = ttk.Frame(a)
        mode.pack(fill="x", pady=(0, 6))
        ttk.Label(mode, text="Chế độ:").pack(side="left")
        self.v_app_mode = tk.StringVar(value=self.cfg["app_mode"])
        ttk.Combobox(mode, textvariable=self.v_app_mode, state="readonly", width=26,
                     values=["Chỉ các app đã chọn", "Mọi app, trừ app đã chọn"]
                     ).pack(side="left", padx=6)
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
        self.v_app_mode.trace_add("write", lambda *_: self.on_apps_changed())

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
        r0 = ttk.Frame(cc); r0.pack(fill="x")
        ttk.Checkbutton(r0, text="Bật: khi chuyển sang app có tên", variable=self.v_cc_on).pack(side="left")
        ttk.Entry(r0, textvariable=self.v_cc_app, width=12).pack(side="left", padx=4)
        r1 = ttk.Frame(cc); r1.pack(fill="x", pady=2)
        ttk.Label(r1, text="Space phát từ").pack(side="left")
        ttk.Spinbox(r1, textvariable=self.v_cc_min, from_=1, to=3600, width=5).pack(side="left", padx=3)
        ttk.Label(r1, text="đến").pack(side="left")
        ttk.Spinbox(r1, textvariable=self.v_cc_max, from_=1, to=3600, width=5).pack(side="left", padx=3)
        ttk.Label(r1, text="giây, lặp").pack(side="left")
        ttk.Spinbox(r1, textvariable=self.v_cc_rep, from_=1, to=100, width=4).pack(side="left", padx=3)
        ttk.Label(r1, text="lần rồi đổi project").pack(side="left")
        r2 = ttk.Frame(cc); r2.pack(fill="x", pady=2)
        ttk.Label(r2, text="Chờ project mở (giây):").pack(side="left")
        ttk.Spinbox(r2, textvariable=self.v_cc_load, from_=1, to=120, width=5).pack(side="left", padx=3)
        r3 = ttk.Frame(cc); r3.pack(fill="x", pady=(6, 2))
        ttk.Button(r3, text="Ghi nút về màn hình project",
                   command=lambda: self.record_point("home")).pack(side="left")
        ttk.Button(r3, text="+ Ghi vị trí 1 project",
                   command=lambda: self.record_point("project")).pack(side="left", padx=4)
        ttk.Button(r3, text="Xoá hết", command=self.cc_clear).pack(side="left")
        self.cc_info = ttk.Label(cc, foreground="gray", wraplength=540)
        self.cc_info.pack(anchor="w")
        ttk.Label(cc, foreground="gray", wraplength=540,
                  text="Cách ghi: bấm nút → trong 3 giây đưa chuột tới nút/ô project trong CapCut "
                       "và giữ yên. Không ghi project nào thì chỉ bấm Space trong project đang mở."
                  ).pack(anchor="w")
        self.cc_update_info()

        # Log
        ttk.Label(root, text="Nhật ký:").pack(anchor="w", padx=8)
        self.logbox = tk.Text(root, height=8, state="disabled", font=("Menlo", 11))
        self.logbox.pack(fill="both", expand=False, **pad)

    def cc_update_info(self, extra=""):
        home = f"({self.cc_home[0]},{self.cc_home[1]})" if self.cc_home else "chưa ghi"
        self.cc_info.config(text=f"Nút về màn hình project: {home} | "
                                 f"Số project đã ghi: {len(self.cc_projects)} {extra}")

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
                    "Repo đang để Private nên app chưa có quyền tự tải bản mới.\n\n"
                    "Cách cập nhật: mở GitHub Desktop → Fetch origin → Pull origin,\n"
                    "rồi đóng và mở lại Mouse Mover.\n\n"
                    "(Muốn nút này tự cập nhật được: cài GitHub CLI rồi chạy\n"
                    "  gh auth login\n"
                    "một lần trong Terminal.)")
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
        selected = set(self.selected_apps()) if self.app_vars else set(self.cfg["allowed_apps"])
        try:
            apps = running_apps()
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không lấy được danh sách ứng dụng.\n"
                                        f"Hãy cấp quyền Automation/Accessibility.\n\n{e}")
            apps = []
        # giữ lại các app đã tick kể cả khi tạm thời không chạy
        apps = sorted((set(apps) | selected) - {"Python"}, key=str.lower)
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
        if self.v_app_mode.get() == "Chỉ các app đã chọn":
            hint = f"Chỉ chuyển qua {len(sel)} app đã tick" if sel else "Chưa tick app nào"
        else:
            hint = f"Chuyển qua mọi app, TRỪ {len(sel)} app đã tick"
        self.mode_hint.config(text=hint)
        if self.worker and self.worker.is_alive():
            self.worker.cfg["allowed_apps"] = sel
            self.worker.cfg["app_mode"] = self.v_app_mode.get()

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
                "app_mode": self.v_app_mode.get(),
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
                "allowed_apps": self.selected_apps(),
            }
        except (tk.TclError, ValueError):
            messagebox.showerror("Lỗi", "Giá trị nhập không hợp lệ.")
            return None
        if cfg["interval"] <= 0:
            messagebox.showerror("Lỗi", "Khoảng thời gian phải > 0.")
            return None
        if (cfg["switch_app"] and not cfg["allowed_apps"]
                and cfg["app_mode"] == "Chỉ các app đã chọn"):
            messagebox.showwarning("Chưa chọn app", "Hãy chọn ít nhất 1 ứng dụng trong danh sách.")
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
