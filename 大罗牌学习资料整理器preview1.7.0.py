# -*- coding: utf-8 -*-
import os
import re
import sys
import csv
import json
import time
import shutil
import zipfile
import subprocess
import tkinter as tk
from collections import Counter, defaultdict
from tkinter import ttk, filedialog, messagebox, simpledialog
from tkinter import font as tkfont

APP_NAME = "文件夹分组归类"
APP_VERSION = "1.7.0"
APP_AUTHOR = "Couquet~瓩时"

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

BG = "#f4f6fb"
PANEL = "#ffffff"
SIDEBAR = "#1e2433"
SIDEBAR_FG = "#c9d3e6"
ACCENT = "#4f7cff"
ACCENT_DARK = "#3b63d9"
TEXT = "#1f2430"
MUTED = "#6b7385"
BORDER = "#e2e6ef"
SELECT_BG = "#e8efff"
SELECT_FG = "#1f2430"

FONT_PRIMARY = "DengXian"
FONT_FALLBACK = "等线"

STOPWORDS = set("""
的 了 和 与 及 在 是 我 你 他 它 我们 你们 他们 这 那 一个 一些 什么 怎么 如何
第 版 最终 最终版 修改 修改版 副本 拷贝 新建 文档 文件 未命名 无标题
final copy new document file draft v1 v2 v3
""".split())

LAYER_OPTIONS = [
    ("仅当前文件夹 (0)", 0),
    ("含 1 层子目录", 1),
    ("含 2 层子目录", 2),
    ("含 3 层子目录", 3),
    ("含所有子目录", 99),
]

TIME_OPTIONS = [
    ("全部时间", 0),
    ("近 7 天", 7),
    ("近 30 天", 30),
    ("近 365 天", 365),
]

SORT_OPTIONS = [
    ("按文件名", "name"),
    ("按大小", "size"),
    ("按修改时间", "mtime"),
]

TEXT_EXTS = {
    "txt", "md", "csv", "json", "xml", "yaml", "yml", "ini", "cfg", "conf",
    "py", "js", "ts", "jsx", "tsx", "html", "htm", "css", "java", "c", "cpp",
    "h", "hpp", "cs", "go", "rs", "log", "sql", "bat", "sh", "ps1", "tex",
}
MAX_CONTENT_BYTES = 10 * 1024 * 1024


def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            cfg.setdefault("roots", [])
            cfg.setdefault("custom_keywords", [])
            cfg.setdefault("manual_groups", {})
            cfg.setdefault("manual_assign", {})
            cfg.setdefault("manual_assign_rel", {})
            cfg.setdefault("renamed_groups", {})
            cfg.setdefault("first_run_ack", False)
            cfg.setdefault("favorites", [])
            cfg.setdefault("group_colors", {})
            return cfg
        except Exception:
            pass
    return {
        "roots": [],
        "custom_keywords": [],
        "manual_groups": {},
        "manual_assign": {},
        "manual_assign_rel": {},
        "renamed_groups": {},
        "first_run_ack": False,
        "favorites": [],
        "group_colors": {},
    }


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def open_path(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror("打开失败", f"无法打开：{path}\n{e}")


def human_size(n):
    try:
        n = float(n)
    except Exception:
        return "-"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} PB"


def pick_font():
    try:
        families = set(tkfont.families())
    except Exception:
        families = set()
    for name in (FONT_PRIMARY, FONT_FALLBACK):
        if name in families:
            return name
    return "Segoe UI"


def style_ttk(root, ui_font):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT, font=(ui_font, 12))
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=34, borderwidth=0, font=(ui_font, 12))
    style.map("Treeview", background=[("selected", SELECT_BG)], foreground=[("selected", SELECT_FG)])
    style.configure("Treeview.Heading", background="#eef1f7", foreground=TEXT,
                    relief="flat", font=(ui_font, 11, "bold"), padding=(10, 8))
    style.map("Treeview.Heading", background=[("active", "#e2e7f2")])
    style.configure("TScrollbar", background="#d7dce8", troughcolor=BG, borderwidth=0, arrowsize=0)


def extract_tokens(filename):
    base = os.path.splitext(filename)[0]
    tokens = []
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", base):
        if len(seg) <= 6:
            tokens.append(seg)
        else:
            for n in (2, 3, 4):
                for i in range(len(seg) - n + 1):
                    tokens.append(seg[i:i + n])
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_]{1,}", base):
        tokens.append(w.lower())
    out = []
    seen = set()
    for t in tokens:
        tl = t.lower()
        if tl in STOPWORDS or len(t) < 2:
            continue
        if tl not in seen:
            seen.add(tl)
            out.append(t)
    return out


def discover_keywords(files, min_count=1, max_keywords=16):
    counter = Counter()
    for f in files:
        for t in extract_tokens(os.path.basename(f)):
            counter[t] += 1
    cands = [(w, c) for w, c in counter.items() if c >= min_count]
    cands.sort(key=lambda x: (-x[1], -len(x[0])))
    result = []
    used = set()
    for w, c in cands:
        if any(w in u or u in w for u in used):
            continue
        result.append((w, c))
        used.add(w)
        if len(result) >= max_keywords:
            break
    return result


def read_file_text(path, cache):
    if path in cache:
        return cache[path]
    text = ""
    try:
        size = os.path.getsize(path)
    except Exception:
        size = 0
    if size > MAX_CONTENT_BYTES:
        cache[path] = ""
        return ""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    try:
        if ext in TEXT_EXTS or ext == "":
            for enc in ("utf-8", "utf-8-sig", "gbk", "gb18030", "latin-1"):
                try:
                    with open(path, "r", encoding=enc, errors="ignore") as f:
                        text = f.read()
                    break
                except Exception:
                    continue
        elif ext == "docx":
            with zipfile.ZipFile(path) as z:
                if "word/document.xml" in z.namelist():
                    xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
                    text = re.sub(r"<[^>]+>", " ", xml)
        elif ext == "xlsx":
            with zipfile.ZipFile(path) as z:
                parts = []
                for name in z.namelist():
                    if name.startswith("xl/") and name.endswith(".xml"):
                        xml = z.read(name).decode("utf-8", errors="ignore")
                        parts.append(re.sub(r"<[^>]+>", " ", xml))
                text = " ".join(parts)
        elif ext == "pptx":
            with zipfile.ZipFile(path) as z:
                parts = []
                for name in z.namelist():
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
                        xml = z.read(name).decode("utf-8", errors="ignore")
                        parts.append(re.sub(r"<[^>]+>", " ", xml))
                text = " ".join(parts)
        elif ext == "pdf":
            with open(path, "rb") as f:
                raw = f.read()
            raw_str = raw.decode("latin-1", errors="ignore")
            chunks = re.findall(r"\(([^()]{1,200})\)", raw_str)
            text = " ".join(chunks)
    except Exception:
        text = ""
    cache[path] = text
    return text


def highlight_text(text, terms):
    if not terms:
        return text
    low = text.lower()
    marks = [False] * len(text)
    for kw in terms:
        if not kw:
            continue
        start = 0
        while True:
            i = low.find(kw, start)
            if i == -1:
                break
            for j in range(i, min(i + len(kw), len(text))):
                marks[j] = True
            start = i + len(kw)
    out = []
    in_mark = False
    for ch, m in zip(text, marks):
        if m and not in_mark:
            out.append("【")
            in_mark = True
        elif not m and in_mark:
            out.append("】")
            in_mark = False
        out.append(ch)
    if in_mark:
        out.append("】")
    return "".join(out)


