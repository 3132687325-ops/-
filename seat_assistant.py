import base64
import datetime as dt
import hashlib
import json
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
import sys

import requests
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
SETTINGS = APP_DIR / "settings.json"

LOGIN_PAGE = "https://passport2.chaoxing.com/mlogin?loginType=1&newversion=true&fid="
LOGIN_URL = "https://passport2.chaoxing.com/fanyalogin"
SEAT_PAGE = "https://office.chaoxing.com/front/third/apps/seat/code?id={}&seatNum={}"
SUBMIT_URL = "https://office.chaoxing.com/data/apps/seat/submit"


def aes_encrypt(data: str) -> str:
    key = b"u2oh6Vu^HWe4_AES"
    iv = b"u2oh6Vu^HWe4_AES"
    padder = padding.PKCS7(128).padder()
    padded = padder.update(data.encode("utf-8")) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    enc = cipher.encryptor()
    return base64.b64encode(enc.update(padded) + enc.finalize()).decode("utf-8")


def verify_param(params: dict, algorithm_value: str) -> str:
    parts = [f"[{k}={params[k]}]" for k in sorted(params)]
    parts.append(f"[{algorithm_value}]")
    return hashlib.md5("".join(parts).encode("utf-8")).hexdigest()


class SeatClient:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128 Safari/537.36",
            "X-Requested-With": "XMLHttpRequest",
        })

    def login(self, username: str, password: str):
        self.s.get(LOGIN_PAGE, timeout=10)
        params = {
            "fid": -1,
            "uname": aes_encrypt(username),
            "password": aes_encrypt(password),
            "refer": "http%3A%2F%2Foffice.chaoxing.com%2F",
            "t": True,
        }
        r = self.s.post(LOGIN_URL, params=params, timeout=10)
        obj = r.json()
        if not obj.get("status"):
            raise RuntimeError(obj.get("msg2") or obj.get("msg") or "登录失败")
        return True

    def _page_token(self, roomid: str, seatid: str):
        import re
        r = self.s.get(SEAT_PAGE.format(roomid, seatid), timeout=10)
        html = r.text
        token_m = re.findall(r'id="submit_enc"\s+value="(.*?)"', html)
        values = re.findall(r'value="(.*?)"', html)
        if not token_m:
            raise RuntimeError("未取得预约 token。可能是页面改版、登录失效或出现验证码。")
        return token_m[0], (values[0] if values else "")

    def reserve(self, roomid: str, seatid: str, start: str, end: str, day: str):
        token, algorithm_value = self._page_token(roomid, seatid)
        params = {
            "roomId": roomid,
            "startTime": start,
            "endTime": end,
            "day": day,
            "seatNum": seatid,
            "captcha": "",
            "token": token,
            "type": "1",
            "verifyData": "1",
        }
        params["enc"] = verify_param(params, algorithm_value)
        r = self.s.post(SUBMIT_URL, params=params, timeout=10)
        try:
            return r.json()
        except Exception:
            raise RuntimeError("服务器返回了无法识别的内容。")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("学习通图书馆预约助手")
        self.geometry("650x590")
        self.resizable(False, False)
        self.stop_flag = threading.Event()
        self._build()
        self._load()

    def _build(self):
        pad = {"padx": 12, "pady": 7}
        ttk.Label(self, text="学习通图书馆预约助手", font=("Microsoft YaHei UI", 18, "bold")).pack(pady=(18, 5))
        ttk.Label(self, text="本地运行｜不保存密码｜不处理/绕过验证码").pack()

        form = ttk.Frame(self)
        form.pack(fill="x", padx=25, pady=12)

        self.vars = {
            "username": tk.StringVar(),
            "password": tk.StringVar(),
            "roomid": tk.StringVar(),
            "seatid": tk.StringVar(),
            "start": tk.StringVar(value="08:00"),
            "end": tk.StringVar(value="22:00"),
            "date": tk.StringVar(value=(dt.date.today()+dt.timedelta(days=1)).isoformat()),
            "trigger": tk.StringVar(value="07:00:00"),
        }

        rows = [
            ("学习通账号", "username", False, "手机号/账号"),
            ("学习通密码", "password", True, "仅本次运行使用"),
            ("roomid", "roomid", False, "例如 5483"),
            ("seatid", "seatid", False, "例如 006"),
            ("使用开始时间", "start", False, "08:00"),
            ("使用结束时间", "end", False, "22:00"),
            ("预约日期", "date", False, "YYYY-MM-DD"),
            ("开放预约时间", "trigger", False, "例如 07:00:00"),
        ]
        for i, (label, key, secret, hint) in enumerate(rows):
            ttk.Label(form, text=label, width=16).grid(row=i, column=0, sticky="e", **pad)
            e = ttk.Entry(form, textvariable=self.vars[key], width=32, show="*" if secret else "")
            e.grid(row=i, column=1, sticky="w", **pad)
            ttk.Label(form, text=hint).grid(row=i, column=2, sticky="w", padx=4)

        btns = ttk.Frame(self)
        btns.pack(pady=4)
        ttk.Button(btns, text="保存非敏感设置", command=self.save).grid(row=0, column=0, padx=6)
        ttk.Button(btns, text="测试登录", command=self.test_login).grid(row=0, column=1, padx=6)
        ttk.Button(btns, text="立即预约一次", command=self.reserve_now).grid(row=0, column=2, padx=6)
        ttk.Button(btns, text="到点预约", command=self.schedule).grid(row=0, column=3, padx=6)
        ttk.Button(btns, text="停止等待", command=self.stop).grid(row=0, column=4, padx=6)

        ttk.Label(self, text="运行日志").pack(anchor="w", padx=25, pady=(12, 2))
        self.logbox = tk.Text(self, width=78, height=10, state="disabled")
        self.logbox.pack(padx=25, pady=(0, 10))

        ttk.Label(
            self,
            text="说明：到点后最多尝试 3 次，每次间隔 1 秒；若学校要求行为验证码，请回学习通手动完成。",
            wraplength=590,
        ).pack(padx=25, pady=(0, 12))

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        def ui():
            self.logbox.configure(state="normal")
            self.logbox.insert("end", f"[{stamp}] {msg}\n")
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        self.after(0, ui)

    def _load(self):
        if SETTINGS.exists():
            try:
                data = json.loads(SETTINGS.read_text(encoding="utf-8"))
                for k, v in data.items():
                    if k in self.vars and k != "password":
                        self.vars[k].set(v)
            except Exception:
                pass

    def save(self):
        data = {k: v.get().strip() for k, v in self.vars.items() if k != "password"}
        try:
            SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            self.log("已保存设置。密码不会写入文件。")
        except Exception as e:
            self.log(f"保存失败：{e}")

    def values(self):
        v = {k: x.get().strip() for k, x in self.vars.items()}
        needed = ["username","password","roomid","seatid","start","end","date"]
        if any(not v[x] for x in needed):
            raise ValueError("账号、密码、roomid、seatid、时间和日期都要填写。")
        if v["seatid"].isdigit():
            v["seatid"] = v["seatid"].zfill(3)
        dt.date.fromisoformat(v["date"])
        dt.datetime.strptime(v["start"], "%H:%M")
        dt.datetime.strptime(v["end"], "%H:%M")
        dt.datetime.strptime(v["trigger"], "%H:%M:%S")
        return v

    def test_login(self):
        def work():
            try:
                v = self.values()
                self.log("正在测试登录……")
                SeatClient().login(v["username"], v["password"])
                self.log("登录成功。")
            except Exception as e:
                self.log(f"登录失败：{e}")
        threading.Thread(target=work, daemon=True).start()

    def _do_reserve(self, tries=1):
        v = self.values()
        c = SeatClient()
        self.log("正在登录……")
        c.login(v["username"], v["password"])
        self.log("登录成功，准备提交预约。")
        last = None
        for i in range(tries):
            if self.stop_flag.is_set():
                self.log("已停止。")
                return
            try:
                obj = c.reserve(v["roomid"], v["seatid"], v["start"], v["end"], v["date"])
                last = obj
                self.log(f"第 {i+1} 次返回：{obj}")
                if obj.get("success") is True:
                    self.log("预约成功。")
                    return
                text = json.dumps(obj, ensure_ascii=False)
                if "验证码" in text or "captcha" in text.lower() or "验证" in text:
                    self.log("检测到验证要求，程序停止自动提交。请在学习通中手动处理。")
                    return
            except Exception as e:
                self.log(f"第 {i+1} 次失败：{e}")
                if "验证码" in str(e) or "token" in str(e):
                    return
            if i < tries - 1:
                time.sleep(1)
        self.log(f"本轮结束。最后返回：{last}")

    def reserve_now(self):
        self.stop_flag.clear()
        threading.Thread(target=lambda: self._safe_run(1), daemon=True).start()

    def _safe_run(self, tries):
        try:
            self._do_reserve(tries)
        except Exception as e:
            self.log(f"错误：{e}")

    def schedule(self):
        try:
            v = self.values()
            target = dt.datetime.combine(dt.date.today(), dt.datetime.strptime(v["trigger"], "%H:%M:%S").time())
            if target <= dt.datetime.now():
                target += dt.timedelta(days=1)
        except Exception as e:
            messagebox.showerror("配置错误", str(e))
            return

        self.stop_flag.clear()
        self.log(f"已开始等待，目标时间：{target.strftime('%Y-%m-%d %H:%M:%S')}。电脑需保持开机联网。")

        def work():
            while not self.stop_flag.is_set():
                remain = (target - dt.datetime.now()).total_seconds()
                if remain <= 0:
                    self.log("到点，开始提交预约。")
                    self._safe_run(3)
                    return
                time.sleep(min(0.5, max(0.05, remain)))
        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        self.stop_flag.set()
        self.log("已请求停止等待。")


if __name__ == "__main__":
    App().mainloop()
