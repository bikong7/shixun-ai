"""Windows launcher and per-user protected configuration."""

import json
import os
import queue
import socket
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

import httpx
import pywintypes
import uvicorn
import win32crypt

FROZEN = getattr(sys, "frozen", False)
HOME = Path(sys.executable if FROZEN else __file__).resolve().parent
DATA = Path(os.getenv("PUBLISHER_DATA", HOME / "data")).resolve()
os.environ["PUBLISHER_DATA"] = str(DATA)
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
SETTINGS = DATA / "local.dat"
fields = [
    ("LLM_BASE_URL", "模型接口根地址（含 /v1）"),
    ("LLM_MODEL", "默认模型名"),
    ("LLM_MODELS", "其他模型名（英文逗号分隔）"),
    ("LLM_API_KEY", "模型 API Key"),
    ("WX_APP_ID", "公众号 AppID"),
    ("WX_APP_SECRET", "公众号 AppSecret"),
    ("WX2_APP_ID", "备用公众号 AppID"),
    ("WX2_APP_SECRET", "备用公众号 AppSecret"),
    ("PUBLISHER_PASSWORD", "访问密码（局域网至少 12 位）"),
]


def encrypt_settings(config):
    protected = win32crypt.CryptProtectData(json.dumps(config).encode(), "Shixun", None, None, None, 1)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_bytes(protected)
    tmp.replace(SETTINGS)


def load_settings():
    if not SETTINGS.exists():
        return {}
    return json.loads(win32crypt.CryptUnprotectData(SETTINGS.read_bytes(), None, None, None, 1)[1])


model_changes = queue.SimpleQueue()


def save_models(values):
    current = load_settings()
    current.update(values)
    encrypt_settings(current)
    model_changes.put(values)


def serve(host, port):
    from publisher.main import app

    app.state.save_models = save_models
    uvicorn.run(
        app,
        host=host,
        port=port,
        access_log=False,
        log_config=None,
        log_level="error",
        proxy_headers=False,
        ws="none",
        loop="asyncio",
        http="h11",
        lifespan="on",
    )


def ip():
    try:
        import ipaddress

        return next(
            v
            for v in socket.gethostbyname_ex(socket.gethostname())[2]
            if ipaddress.ip_address(v).is_private and not v.startswith(("127.", "169.254."))
        )
    except (StopIteration, OSError):
        return "电脑的局域网 IPv4"