def content_snippet(text, terms, width=80):
    if not terms or not text:
        return ""
    low = text.lower()
    for kw in terms:
        idx = low.find(kw)
        if idx != -1:
            start = max(0, idx - width // 2)
            end = min(len(text), idx + len(kw) + width // 2)
            snippet = text[start:end].replace("\n", " ").replace("\r", " ")
            snippet = re.sub(r"\s+", " ", snippet).strip()
            return highlight_text(snippet, terms)
    return ""


def compute_groups_for_folder(folder, cfg, manual_groups, file_to_manual_group,
                              extra_keywords=None, max_depth=0, renamed_groups=None):
    base_depth = folder.rstrip(os.sep).count(os.sep)
    files = []
    for dp, dn, fn in os.walk(folder):
        dn[:] = sorted([d for d in dn if not d.startswith(".")], key=lambda x: x.lower())
        cur_depth = dp.rstrip(os.sep).count(os.sep) - base_depth
        if cur_depth > max_depth:
            dn[:] = []
            continue
        for x in sorted(fn, key=lambda x: x.lower()):
            if not x.startswith("."):
                files.append(os.path.join(dp, x))

    custom = cfg.get("custom_keywords", [])
    manual_kw = extra_keywords or []
    min_count = 1 if len(files) <= 8 else 2
    auto_words = [w for w, _ in discover_keywords(files, min_count=min_count, max_keywords=16)]

    folder_name = os.path.basename(folder).lower()
    merged = []
    seen = set()
    for w in manual_kw + custom + auto_words:
        wl = w.lower()
        if wl in seen or wl == folder_name or len(wl) < 2:
            continue
        merged.append(w)
        seen.add(wl)

    renamed_groups = renamed_groups or {}

    groups = defaultdict(list)
    for g in manual_groups:
        groups[g] = []

    group_kind = {}
    for f in files:
        mg = file_to_manual_group.get(f)
        if mg:
            groups.setdefault(mg, []).append(f)
            group_kind[mg] = "manual"
            continue
        name = os.path.basename(f).lower()
        matched = None
        for kw in merged:
            if kw.lower() in name:
                matched = kw
                break
        if matched:
            display = renamed_groups.get(matched, matched)
            groups.setdefault(display, []).append(f)
            group_kind.setdefault(display, "auto")
        else:
            groups.setdefault("未匹配", []).append(f)
            group_kind.setdefault("未匹配", "unmatched")

    return groups, group_kind, files


class PrettyPopup(tk.Toplevel):
    def __init__(self, root, x, y, font_fn, items, parent_popup=None):
        super().__init__(root)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="#ffffff")
        self.font_fn = font_fn
        self.parent_popup = parent_popup
        self._closed = False
        self._child_popup = None

        outer = tk.Frame(self, bg="#ffffff", highlightbackground="#d9dfec", highlightthickness=1)
        outer.pack(fill="both", expand=True)
        inner = tk.Frame(outer, bg="#ffffff")
        inner.pack(fill="both", expand=True, padx=4, pady=4)

        for item in items:
            if item is None:
                tk.Frame(inner, bg="#edf0f7", height=1).pack(fill="x", pady=3, padx=6)
                continue

            if len(item) == 3:
                label, callback, is_submenu = item
            else:
                label, callback = item
                is_submenu = False

            row = tk.Frame(inner, bg="#ffffff")
            row.pack(fill="x")
            btn = tk.Label(row, text=label, bg="#ffffff", fg="#1f2430", anchor="w",
                           font=self.font_fn(11), padx=10, pady=6, cursor="hand2")
            btn.pack(fill="x")
            btn.bind("<Enter>", lambda e, b=btn: b.configure(bg="#eef3ff"))
            btn.bind("<Leave>", lambda e, b=btn: b.configure(bg="#ffffff"))
            btn.bind("<Button-1>", lambda e, cb=callback, sub=is_submenu: self._invoke(cb, sub))

        self.update_idletasks()
        w = self.winfo_reqwidth()
        h = self.winfo_reqheight()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        px = max(4, min(x, sw - w - 8))
        py = max(4, min(y, sh - h - 8))
        self.geometry(f"{w}x{h}+{px}+{py}")

        self.bind("<Escape>", lambda e: self.close_tree())
        self.after(50, self._bind_outside_click)

    def _bind_outside_click(self):
        if self._closed:
            return
        try:
            self.bind_all("<Button-1>", self._on_any_click, add="+")
        except Exception:
            pass

    def _on_any_click(self, event):
        if self._closed:
            return
        try:
            x, y = self.winfo_pointerxy()
            widget = self.winfo_containing(x, y)
            p = self
            while p is not None:
                if widget is not None:
                    w = widget
                    while w is not None:
                        if w == p:
                            return
                        w = w.master
                if p._child_popup and not p._child_popup._closed:
                    cp = p._child_popup
                    if widget is not None:
                        w = widget
                        while w is not None:
                            if w == cp:
                                return
                            w = w.master
                p = p.parent_popup
        except Exception:
            pass
        root_popup = self
        while root_popup.parent_popup is not None:
            root_popup = root_popup.parent_popup
        root_popup.close_tree()

    def _invoke(self, callback, is_submenu=False):
        if is_submenu:
            if self._child_popup and not self._child_popup._closed:
                self._child_popup.close_tree()
                self._child_popup = None
            x = self.winfo_rootx() + self.winfo_width()
            y = self.winfo_rooty()
            child = callback(x, y, self)
            self._child_popup = child
            return

        self.close_tree()
        if callable(callback):
            self.after(10, callback)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.unbind_all("<Button-1>")
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    def close_tree(self):
        if self._child_popup and not self._child_popup._closed:
            try:
                self._child_popup.close_tree()
            except Exception:
                pass
        self.close()
        if self.parent_popup and not self.parent_popup._closed:
            try:
                self.parent_popup.close_tree()
            except Exception:
                pass


class PrettyCombobox(tk.Frame):
    def __init__(self, parent, var, values, width=16, font_fn=None, on_change=None):
        super().__init__(parent, bg="#ffffff", highlightbackground=BORDER,
                         highlightthickness=1)
        self.var = var
        self.values = values
        self.width = width
        self.font_fn = font_fn or (lambda s=10: ("DengXian", s))
        self.on_change = on_change
        self._popup = None

        self.label = tk.Label(self, textvariable=self.var, bg="#ffffff", fg=TEXT,
                              anchor="w", font=self.font_fn(10), padx=10, pady=5,
                              cursor="hand2", width=width)
        self.label.pack(side="left", fill="x", expand=True)
        self.arrow = tk.Label(self, text="▾", bg="#ffffff", fg=MUTED,
                              font=self.font_fn(10), padx=8, cursor="hand2")
        self.arrow.pack(side="right")

        for w in (self, self.label, self.arrow):
            w.bind("<Button-1>", self._toggle)
            w.bind("<Enter>", lambda e: self.configure(bg="#f7f9ff"))
            w.bind("<Leave>", lambda e: self.configure(bg="#ffffff"))

    def set_values(self, values):
        self.values = values

    def _toggle(self, event=None):
        if self._popup and not self._popup._closed:
            self._popup.close()
            self._popup = None
            return
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height()
        items = []
        for v in self.values:
            items.append((v, lambda vv=v: self._choose(vv)))
        self._popup = PrettyPopup(self.winfo_toplevel(), x, y, self.font_fn, items)

    def _choose(self, value):
        self.var.set(value)
        if callable(self.on_change):
            self.on_change()


class FileTreeApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("1440x920")
        self.root.configure(bg=BG)
        self.root.minsize(1100, 700)

        self.ui_font = pick_font()
        style_ttk(root, self.ui_font)

        self.cfg = load_config()
        self.undo_stack = []
        self.node_path = {}
        self.current_dir = None

        self.manual_keywords = []
        self.manual_groups = []
        self.file_to_manual_group = {}
        self.selected = {}
        self.group_cat_files = {}
        self.current_group_kind = {}
        self.current_groups = {}
        self.layer_label_var = tk.StringVar(value=LAYER_OPTIONS[0][0])
        self.mode_var = tk.StringVar(value="view")
        self.search_var = tk.StringVar()
        self.search_scope_var = tk.StringVar(value="文件名 + 路径")
        self.ext_filter_var = tk.StringVar(value="")
        self.time_filter_var = tk.StringVar(value=TIME_OPTIONS[0][0])
        self.min_size_var = tk.StringVar(value="")
        self.sort_var = tk.StringVar(value=SORT_OPTIONS[0][0])
        self.content_cache = {}
        self._search_after_id = None
        self.search_var.trace_add("write", lambda *_: self.on_search_change())
        self.ext_filter_var.trace_add("write", lambda *_: self.on_search_change())
        self.min_size_var.trace_add("write", lambda *_: self.on_search_change())

        self._build_ui()
        self._refresh_roots_list()
        self._check_first_run()

    def f(self, size=12, bold=False):
        return (self.ui_font, size, "bold") if bold else (self.ui_font, size)

    def _check_first_run(self, force=False):
        if self.cfg.get("first_run_ack") and not force:
            return
        win = tk.Toplevel(self.root)
        win.title("首次使用提示")
        win.geometry("560x360")
        win.configure(bg=BG)
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)

        tk.Label(win, text="使用前请了解", bg=BG, fg=TEXT,
                 font=self.f(14, True)).pack(anchor="w", padx=20, pady=(18, 8))

        body = tk.Frame(win, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        body.pack(fill="both", expand=True, padx=20, pady=(0, 12))

        msg = (
            "本软件会读取你添加的本地文件夹和文件内容，用于：\n"
            "  · 文件名 / 路径 / 内容搜索\n"
            "  · 关键词自动分组与手动分组\n\n"
            "所有读取、分类、搜索和配置保存都只在你本机完成，\n"
            "不会把文件、文件名或内容上传到任何网络服务器。\n\n"
            "你可以随时移除已添加的文件夹，或关闭软件停止读取。"
        )
        tk.Label(body, text=msg, bg=PANEL, fg=TEXT, justify="left",
                 font=self.f(11), anchor="w").pack(fill="both", expand=True,
                                                   padx=16, pady=16)

        btns = tk.Frame(win, bg=BG)
        btns.pack(fill="x", padx=20, pady=(0, 16))

        def ack():
            self.cfg["first_run_ack"] = True
            save_config(self.cfg)
            win.destroy()
            self.status_var.set("已确认首次使用提示")

        tk.Button(btns, text="我已了解，开始使用", command=ack,
                  bg=ACCENT, fg="#ffffff", bd=0, padx=18, pady=6,
                  cursor="hand2", font=self.f(11, True)).pack(side="right")

    def _build_ui(self):
        sidebar = tk.Frame(self.root, bg=SIDEBAR, width=290)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        tk.Label(sidebar, text=f"📂 {APP_NAME}", bg=SIDEBAR, fg="#ffffff",
                 font=self.f(16, True)).pack(anchor="w", padx=16, pady=(18, 4))
        tk.Label(sidebar, text=f"版本 {APP_VERSION}",
                 bg=SIDEBAR, fg=SIDEBAR_FG, font=self.f(10)).pack(anchor="w", padx=16, pady=(0, 2))
        tk.Label(sidebar, text=f"by {APP_AUTHOR}",
                 bg=SIDEBAR, fg=SIDEBAR_FG, font=self.f(10)).pack(anchor="w", padx=16, pady=(0, 12))
        tk.Label(sidebar, text="根文件夹", bg=SIDEBAR, fg=SIDEBAR_FG,
                 font=self.f(10, True)).pack(anchor="w", padx=16, pady=(4, 4))

        list_wrap = tk.Frame(sidebar, bg=SIDEBAR)
        list_wrap.pack(fill="x", padx=10, pady=(0, 8))
        self.roots_list = tk.Listbox(
            list_wrap, bg="#2a3247", fg="#e6ecf8", selectbackground=ACCENT,
            selectforeground="#ffffff", highlightthickness=0, borderwidth=0,
            font=self.f(10), activestyle="none", relief="flat", height=6,
        )
        self.roots_list.pack(side="left", fill="both", expand=True)

        btn_bar = tk.Frame(sidebar, bg=SIDEBAR)
        btn_bar.pack(fill="x", padx=10, pady=(0, 10))
        self._sidebar_button(btn_bar, "＋ 添加文件夹", self.add_root)
        self._sidebar_button(btn_bar, "－ 移除选中", self.remove_root)
        self._sidebar_button(btn_bar, "🏷 管理自定义关键词", self.open_keyword_manager)
        self._sidebar_button(btn_bar, "撤销上一步", self.undo_last)

        tk.Label(sidebar, text="目录结构", bg=SIDEBAR, fg=SIDEBAR_FG,
                 font=self.f(10, True)).pack(anchor="w", padx=16, pady=(4, 4))
        tree_wrap = tk.Frame(sidebar, bg=SIDEBAR)
        tree_wrap.pack(fill="both", expand=True, padx=10, pady=(0, 12))
        self.tree = ttk.Treeview(tree_wrap, show="tree")
        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

        main = tk.Frame(self.root, bg=BG)
        main.pack(side="left", fill="both", expand=True)

        topbar = tk.Frame(main, bg=BG)
        topbar.pack(fill="x", padx=16, pady=(12, 4))
        tk.Label(topbar, text="主视图分类卡片", bg=BG, fg=TEXT,
                 font=self.f(15, True)).pack(side="left")
        self._ghost_button(topbar, "刷新", self.refresh_main_view)
        self._ghost_button(topbar, "隐私说明", lambda: self._check_first_run(force=True))
        self._ghost_button(topbar, "导出筛选", self.export_filtered)
        self._ghost_button(topbar, "导出配置", self.export_config)
        self._ghost_button(topbar, "导入配置", self.import_config)

        search_frame = tk.Frame(main, bg=BG)
        search_frame.pack(fill="x", padx=16, pady=(2, 4))
        tk.Label(search_frame, text="🔍 搜索:", bg=BG, fg=TEXT,
                 font=self.f(11, True)).pack(side="left")
        se = tk.Entry(search_frame, textvariable=self.search_var, font=self.f(12),
                      bd=1, relief="solid")
        se.pack(side="left", fill="x", expand=True, padx=8)

        PrettyCombobox(
            search_frame, self.search_scope_var,
            ["文件名 + 路径", "文件名 + 内容", "仅内容"],
            width=13, font_fn=self.f,
            on_change=self.on_search_change,
        ).pack(side="left", padx=(0, 6))

        tk.Button(search_frame, text="清空", command=self.clear_filters,
                  bg=PANEL, fg=TEXT, bd=0, padx=12, pady=4, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1,
                  font=self.f(10)).pack(side="left")

        filter_frame = tk.Frame(main, bg=BG)
        filter_frame.pack(fill="x", padx=16, pady=(2, 4))
        tk.Label(filter_frame, text="扩展名:", bg=BG, fg=TEXT, font=self.f(10)).pack(side="left")
        tk.Entry(filter_frame, textvariable=self.ext_filter_var, width=16, font=self.f(10)).pack(side="left", padx=(4, 10))
        tk.Label(filter_frame, text="时间:", bg=BG, fg=TEXT, font=self.f(10)).pack(side="left")
        PrettyCombobox(
            filter_frame, self.time_filter_var,
            [x[0] for x in TIME_OPTIONS],
            width=11, font_fn=self.f,
            on_change=self.refresh_main_view,
        ).pack(side="left", padx=(4, 10))
        tk.Label(filter_frame, text="最小MB:", bg=BG, fg=TEXT, font=self.f(10)).pack(side="left")
        tk.Entry(filter_frame, textvariable=self.min_size_var, width=6, font=self.f(10)).pack(side="left", padx=(4, 10))
        tk.Label(filter_frame, text="排序:", bg=BG, fg=TEXT, font=self.f(10)).pack(side="left")
        PrettyCombobox(
            filter_frame, self.sort_var,
            [x[0] for x in SORT_OPTIONS],
            width=11, font_fn=self.f,
            on_change=self.refresh_main_view,
        ).pack(side="left", padx=(4, 0))

        ctrl = tk.Frame(main, bg=BG)
        ctrl.pack(fill="x", padx=16, pady=(4, 4))
        tk.Radiobutton(ctrl, text="只改显示分组（不动磁盘文件）", variable=self.mode_var,
                       value="view", command=self.refresh_main_view, bg=BG, fg=TEXT,
                       activebackground=BG, selectcolor=PANEL, font=self.f(11)).pack(side="left")
        tk.Radiobutton(ctrl, text="移动文件改磁盘布局", variable=self.mode_var,
                       value="move", command=self.refresh_main_view, bg=BG, fg=TEXT,
                       activebackground=BG, selectcolor=PANEL, font=self.f(11)).pack(side="left", padx=14)
        tk.Label(ctrl, text="层数:", bg=BG, fg=TEXT, font=self.f(11)).pack(side="left", padx=(10, 4))
        PrettyCombobox(
            ctrl, self.layer_label_var,
            [x[0] for x in LAYER_OPTIONS],
            width=15, font_fn=self.f,
            on_change=self.refresh_main_view,
        ).pack(side="left")

        tk.Button(ctrl, text="全选", command=self.select_all,
                  bg=PANEL, fg=TEXT, bd=0, padx=12, pady=5, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1,
                  font=self.f(11, True)).pack(side="right", padx=3)
        tk.Button(ctrl, text="全不选", command=self.select_none,
                  bg=PANEL, fg=TEXT, bd=0, padx=12, pady=5, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1,
                  font=self.f(11, True)).pack(side="right", padx=3)
        tk.Button(ctrl, text="批量移动到分组…", command=self.batch_move_dialog,
                  bg=PANEL, fg=ACCENT, bd=0, padx=12, pady=5, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1,
                  font=self.f(11, True)).pack(side="right", padx=3)
        tk.Button(ctrl, text="批量移动到新分组…", command=self.batch_move_new_group,
                  bg=PANEL, fg=ACCENT, bd=0, padx=12, pady=5, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1,
                  font=self.f(11, True)).pack(side="right", padx=3)

        self.action_btn = tk.Button(ctrl, text="查看筛选结果（不改布局）",
                                    command=self.action_clicked,
                                    bg=ACCENT, fg="#ffffff", bd=0, padx=16, pady=5,
                                    cursor="hand2", font=self.f(11, True))
        self.action_btn.pack(side="right", padx=8)

        group_card = tk.Frame(main, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        group_card.pack(fill="x", padx=16, pady=(4, 4))
        row_g = tk.Frame(group_card, bg=PANEL)
        row_g.pack(fill="x", padx=10, pady=(6, 2))
        tk.Label(row_g, text="手动分组:", bg=PANEL, fg=TEXT, font=self.f(11, True)).pack(side="left")
        self.group_var = tk.StringVar()
        ge = tk.Entry(row_g, textvariable=self.group_var, font=self.f(11), bd=1, relief="solid", width=22)
        ge.pack(side="left", padx=8)
        ge.bind("<Return>", lambda e: self.add_manual_group())
        tk.Button(row_g, text="＋ 新建分组", command=self.add_manual_group,
                  bg=ACCENT, fg="#ffffff", bd=0, padx=12, pady=3, cursor="hand2",
                  font=self.f(10, True)).pack(side="left")
        tk.Button(row_g, text="保存分组", command=self.save_manual_state,
                  bg=PANEL, fg=TEXT, bd=0, padx=10, pady=3, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1, font=self.f(10)).pack(side="right")
        self.group_list_frame = tk.Frame(group_card, bg=PANEL)
        self.group_list_frame.pack(fill="x", padx=10, pady=(0, 6))

        kw_card = tk.Frame(main, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        kw_card.pack(fill="x", padx=16, pady=(2, 6))
        row_k = tk.Frame(kw_card, bg=PANEL)
        row_k.pack(fill="x", padx=10, pady=(6, 2))
        tk.Label(row_k, text="补充关键词:", bg=PANEL, fg=TEXT, font=self.f(11, True)).pack(side="left")
        self.manual_var = tk.StringVar()
        ke = tk.Entry(row_k, textvariable=self.manual_var, font=self.f(11), bd=1, relief="solid", width=24)
        ke.pack(side="left", padx=8)
        ke.bind("<Return>", lambda e: self.add_manual_keywords())
        self.save_to_lib_var = tk.BooleanVar(value=False)
        tk.Checkbutton(row_k, text="存入自定义库", variable=self.save_to_lib_var,
                       bg=PANEL, fg=MUTED, activebackground=PANEL, selectcolor=PANEL,
                       font=self.f(10)).pack(side="left", padx=(0, 6))
        tk.Button(row_k, text="＋ 添加词", command=self.add_manual_keywords,
                  bg=PANEL, fg=TEXT, bd=0, padx=10, pady=3, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1, font=self.f(10, True)).pack(side="left")
        self.manual_list_frame = tk.Frame(kw_card, bg=PANEL)
        self.manual_list_frame.pack(fill="x", padx=10, pady=(0, 6))

        scroll_outer = tk.Frame(main, bg=BG)
        scroll_outer.pack(fill="both", expand=True, padx=16, pady=(0, 6))
        self.canvas = tk.Canvas(scroll_outer, bg=BG, highlightthickness=0)
        self.v_scroll = ttk.Scrollbar(scroll_outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.v_scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.v_scroll.pack(side="right", fill="y")

        self.body = tk.Frame(self.canvas, bg=BG)
        self.body_id = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.body_id, width=e.width))
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Button-4>", self._on_mousewheel_linux)
        self.canvas.bind("<Button-5>", self._on_mousewheel_linux)

        status_wrap = tk.Frame(main, bg=BG)
        status_wrap.pack(fill="x", padx=16, pady=(0, 10))
        status_card = tk.Frame(status_wrap, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        status_card.pack(fill="x")
        self.status_var = tk.StringVar(value=f"就绪｜{APP_NAME} v{APP_VERSION}")
        tk.Label(status_card, textvariable=self.status_var, bg=PANEL, fg=MUTED,
                 font=self.f(10), anchor="w").pack(fill="x", padx=12, pady=6)

        self.render_manual_groups()
        self.render_manual_keywords()

    def _on_mousewheel(self, event):
        if event.delta:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _on_mousewheel_linux(self, event):
        if event.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.canvas.yview_scroll(1, "units")

    def _bind_wheel_to_children(self, widget):
        widget.bind("<MouseWheel>", self._on_mousewheel)
        widget.bind("<Button-4>", self._on_mousewheel_linux)
        widget.bind("<Button-5>", self._on_mousewheel_linux)
        for c in widget.winfo_children():
            self._bind_wheel_to_children(c)

    def _sidebar_button(self, parent, text, command, accent=False):
        bg = ACCENT if accent else "#2a3247"
        fg = "#ffffff" if accent else SIDEBAR_FG
        hover = ACCENT_DARK if accent else "#343e57"
        b = tk.Button(parent, text=text, command=command, bd=0, bg=bg, fg=fg,
                      activebackground=hover, activeforeground="#ffffff", cursor="hand2",
                      font=self.f(10, accent), anchor="w", padx=10, pady=7, relief="flat")
        b.pack(fill="x", pady=2)
        b.bind("<Enter>", lambda e, b=b, h=hover: b.configure(bg=h))
        b.bind("<Leave>", lambda e, b=b, o=bg: b.configure(bg=o))

    def _ghost_button(self, parent, text, command):
        b = tk.Button(parent, text=text, command=command, bd=0, bg=PANEL, fg=TEXT,
                      activebackground=SELECT_BG, activeforeground=TEXT, cursor="hand2",
                      font=self.f(10), padx=12, pady=5,
                      highlightbackground=BORDER, highlightthickness=1, relief="flat")
        b.pack(side="right", padx=4)
        b.bind("<Enter>", lambda e, b=b: b.configure(bg=SELECT_BG))
        b.bind("<Leave>", lambda e, b=b: b.configure(bg=PANEL))

    def clear_filters(self):
        self.search_var.set("")
        self.ext_filter_var.set("")
        self.min_size_var.set("")
        self.time_filter_var.set(TIME_OPTIONS[0][0])
        self.refresh_main_view()

    def _refresh_roots_list(self):
        self.roots_list.delete(0, "end")
        for r in self.cfg["roots"]:
            self.roots_list.insert("end", "📁  " + r)
        self.refresh_tree()

    def add_root(self):
        d = filedialog.askdirectory(title="选择文件夹")
        if not d:
            return
        d = os.path.normpath(d)
        if d in self.cfg["roots"]:
            messagebox.showinfo("提示", "该文件夹已添加")
            return
        self.cfg["roots"].append(d)
        save_config(self.cfg)
        self._refresh_roots_list()

    def remove_root(self):
        sel = list(self.roots_list.curselection())
        if not sel:
            return
        for i in reversed(sel):
            self.cfg["roots"].pop(i)
        save_config(self.cfg)
        self._refresh_roots_list()

    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.node_path.clear()
        for r in self.cfg["roots"]:
            root_id = self.tree.insert("", "end", text="📁 " + os.path.basename(r.rstrip("\\/")), open=True)
            self.node_path[root_id] = r
            self._insert_subdirs(root_id, r, depth=1)

    def _insert_subdirs(self, parent_id, path, depth=0):
        if depth > 3:
            return
        try:
            entries = sorted(os.listdir(path), key=lambda x: x.lower())
        except Exception:
            return
        for e in entries:
            if e.startswith("."):
                continue
            full = os.path.join(path, e)
            if os.path.isdir(full):
                nid = self.tree.insert(parent_id, "end", text="📁 " + e, open=False)
                self.node_path[nid] = full
                self._insert_subdirs(nid, full, depth + 1)

    def on_tree_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        p = self.node_path.get(sel[0])
        if p and os.path.isdir(p):
            self.current_dir = p
            self._load_folder_state(p)
            self.refresh_main_view()

    def _load_folder_state(self, folder):
        fkey = os.path.normpath(os.path.abspath(folder))
        self.manual_groups = list(self.cfg.get("manual_groups", {}).get(fkey, []))
        abs_map = self.cfg.get("manual_assign", {}).get(fkey, {})
        rel_map = self.cfg.get("manual_assign_rel", {}).get(fkey, {})
        self.file_to_manual_group = dict(abs_map)
        if rel_map:
            for dp, dn, fn in os.walk(folder):
                dn[:] = [d for d in dn if not d.startswith(".")]
                for x in fn:
                    if x.startswith("."):
                        continue
                    full = os.path.join(dp, x)
                    rel = os.path.relpath(full, folder)
                    if full not in self.file_to_manual_group and rel in rel_map:
                        self.file_to_manual_group[full] = rel_map[rel]
        self.render_manual_groups()

    def save_manual_state(self, silent=False):
        if not self.current_dir:
            return
        fkey = os.path.normpath(os.path.abspath(self.current_dir))
        cfg = self.cfg
        cfg.setdefault("manual_groups", {})[fkey] = list(self.manual_groups)
        cfg.setdefault("manual_assign", {})[fkey] = dict(self.file_to_manual_group)
        rel_map = {}
        for p, g in self.file_to_manual_group.items():
            try:
                rel_map[os.path.relpath(p, self.current_dir)] = g
            except Exception:
                pass
        cfg.setdefault("manual_assign_rel", {})[fkey] = rel_map
        save_config(cfg)
        if not silent:
            self.status_var.set(
                f"已保存到 config.json：{len(self.manual_groups)} 手动组，{len(self.file_to_manual_group)} 文件映射"
            )

    def add_manual_group(self):
        name = self.group_var.get().strip()
        if not name:
            return
        if name not in self.manual_groups:
            self.manual_groups.append(name)
        self.group_var.set("")
        self.render_manual_groups()
        self.refresh_main_view()
        self.save_manual_state(silent=True)

    def remove_manual_group(self, name):
        if name in self.manual_groups:
            self.manual_groups.remove(name)
        for p in [p for p, g in self.file_to_manual_group.items() if g == name]:
            del self.file_to_manual_group[p]
        self.render_manual_groups()
        self.refresh_main_view()
        self.save_manual_state(silent=True)

    def rename_group(self, old_name):
        new_name = simpledialog.askstring("重命名分组", "新分组名：", initialvalue=old_name, parent=self.root)
        if not new_name:
            return
        new_name = new_name.strip()
        if not new_name or new_name == old_name:
            return

        fkey = os.path.normpath(os.path.abspath(self.current_dir)) if self.current_dir else ""
        if old_name in self.manual_groups:
            idx = self.manual_groups.index(old_name)
            self.manual_groups[idx] = new_name
        else:
            if fkey:
                rg = self.cfg.setdefault("renamed_groups", {}).setdefault(fkey, {})
                rg[old_name] = new_name
            if new_name not in self.manual_groups:
                self.manual_groups.append(new_name)
            for (cat, f) in list(self.selected.keys()):
                if cat == old_name:
                    self.file_to_manual_group[f] = new_name

        for p, g in list(self.file_to_manual_group.items()):
            if g == old_name:
                self.file_to_manual_group[p] = new_name

        self.render_manual_groups()
        self.refresh_main_view()
        self.save_manual_state(silent=True)
        self.status_var.set(f"分组已重命名并保存：{old_name} → {new_name}")

    def render_manual_groups(self):
        for w in self.group_list_frame.winfo_children():
            w.destroy()
        if not self.manual_groups:
            tk.Label(self.group_list_frame, text="（暂无手动分组）", bg=PANEL, fg=MUTED,
                     font=self.f(10)).pack(side="left")
            return
        for name in self.manual_groups:
            chip = tk.Frame(self.group_list_frame, bg="#eef3ff")
            chip.pack(side="left", padx=(0, 6), pady=2)
            tk.Label(chip, text=name, bg="#eef3ff", fg=TEXT, font=self.f(11, True)).pack(side="left", padx=(8, 2))
            tk.Button(chip, text="✎", command=lambda n=name: self.rename_group(n),
                      bg="#eef3ff", fg=MUTED, bd=0, activebackground="#d8e2ff",
                      cursor="hand2", font=self.f(10, True)).pack(side="left", padx=(0, 2))
            tk.Button(chip, text="×", command=lambda n=name: self.remove_manual_group(n),
                      bg="#eef3ff", fg=MUTED, bd=0, activebackground="#d8e2ff",
                      cursor="hand2", font=self.f(11, True)).pack(side="left", padx=(0, 4))

    def add_manual_keywords(self):
        raw = self.manual_var.get().strip()
        if not raw:
            return
        parts = [p.strip() for p in re.split(r"[,，;；\s]+", raw) if p.strip()]
        for w in parts:
            if w not in self.manual_keywords:
                self.manual_keywords.append(w)
            if self.save_to_lib_var.get():
                lib = self.cfg.setdefault("custom_keywords", [])
                if w not in lib:
                    lib.append(w)
        if self.save_to_lib_var.get():
            save_config(self.cfg)
        self.manual_var.set("")
        self.render_manual_keywords()
        self.refresh_main_view()

    def remove_manual_keyword(self, word):
        if word in self.manual_keywords:
            self.manual_keywords.remove(word)
        self.render_manual_keywords()
        self.refresh_main_view()

    def render_manual_keywords(self):
        for w in self.manual_list_frame.winfo_children():
            w.destroy()
        if not self.manual_keywords:
            tk.Label(self.manual_list_frame, text="（暂无手动补充关键词）", bg=PANEL, fg=MUTED,
                     font=self.f(10)).pack(side="left")
            return
        for word in self.manual_keywords:
            chip = tk.Frame(self.manual_list_frame, bg=SELECT_BG)
            chip.pack(side="left", padx=(0, 6), pady=2)
            tk.Label(chip, text=word, bg=SELECT_BG, fg=TEXT, font=self.f(11)).pack(side="left", padx=(8, 2))
            tk.Button(chip, text="×", command=lambda w=word: self.remove_manual_keyword(w),
                      bg=SELECT_BG, fg=MUTED, bd=0, activebackground="#d8e2ff",
                      cursor="hand2", font=self.f(11, True)).pack(side="left", padx=(0, 4))

    def on_search_change(self):
        if self._search_after_id:
            try:
                self.root.after_cancel(self._search_after_id)
            except Exception:
                pass
        self._search_after_id = self.root.after(300, self._do_search_refresh)

    def _do_search_refresh(self):
        self._search_after_id = None
        if self.current_dir:
            self.refresh_main_view()

    def _time_cutoff(self):
        label = self.time_filter_var.get()
        days = 0
        for t, d in TIME_OPTIONS:
            if t == label:
                days = d
                break
        if days <= 0:
            return 0
        return time.time() - days * 86400

    def _file_matches_search(self, path):
        kw = self.search_var.get().strip().lower()
        terms = [t for t in kw.split() if t] if kw else []

        ext_filter = self.ext_filter_var.get().strip().lower()
        if ext_filter:
            allowed = {e.strip().lstrip(".") for e in ext_filter.split(",") if e.strip()}
            ext = os.path.splitext(path)[1].lower().lstrip(".")
            if ext not in allowed:
                return False

        try:
            st = os.stat(path)
            mtime = st.st_mtime
            size_mb = st.st_size / (1024 * 1024)
        except Exception:
            mtime = 0
            size_mb = 0

        cutoff = self._time_cutoff()
        if cutoff and mtime < cutoff:
            return False

        min_size_str = self.min_size_var.get().strip()
        if min_size_str:
            try:
                min_mb = float(min_size_str)
                if size_mb < min_mb:
                    return False
            except Exception:
                pass

        if not terms:
            return True

        scope = self.search_scope_var.get()
        name = os.path.basename(path).lower()
        rel = os.path.relpath(path, self.current_dir).lower() if self.current_dir else name

        if scope == "文件名 + 路径":
            return all(t in name or t in rel for t in terms)

        content = read_file_text(path, self.content_cache).lower() if os.path.isfile(path) else ""
        if scope == "仅内容":
            return all(t in content for t in terms)
        return all((t in name or t in rel or t in content) for t in terms)

    def _sort_files(self, files):
        sort_label = self.sort_var.get()
        key = "name"
        for label, k in SORT_OPTIONS:
            if label == sort_label:
                key = k
                break
        if key == "name":
            return sorted(files, key=lambda x: os.path.basename(x).lower())
        elif key == "size":
            def sz(p):
                try:
                    return os.path.getsize(p)
                except Exception:
                    return 0
            return sorted(files, key=sz, reverse=True)
        else:
            def mt(p):
                try:
                    return os.path.getmtime(p)
                except Exception:
                    return 0
            return sorted(files, key=mt, reverse=True)

    def _candidate_groups(self, picked=None):
        seen = set()
        out = []
        for g in self.manual_groups:
            if g not in seen:
                out.append(g)
                seen.add(g)
        for cat in self.current_groups.keys():
            if cat not in ("未匹配", "⭐ 收藏") and cat not in seen:
                out.append(cat)
                seen.add(cat)
        if picked:
            for cat, _ in picked:
                if cat not in ("未匹配", "⭐ 收藏") and cat not in seen:
                    out.append(cat)
                    seen.add(cat)
        return out

    def _checked_items(self):
        return [(cat, f) for (cat, f), var in self.selected.items() if var.get()]

    def batch_move_dialog(self):
        picked = self._checked_items()
        if not picked:
            messagebox.showinfo("提示", "请先勾选要移动的文件")
            return
        candidates = self._candidate_groups(picked)
        if not candidates:
            self.batch_move_new_group()
            return

        win = tk.Toplevel(self.root)
        win.title(f"批量移动 {len(picked)} 个文件到分组")
        win.geometry("440x460")
        win.configure(bg=BG)
        win.transient(self.root)
        win.grab_set()

        tk.Label(win, text=f"已勾选 {len(picked)} 个文件", bg=BG, fg=TEXT,
                 font=self.f(11, True)).pack(anchor="w", padx=14, pady=(12, 4))
        tk.Label(win, text="选择目标分组（手动分组 + 已有自动分组）：",
                 bg=BG, fg=MUTED, font=self.f(10)).pack(anchor="w", padx=14, pady=(0, 6))

        body = tk.Frame(win, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        var = tk.StringVar(value=candidates[0])
        for c in candidates:
            kind = "自动" if (c not in self.manual_groups) else "手动"
            tk.Radiobutton(body, text=f"{c}  [{kind}]", variable=var, value=c,
                           bg=PANEL, fg=TEXT, activebackground=PANEL,
                           selectcolor=PANEL, font=self.f(11), anchor="w").pack(fill="x", padx=8, pady=2)

        btns = tk.Frame(win, bg=BG)
        btns.pack(fill="x", padx=14, pady=(0, 12))

        def do_move():
            target = var.get()
            if not target:
                return
            self._assign_batch(picked, target)
            win.destroy()

        tk.Button(btns, text="确定移动", command=do_move, bg=ACCENT, fg="#ffffff",
                  bd=0, padx=16, pady=6, cursor="hand2", font=self.f(10, True)).pack(side="right")
        tk.Button(btns, text="取消", command=win.destroy, bg=PANEL, fg=TEXT, bd=0,
                  padx=16, pady=6, cursor="hand2", highlightbackground=BORDER,
                  highlightthickness=1, font=self.f(10)).pack(side="right", padx=8)
        tk.Button(btns, text="新建分组…", command=lambda: (win.destroy(), self.batch_move_new_group()),
                  bg=PANEL, fg=ACCENT, bd=0, padx=14, pady=6, cursor="hand2",
                  highlightbackground=BORDER, highlightthickness=1,
                  font=self.f(10, True)).pack(side="left")

    def _assign_batch(self, picked, target):
        if target not in self.manual_groups:
            self.manual_groups.append(target)
            self.render_manual_groups()
        for _, f in picked:
            self.file_to_manual_group[f] = target
        self.refresh_main_view()
        self.save_manual_state(silent=False)
        self.status_var.set(f"已批量移到「{target}」并保存（{len(picked)} 个文件）")

    def batch_move_new_group(self):
        picked = self._checked_items()
        if not picked:
            messagebox.showinfo("提示", "请先勾选要移动的文件")
            return
        name = simpledialog.askstring("新建分组并移动", "新分组名：", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        self._assign_batch(picked, name)

    def batch_assign_existing(self, items, target):
        self._assign_batch(items, target)

    def batch_move_new_group_with(self, items):
        name = simpledialog.askstring("新建分组并移动", "新分组名：", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        self._assign_batch(items, name)

    def select_all(self):
        for v in self.selected.values():
            v.set(True)
        self.status_var.set("已全选当前显示的所有文件")

    def select_none(self):
        for v in self.selected.values():
            v.set(False)
        self.status_var.set("已取消全选")

    def select_group(self, cat, value):
        for f in self.group_cat_files.get(cat, []):
            var = self.selected.get((cat, f))
            if var is not None:
                var.set(value)
        self.status_var.set(f"分组「{cat}」已{'全选' if value else '全不选'}")

    def toggle_favorite(self, path):
        favs = self.cfg.setdefault("favorites", [])
        if path in favs:
            favs.remove(path)
            self.status_var.set(f"已取消收藏：{os.path.basename(path)}")
        else:
            favs.append(path)
            self.status_var.set(f"已收藏：{os.path.basename(path)}")
        save_config(self.cfg)
        self.refresh_main_view()

    def export_filtered(self):
        picked = self._checked_items()
        if not picked:
            picked = [(cat, f) for cat in self.current_groups for f in self.current_groups[cat]]
        if not picked:
            messagebox.showinfo("提示", "没有可导出的文件")
            return
        path = filedialog.asksaveasfilename(
            title="导出筛选结果", defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("文本", "*.txt")])
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                with open(path, "w", encoding="utf-8-sig", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["分组", "文件名", "大小", "修改时间", "完整路径"])
                    for cat, fp in picked:
                        try:
                            st = os.stat(fp)
                            size = human_size(st.st_size)
                            mt = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))
                        except Exception:
                            size, mt = "-", "-"
                        w.writerow([cat, os.path.basename(fp), size, mt, fp])
            else:
                lines = [f"[{cat}] {fp}" for cat, fp in picked]
                with open(path, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines))
            self.status_var.set(f"已导出 {len(picked)} 条到：{path}")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def export_config(self):
        path = filedialog.asksaveasfilename(
            title="导出配置", defaultextension=".json",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            save_config(self.cfg)
            shutil.copy2(CONFIG_PATH, path)
            self.status_var.set(f"配置已导出：{path}")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def import_config(self):
        path = filedialog.askopenfilename(
            title="导入配置", filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                new_cfg = json.load(f)
            for k in ("roots", "custom_keywords", "manual_groups", "manual_assign",
                      "manual_assign_rel", "renamed_groups", "favorites"):
                if k in new_cfg:
                    self.cfg[k] = new_cfg[k]
            if "first_run_ack" in new_cfg:
                self.cfg["first_run_ack"] = new_cfg["first_run_ack"]
            save_config(self.cfg)
            self._refresh_roots_list()
            if self.current_dir:
                self._load_folder_state(self.current_dir)
                self.refresh_main_view()
            self.status_var.set(f"已导入配置：{path}")
        except Exception as e:
            messagebox.showerror("导入失败", str(e))

    def refresh_main_view(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.selected.clear()
        self.group_cat_files.clear()
        self.canvas.yview_moveto(0)

        if not self.current_dir or not os.path.isdir(self.current_dir):
            tk.Label(self.body, text="请在左侧目录树选择一个文件夹。", bg=BG, fg=MUTED,
                     font=self.f(13)).pack(anchor="w", padx=10, pady=10)
            return

        mode = self.mode_var.get()
        self.action_btn.config(text="查看筛选结果（不改布局）" if mode == "view" else "移动文件到分组文件夹")

        max_depth = 0
        for text, depth in LAYER_OPTIONS:
            if text == self.layer_label_var.get():
                max_depth = depth
                break

        fkey = os.path.normpath(os.path.abspath(self.current_dir))
        renamed = self.cfg.get("renamed_groups", {}).get(fkey, {})
        groups, group_kind, all_files = compute_groups_for_folder(
            self.current_dir, self.cfg, self.manual_groups,
            self.file_to_manual_group, extra_keywords=self.manual_keywords,
            max_depth=max_depth, renamed_groups=renamed
        )

        if any([self.search_var.get().strip(), self.ext_filter_var.get().strip(),
                self.min_size_var.get().strip(), self._time_cutoff()]):
            filtered_groups = {}
            for cat, files in groups.items():
                kept = [f for f in files if self._file_matches_search(f)]
                if kept:
                    filtered_groups[cat] = kept
            groups = filtered_groups

        favs = set(self.cfg.get("favorites", []))
        fav_files = [f for f in all_files if f in favs]
        if fav_files:
            groups["⭐ 收藏"] = fav_files
            group_kind["⭐ 收藏"] = "fav"

        self.current_groups = groups
        self.current_group_kind = group_kind

        shown_files = sum(len(v) for v in groups.values())
        if not all_files:
            tk.Label(self.body, text="当前层数范围内没有文件。", bg=BG, fg=MUTED,
                     font=self.f(13)).pack(anchor="w", padx=10, pady=10)
            return
        if shown_files == 0:
            tk.Label(self.body, text="没有匹配的文件。",
                     bg=BG, fg=MUTED, font=self.f(13)).pack(anchor="w", padx=10, pady=10)
            self.status_var.set("筛选无结果")
            return

        cats = sorted(groups.keys(), key=lambda c: (
            0 if c in self.manual_groups else (1 if c == "⭐ 收藏" else (3 if c == "未匹配" else 2)),
            -len(groups[c]), c
        ))
        cols = min(len(cats), 3) or 1
        search_terms = [t.lower() for t in self.search_var.get().strip().split() if t]
        scope = self.search_scope_var.get()

        for idx, cat in enumerate(cats):
            r, c = divmod(idx, cols)
            self.body.columnconfigure(c, weight=1, uniform="col")
            card = tk.Frame(self.body, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            card.grid(row=r, column=c, sticky="nsew", padx=8, pady=8)
            self.body.rowconfigure(r, weight=1)

            head = tk.Frame(card, bg=PANEL)
            head.pack(fill="x", padx=14, pady=(10, 4))
            kind = group_kind.get(cat, "auto")
            if kind == "manual":
                label = f"📌 {cat}（手动）"
            elif kind == "unmatched":
                label = "📦 未匹配"
            elif kind == "fav":
                label = "⭐ 收藏"
            else:
                label = f"🏷 {cat}（自动）"
            tk.Label(head, text=label, bg=PANEL, fg=TEXT, font=self.f(13, True)).pack(side="left")
            if cat != "⭐ 收藏":
                tk.Button(head, text="✎", command=lambda c=cat: self.rename_group(c),
                          bg=PANEL, fg=MUTED, bd=0, activebackground=SELECT_BG,
                          cursor="hand2", font=self.f(12, True)).pack(side="left", padx=(6, 0))
            tk.Label(head, text=f"{len(groups[cat])}", bg=PANEL, fg=MUTED,
                     font=self.f(12)).pack(side="right")

            gbtns = tk.Frame(card, bg=PANEL)
            gbtns.pack(fill="x", padx=14, pady=(0, 4))
            tk.Button(gbtns, text="全选本组", command=lambda c=cat: self.select_group(c, True),
                      bg=PANEL, fg=ACCENT, bd=0, cursor="hand2",
                      font=self.f(10)).pack(side="left")
            tk.Button(gbtns, text="全不选本组", command=lambda c=cat: self.select_group(c, False),
                      bg=PANEL, fg=MUTED, bd=0, cursor="hand2",
                      font=self.f(10)).pack(side="left", padx=(8, 0))

            list_wrap = tk.Frame(card, bg=PANEL)
            list_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 10))
            inner = tk.Frame(list_wrap, bg=PANEL)
            inner.pack(fill="both", expand=True)

            files_sorted = self._sort_files(groups[cat])
            self.group_cat_files[cat] = files_sorted

            for f in files_sorted:
                row = tk.Frame(inner, bg=PANEL)
                row.pack(fill="x", pady=2)
                var = tk.BooleanVar(value=True)
                self.selected[(cat, f)] = var
                cb = tk.Checkbutton(row, variable=var, bg=PANEL, activebackground=PANEL,
                                    selectcolor=PANEL, bd=0)
                cb.pack(side="left")
                name = os.path.basename(f)
                display_name = highlight_text(name, search_terms) if search_terms else name
                lbl = tk.Label(row, text=display_name, bg=PANEL, fg=TEXT,
                               font=self.f(13), anchor="w", cursor="hand2")
                lbl.pack(side="left", fill="x", expand=True)
                lbl.bind("<Button-1>", lambda e, p=f: open_path(p))
                lbl.bind("<Double-1>", lambda e, p=f: open_path(p))
                lbl.bind("<Button-3>", lambda e, p=f, cur_cat=cat: self.on_file_right_click(p, cur_cat, e))
                cb.bind("<Button-3>", lambda e, p=f, cur_cat=cat: self.on_file_right_click(p, cur_cat, e))

                if search_terms and scope in ("文件名 + 内容", "仅内容"):
                    content = read_file_text(f, self.content_cache)
                    snippet = content_snippet(content, search_terms)
                    if snippet:
                        sn = tk.Label(row, text=snippet, bg=PANEL, fg=MUTED,
                                      font=self.f(10), anchor="w")
                        sn.pack(side="left", padx=(8, 0))

        self._bind_wheel_to_children(self.body)
        search_txt = self.search_var.get().strip()
        self.status_var.set(
            f"{APP_NAME} v{APP_VERSION}｜{'只改显示分组' if mode == 'view' else '移动文件改磁盘布局'}｜"
            f"显示 {shown_files}/{len(all_files)} 个文件｜{len(groups)} 个分组"
            + (f"｜搜索：{search_txt}（{self.search_scope_var.get()}）" if search_txt else "")
        )

    def on_file_right_click(self, path, cur_cat, event):
        checked = self._checked_items()
        candidates = self._candidate_groups(checked)
        items = []

        items.append((f"📂 打开：{os.path.basename(path)}", lambda p=path: open_path(p)))
        items.append((f"⭐ {'取消收藏' if path in self.cfg.get('favorites', []) else '收藏'}",
                      lambda p=path: self.toggle_favorite(p)))
        if cur_cat not in ("未匹配", "⭐ 收藏"):
            items.append((f"✎ 重命名分组「{cur_cat}」…", lambda c=cur_cat: self.rename_group(c)))
        items.append(None)

        def make_batch_submenu(x, y, parent_popup):
            sub_items = []
            for c in candidates:
                kind = "自动" if c not in self.manual_groups else "手动"
                sub_items.append(
                    (f"{c}  [{kind}]",
                     lambda t=c, its=checked: self.batch_assign_existing(its, t))
                )
            if sub_items:
                sub_items.append(None)
            sub_items.append(("＋ 新建分组并移入…",
                              lambda its=checked: self.batch_move_new_group_with(its)))
            return PrettyPopup(self.root, x, y, self.f, sub_items, parent_popup=parent_popup)

        def make_single_submenu(x, y, parent_popup):
            sub_items = []
            for g in candidates:
                kind = "自动" if g not in self.manual_groups else "手动"
                sub_items.append(
                    (f"{g}  [{kind}]",
                     lambda gg=g, p=path: self.assign_manual_group(p, gg))
                )
            return PrettyPopup(self.root, x, y, self.f, sub_items, parent_popup=parent_popup)

        if len(checked) > 1:
            items.append((f"📦 批量移动选中的 {len(checked)} 个文件  →", make_batch_submenu, True))
        if candidates:
            items.append(("🏷 放入分组  →", make_single_submenu, True))

        items.append(("＋ 新建手动分组并放入…", lambda p=path: self.new_group_for_file(p)))
        items.append(("↩ 取消手动分组（回到自动/未匹配）", lambda p=path: self.clear_manual_group(p)))
        items.append(None)

        known = []
        seen = set()
        for w in self.manual_keywords + self.cfg.get("custom_keywords", []):
            if w.lower() not in seen:
                known.append(w)
                seen.add(w.lower())

        def make_kw_submenu(x, y, parent_popup):
            sub_items = [
                (kw, lambda k=kw, p=path: self.assign_keyword_group(p, k))
                for kw in known
            ]
            return PrettyPopup(self.root, x, y, self.f, sub_items, parent_popup=parent_popup)

        if known:
            items.append(("🔑 按关键词分组  →", make_kw_submenu, True))

        items.append(("📦 移到「未匹配」", lambda p=path: self.assign_keyword_group(p, "未匹配")))

        PrettyPopup(self.root, event.x_root, event.y_root, self.f, items)

    def assign_manual_group(self, path, group):
        self.file_to_manual_group[path] = group
        self.refresh_main_view()
        self.save_manual_state(silent=False)
        self.status_var.set(f"已放入「{group}」并保存：{os.path.basename(path)}")

    def clear_manual_group(self, path):
        if path in self.file_to_manual_group:
            del self.file_to_manual_group[path]
            self.refresh_main_view()
            self.save_manual_state(silent=False)
            self.status_var.set(f"已取消手动分组并保存：{os.path.basename(path)}")

    def new_group_for_file(self, path):
        name = simpledialog.askstring("新建手动分组", "分组名：", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        self._assign_batch([("", path)], name)

    def assign_keyword_group(self, path, keyword):
        self.file_to_manual_group[path] = keyword
        self.refresh_main_view()
        self.save_manual_state(silent=False)
        self.status_var.set(f"已指定并保存：{os.path.basename(path)} -> 「{keyword}」")

    def action_clicked(self):
        if self.mode_var.get() == "view":
            picked = self._checked_items()
            if not picked:
                messagebox.showinfo("提示", "没有勾选任何文件")
                return
            win = tk.Toplevel(self.root)
            win.title(f"筛选结果（{len(picked)} 个文件，磁盘未改动）")
            win.geometry("980x600")
            win.configure(bg=BG)
            cols = ("name", "category", "path")
            tree = ttk.Treeview(win, columns=cols, show="headings")
            tree.heading("name", text="文件名")
            tree.heading("category", text="分组")
            tree.heading("path", text="完整路径")
            tree.column("name", width=240, anchor="w")
            tree.column("category", width=140, anchor="w")
            tree.column("path", width=560, anchor="w")
            vsb = ttk.Scrollbar(win, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=vsb.set)
            tree.pack(side="left", fill="both", expand=True, padx=10, pady=10)
            vsb.pack(side="right", fill="y", pady=10)
            for cat, f in sorted(picked, key=lambda x: (x[0], x[1].lower())):
                tree.insert("", "end", values=(os.path.basename(f), cat, f))
            tree.bind("<Double-1>", lambda e: self._open_tree_selected(tree))
        else:
            self.move_selected()

    def _open_tree_selected(self, tree):
        sel = tree.selection()
        if not sel:
            return
        vals = tree.item(sel[0], "values")
        if vals and len(vals) >= 3:
            open_path(vals[2])

    def move_selected(self):
        to_move = []
        for (cat, f), var in self.selected.items():
            if not var.get():
                continue
            target_cat = self.file_to_manual_group.get(f, cat)
            if target_cat == "未匹配":
                continue
            to_move.append((target_cat, f))
        if not to_move:
            messagebox.showinfo("提示", "没有勾选可移动的文件")
            return
        plan = []
        for cat, src in to_move:
            parent_dir = os.path.dirname(src)
            safe_cat = re.sub(r'[\\/:*?"<>|]', "_", cat)
            target_dir = os.path.join(parent_dir, safe_cat)
            dst = os.path.join(target_dir, os.path.basename(src))
            if os.path.normcase(os.path.abspath(parent_dir)) == os.path.normcase(os.path.abspath(target_dir)):
                continue
            plan.append((target_dir, dst, src))
        if not plan:
            messagebox.showinfo("提示", "没有可移动的文件")
            return
        if not messagebox.askyesno(
            "确认移动",
            f"将在各文件所在目录下新建分组子文件夹，并移动 {len(plan)} 个文件。\n"
            f"作用层数：{self.layer_label_var.get()}\n继续？",
        ):
            return
        moved = []
        errors = []
        for target_dir, dst, src in plan:
            try:
                os.makedirs(target_dir, exist_ok=True)
            except Exception as e:
                errors.append(f"创建目录失败 {target_dir}: {e}")
                continue
            if os.path.exists(dst):
                errors.append(f"冲突：{dst}")
                continue
            try:
                shutil.move(src, dst)
                moved.append((dst, src))
            except Exception as e:
                errors.append(f"移动失败 {src}: {e}")
        if moved:
            self.undo_stack.append(moved)
            for dst, src in moved:
                self.file_to_manual_group.pop(src, None)
        self.refresh_tree()
        if self.current_dir:
            self._load_folder_state(self.current_dir)
            self.refresh_main_view()
        self.save_manual_state(silent=True)
        msg = f"移动完成：{len(moved)} 个文件"
        if errors:
            msg += f"，{len(errors)} 个失败"
            messagebox.showwarning("部分失败", "\n".join(errors[:20]))
        self.status_var.set(msg)

    def undo_last(self):
        if not self.undo_stack:
            messagebox.showinfo("提示", "没有可撤销的操作")
            return
        moved = self.undo_stack.pop()
        ok = 0
        for dst, src in reversed(moved):
            try:
                if os.path.exists(dst) and not os.path.exists(src):
                    os.makedirs(os.path.dirname(src), exist_ok=True)
                    shutil.move(dst, src)
                    ok += 1
            except Exception:
                pass
        self.status_var.set(f"已撤销 {ok} 个文件的移动")
        self.refresh_tree()
        if self.current_dir:
            self._load_folder_state(self.current_dir)
            self.refresh_main_view()

    def open_keyword_manager(self):
        KeywordManager(self)


class KeywordManager(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("管理自定义关键词")
        self.geometry("540x480")
        self.configure(bg=BG)
        self.transient(app.root)
        self.grab_set()

        tk.Label(self, text="自定义关键词库（每行一个）", bg=BG, fg=TEXT,
                 font=app.f(12, True)).pack(anchor="w", padx=14, pady=(14, 4))
        tk.Label(self, text="自动分组时优先用这些词。", bg=BG, fg=MUTED,
                 font=app.f(10)).pack(anchor="w", padx=14, pady=(0, 8))

        self.txt = tk.Text(self, height=14, font=app.f(11))
        self.txt.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.txt.insert("1.0", "\n".join(app.cfg.get("custom_keywords", [])))

        btns = tk.Frame(self, bg=BG)
        btns.pack(fill="x", padx=14, pady=(0, 14))
        tk.Button(btns, text="保存", command=self.save, bg=ACCENT, fg="#ffffff", bd=0,
                  padx=18, pady=6, cursor="hand2", font=app.f(10, True)).pack(side="right")
        tk.Button(btns, text="取消", command=self.destroy, bg=PANEL, fg=TEXT, bd=0,
                  padx=16, pady=6, cursor="hand2", highlightbackground=BORDER,
                  highlightthickness=1, font=app.f(10)).pack(side="right", padx=8)

    def save(self):
        words = []
        seen = set()
        for line in self.txt.get("1.0", "end").splitlines():
            w = line.strip()
            if not w or w in seen:
                continue
            seen.add(w)
            words.append(w)
        self.app.cfg["custom_keywords"] = words
        save_config(self.app.cfg)
        self.app.status_var.set(f"已保存 {len(words)} 个自定义关键词")
        self.destroy()


def main():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    root = tk.Tk()
    try:
        scale = root.winfo_fpixels("1i") / 96.0
        root.tk.call("tk", "scaling", scale)
    except Exception:
        pass
    FileTreeApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()