def launch():
    root = tk.Tk()
    root.withdraw()
    root.title("拾讯 AI  ·  Windows 控制台")
    root.minsize(590, 535)
    root.option_add("*Font", ("Microsoft YaHei UI", 10))
    if (HOME / "Shixun.ico").exists():
        root.iconbitmap(str(HOME / "Shixun.ico"))
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        config = load_settings()
    except OSError:
        messagebox.showerror("无法读写配置", "请完整解压到可写文件夹，确保目录未被占用。")
        return
    except (pywintypes.error, ValueError):
        if not messagebox.askyesno(
            "配置无法解密",
            "原配置由其他 Windows 账户加密或已经损坏。是否使用空白配置启动？保存新配置时会替换原配置。",
        ):
            return
        config = {}
    for k, _ in fields:
        if k in config:
            os.environ[k] = config[k]
    lan = bool(config.get("lan") and len(config.get("PUBLISHER_PASSWORD", "")) >= 12)
    port = int(config.get("port", 8765))
    base = f"http://127.0.0.1:{port}"
    # One instance per data directory even if the port was changed.
    import msvcrt

    handle = (DATA / "running.lock").open("a+b")
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        messagebox.showinfo("拾讯已在运行", "请从任务栏打开已运行的控制台。")
        return
    style = ttk.Style()
    style.theme_use("clam")
    style.configure(".", font=("Microsoft YaHei UI", 10), background="#f6f8f9", foreground="#183b39")
    style.configure("TNotebook.Tab", padding=(16, 7))
    style.configure("TButton", padding=(10, 6))
    style.configure("Go.TButton", background="#087d69", foreground="white", padding=(18, 10))
    style.map("Go.TButton", background=[("active", "#085c50")])
    root.configure(bg="#f6f8f9")
    book = ttk.Notebook(root)
    book.pack(fill="both", expand=True, padx=18, pady=16)
    home = ttk.Frame(book, padding=22)
    settings = ttk.Frame(book, padding=14)
    book.add(home, text="运行状态")
    book.add(settings, text="连接设置")
    ttk.Label(home, text="拾讯 AI", font=("Microsoft YaHei UI", 22, "bold"), foreground="#087d69").pack(
        anchor="w"
    )
    status = tk.StringVar(value="正在启动工作台…")
    ttk.Label(home, textvariable=status, wraplength=470).pack(anchor="w", pady=(10, 16))
    open_btn = ttk.Button(
        home,
        text="在浏览器中打开",
        style="Go.TButton",
        command=lambda: webbrowser.open(base),
        state="disabled",
    )
    open_btn.pack(anchor="w")
    address = tk.StringVar(value=base + ("   ·   http://" + ip() + ":" + str(port) if lan else ""))
    ttk.Entry(home, textvariable=address, state="readonly").pack(fill="x", pady=(22, 8))
    ttk.Label(
        home,
        text="访问用户为 editor，密码在「连接设置」中填写。"
        if os.getenv("PUBLISHER_PASSWORD")
        else "当前仅允许本机访问。可在连接设置中开启局域网模式。",
        wraplength=460,
    ).pack(anchor="w")
    ttk.Separator(home).pack(fill="x", pady=18)
    ttk.Label(
        home,
        text="在工作台点击「配置大模型」，即可获取模型列表，保存后立即生效。\n公众号和局域网设置在「连接设置」中修改，需重启。\n保持本窗口运行才能执行定时任务。退出前请先保存正在编辑的稿件。",
        wraplength=470,
        justify="left",
    ).pack(anchor="w")
    actions = ttk.Frame(home)
    actions.pack(fill="x", pady=22)
    ttk.Button(actions, text="打开数据目录", command=lambda: os.startfile(DATA)).pack(side="left")
    ttk.Button(actions, text="配置大模型", command=lambda: webbrowser.open(base + "?setup=model")).pack(
        side="left", padx=8
    )
    ttk.Button(actions, text="配置公众号", command=lambda: book.select(1)).pack(side="left")
    entries = {}
    settings.columnconfigure(1, weight=1)
    for i, (k, title) in enumerate(fields + [("port", "服务端口")]):
        ttk.Label(settings, text=title).grid(row=i, column=0, sticky="w", pady=4, padx=(0, 15))
        entries[k] = tk.StringVar(value=str(config.get(k, port if k == "port" else "")))
        hidden = k.endswith(("KEY", "SECRET", "PASSWORD"))
        ttk.Entry(settings, textvariable=entries[k], show="*" if hidden else "", width=34).grid(
            row=i, column=1, sticky="ew", pady=4
        )
    public = tk.BooleanVar(value=lan)
    ttk.Checkbutton(settings, text="允许受信局域网访问（HTTP 明文，勿暴露到公网）", variable=public).grid(
        row=10, columnspan=2, sticky="w", pady=6
    )

    def update_fields():
        while not model_changes.empty():
            for key, value in model_changes.get().items():
                entries[key].set(value)

    def refresh():
        update_fields()
        root.after(500, refresh)

    refresh()

    def save():
        from publisher.model_setup import lock

        with lock:
            update_fields()
            save_config()

    def save_config():
        obj = {k: v.get().strip() for k, v in entries.items()}
        if not obj["port"].isascii() or not obj["port"].isdigit() or not 1024 <= int(obj["port"]) <= 65535:
            return messagebox.showwarning("端口错误", "请设置 1024 到 65535 之间的端口")
        password = obj["PUBLISHER_PASSWORD"]
        if (public.get() and len(password) < 12) or (password and not password.isascii()):
            return messagebox.showwarning(
                "密码要求", "局域网模式请设置至少 12 位英文、符号或数字组成的密码"
            )
        if obj["LLM_BASE_URL"]:
            from fastapi import HTTPException

            from publisher.model_setup import endpoint

            try:
                obj["LLM_BASE_URL"] = endpoint(obj["LLM_BASE_URL"])
            except HTTPException as exc:
                return messagebox.showwarning("地址错误", exc.detail)
        obj["lan"] = public.get()
        try:
            encrypt_settings(obj)
        except (OSError, pywintypes.error):
            return messagebox.showerror("写入失败", "请确认 data 目录可以写入")
        messagebox.showinfo("设置已保存", "请关闭本控制台并重新启动程序使设置生效。")

    ttk.Button(settings, text="加密保存，重启后生效", command=save, style="Go.TButton").grid(
        row=11, columnspan=2, sticky="ew", pady=7
    )
    root.deiconify()
    root.update_idletasks()

    def close():
        if messagebox.askyesno(
            "退出拾讯", "定时任务将暂停。请确认已保存稿件且没有正在同步的微信草稿。确定退出吗？"
        ):
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    th = threading.Thread(target=serve, args=("0.0.0.0" if lan else "127.0.0.1", port), daemon=True)
    th.start()

    def poll():
        if not th.is_alive():
            status.set("工作台启动失败，请检查端口是否被占用，修改端口后重启。")
            open_btn.config(state="disabled")
            return
        try:
            with httpx.Client(trust_env=False, timeout=0.45) as client:
                r = client.get(base + "/api/health")
            if r.status_code in (200, 401):
                status.set("工作台已就绪 · " + ("局域网已开启" if lan else "仅本机访问"))
                open_btn.config(state="normal")
                if "--self-test" in sys.argv:
                    (DATA / "ready.txt").write_text("ready")
                    root.after(500, root.destroy)
                elif "--no-browser" not in sys.argv:
                    webbrowser.open(base)
                return
        except httpx.HTTPError:
            pass
        root.after(500, poll)

    root.after(600, poll)
    root.mainloop()
    handle.close()


if __name__ == "__main__":
    if "--headless" in sys.argv:
        config = load_settings()
        for name, _ in fields:
            if name in config:
                os.environ[name] = config[name]
        serve("127.0.0.1", int(sys.argv[-1]))
    else:
        launch()
