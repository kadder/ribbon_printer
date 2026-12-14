"""Простая печать имён и картинок на тканевой ленте — принтер TSC TE200 (TSPL2).
Зависимости: pip install pillow pywin32
"""
import os, sys, json, glob, tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

DPI = 203
MM = DPI / 25.4
CFG_FILE = os.path.join(os.path.expanduser("~"), ".ribbon_print.json")

def mm(v): return int(round(float(v) * MM))

def find_fonts():
    """Все шрифты системы: реестр Windows (с настоящими названиями) + папки шрифтов."""
    out = {}
    if sys.platform == "win32":
        try:
            import winreg
            sysdir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try: k = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
                except OSError: continue
                for i in range(winreg.QueryInfoKey(k)[1]):
                    name, path, _ = winreg.EnumValue(k, i)
                    if not path.lower().endswith((".ttf", ".otf", ".ttc")): continue
                    if not os.path.isabs(path): path = os.path.join(sysdir, path)
                    if os.path.exists(path):
                        out[name.split(" (")[0].split(" & ")[0]] = path
        except Exception:
            pass
        dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
    else:
        h = os.path.expanduser("~")
        dirs = ["/System/Library/Fonts", "/Library/Fonts", h + "/Library/Fonts", "/usr/share/fonts", h + "/.fonts"]
    have = {os.path.normcase(p) for p in out.values()}
    for d in dirs:
        for ext in ("ttf", "otf", "ttc"):
            for p in glob.glob(os.path.join(d, "**", "*." + ext), recursive=True):
                if os.path.normcase(p) not in have:
                    out.setdefault(os.path.splitext(os.path.basename(p))[0], p)
    return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))

# ---------- рисование этикетки (по горизонтали: длина ленты x ширина ленты) ----------
def render(text, o, img_path=None):
    L, W = mm(o["length"]), mm(o["width"])
    canvas = Image.new("L", (L, W), 255)
    pad = mm(o["margin"])
    x0, x1 = pad, L - pad
    if img_path and os.path.exists(img_path):
        pic = Image.open(img_path).convert("RGBA")
        bg = Image.new("RGBA", pic.size, "white"); bg.alpha_composite(pic)
        pic = ImageOps.autocontrast(bg.convert("L"))
        h = W - 2 * pad
        pic = pic.resize((max(1, int(pic.width * h / pic.height)), h), Image.LANCZOS)
        pic = pic.convert("1").convert("L")
        if o["img_side"] == "слева":
            canvas.paste(pic, (x0, pad)); x0 += pic.width + pad
        else:
            canvas.paste(pic, (x1 - pic.width, pad)); x1 -= pic.width + pad
    lines = [s for s in text.split("\n")] or [""]
    bw, bh = max(1, x1 - x0), W - 2 * pad
    fp = o["font_path"]; stroke = 1 if o["bold"] else 0
    def layout(size):
        f = ImageFont.truetype(fp, size)
        sp = int(size * 0.15)
        boxes = [f.getbbox(s or " ", stroke_width=stroke) for s in lines]
        w = max(b[2] - b[0] for b in boxes); h = sum(f.getbbox("Ay")[3] - f.getbbox("Ay")[1] for _ in lines) + sp * (len(lines) - 1)
        return f, w, h, sp
    if o["font_size"] > 0:
        size = mm(o["font_size"])
    else:  # автоподбор размера
        lo, hi = 6, 800
        while lo < hi:
            mid = (lo + hi + 1) // 2
            _, w, h, _ = layout(mid)
            if w <= bw and h <= bh: lo = mid
            else: hi = mid - 1
        size = lo
    f, w, h, sp = layout(size)
    d = ImageDraw.Draw(canvas)
    lh = f.getbbox("Ay")[3] - f.getbbox("Ay")[1]
    y = pad + (bh - h) // 2 - f.getbbox("Ay")[1]
    for s in lines:
        b = f.getbbox(s or " ", stroke_width=stroke)
        tw = b[2] - b[0]
        x = {"слева": x0, "центр": x0 + (bw - tw) // 2, "справа": x0 + bw - tw}[o["align"]] - b[0]
        d.text((x, y), s, font=f, fill=0, stroke_width=stroke, stroke_fill=0)
        y += lh + sp
    if o["mirror"]: canvas = ImageOps.mirror(canvas)
    return canvas.convert("1")

# ---------- TSPL ----------
def tspl(img_h, o, copies):
    """img_h — горизонтальная картинка (длина x ширина). Для печати поворачиваем: ширина ленты идёт поперёк головки."""
    rot = img_h.rotate(90 if o["text_dir"] == "вдоль ленты" else 0, expand=True)
    if o["text_dir"] != "вдоль ленты":
        rot = img_h
    rot = rot.convert("1")
    w, h = rot.size
    wb = (w + 7) // 8
    if w % 8:
        pad = Image.new("1", (wb * 8, h), 1); pad.paste(rot, (0, 0)); rot = pad
    data = rot.tobytes()  # в PIL "1": 0 = чёрный, как требует BITMAP
    head = (
        f"SIZE {w / MM + o['shift']:.1f} mm,{h / MM:.1f} mm\r\n"
        + ("GAP 0 mm,0 mm\r\n" if o["gap"] == 0 else f"GAP {o['gap']} mm,0 mm\r\n")
        + f"SPEED {o['speed']}\r\nDENSITY {o['density']}\r\nDIRECTION 0\r\n"
        + f"SET RIBBON {'ON' if o['ribbon'] else 'OFF'}\r\nSET TEAR ON\r\n"
        + f"REFERENCE 0,0\r\nCLS\r\nBITMAP {mm(o['shift'])},0,{wb},{h},0,"
    ).encode()
    return head + data + f"\r\nPRINT 1,{copies}\r\n".encode()

def send_raw(printer, payload):
    import re, socket
    if re.fullmatch(r"\s*(COM\d+|/dev/\S+)\s*", printer, re.I):  # Bluetooth/USB-serial: COM-порт (115200 бод)
        import serial
        with serial.Serial(printer.strip(), 115200, timeout=10, write_timeout=30) as p:
            for i in range(0, len(payload), 1024):
                p.write(payload[i:i + 1024])
            p.flush()
        return
    m = re.fullmatch(r"\s*([\w.\-]+):?(\d+)?\s*", printer)
    if m and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", m.group(1)):  # сетевой принтер: IP[:порт], по умолчанию 9100
        with socket.create_connection((m.group(1), int(m.group(2) or 9100)), timeout=10) as c:
            c.sendall(payload)
        return
    if sys.platform != "win32":  # macOS/Linux: CUPS raw
        import subprocess, tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=".prn") as t: t.write(payload)
        subprocess.run(["lp", "-d", printer, "-o", "raw", t.name], check=True); os.unlink(t.name); return
    import win32print
    hp = win32print.OpenPrinter(printer)
    try:
        win32print.StartDocPrinter(hp, 1, ("Ribbon", None, "RAW"))
        win32print.StartPagePrinter(hp)
        win32print.WritePrinter(hp, payload)
        win32print.EndPagePrinter(hp); win32print.EndDocPrinter(hp)
    finally:
        win32print.ClosePrinter(hp)

def list_com_ports():
    try:
        from serial.tools import list_ports
        return [p.device for p in list_ports.comports()]
    except Exception:
        return []

def list_printers():
    return list_printers_os() + list_com_ports()

def list_printers_os():
    if sys.platform != "win32":
        import subprocess
        try: return subprocess.run(["lpstat", "-e"], capture_output=True, text=True).stdout.split()
        except Exception: return []
    try:
        import win32print
        return [p[2] for p in win32print.EnumPrinters(2 | 4)]
    except Exception:
        return []

# ---------- интерфейс ----------
class App(tk.Tk):
    def __init__(s):
        super().__init__(); s.title("Печать на ленте — TSC TE200")
        s.fonts = find_fonts(); s.img_path = None
        cfg = {"printer": "", "width": 25, "length": 80, "margin": 2, "font": "arial", "font_size": 0,
               "gap": 0, "speed": 3, "density": 10, "shift": 0}
        try: cfg.update(json.load(open(CFG_FILE)))
        except Exception: pass
        s.v = {k: tk.StringVar(value=str(val)) for k, val in cfg.items()}
        s.bold = tk.BooleanVar(value=False); s.mirror = tk.BooleanVar(value=False); s.ribbon = tk.BooleanVar(value=True)
        s.align = tk.StringVar(value="центр"); s.side = tk.StringVar(value="слева"); s.dir = tk.StringVar(value="вдоль ленты")
        L = ttk.Frame(s, padding=8); L.grid(row=0, column=0, sticky="n")
        R = ttk.Frame(s, padding=8); R.grid(row=0, column=1, sticky="nsew"); s.columnconfigure(1, weight=1); s.rowconfigure(0, weight=1)
        ttk.Label(L, text="Принтер: из списка (USB/драйвер/Bluetooth COM) или IP для сети.").pack(anchor="w")
        ttk.Label(L, text="Имена (одна этикетка = одна строка;\nдля двух строк на этикетке разделите знаком |):").pack(anchor="w")
        s.txt = tk.Text(L, width=32, height=10, font=("Arial", 12)); s.txt.pack(); s.txt.insert("1.0", "Анна\nМихаил|Иванов")
        s.txt.bind("<KeyRelease>", lambda e: s.preview())
        def row(label, widget):
            f = ttk.Frame(L); f.pack(fill="x", pady=1); ttk.Label(f, text=label, width=20).pack(side="left"); widget(f).pack(side="left")
        ent = lambda k, w=8: (lambda f: ttk.Entry(f, textvariable=s.v[k], width=w))
        row("Принтер:", lambda f: ttk.Combobox(f, textvariable=s.v["printer"], values=list_printers(), width=26))  # можно ввести IP принтера, например 192.168.1.50
        row("Ширина ленты, мм:", ent("width")); row("Длина этикетки, мм:", ent("length")); row("Поля, мм:", ent("margin"))
        row("Шрифт:", lambda f: ttk.Combobox(f, textvariable=s.v["font"], values=list(s.fonts), width=24))
        row("Размер шрифта, мм (0=авто):", ent("font_size"))
        row("Выравнивание:", lambda f: ttk.Combobox(f, textvariable=s.align, values=["слева", "центр", "справа"], width=10, state="readonly"))
        row("Направление текста:", lambda f: ttk.Combobox(f, textvariable=s.dir, values=["вдоль ленты", "поперёк"], width=12, state="readonly"))
        ttk.Checkbutton(L, text="Жирный", variable=s.bold, command=s.preview).pack(anchor="w")
        ttk.Checkbutton(L, text="Зеркально", variable=s.mirror, command=s.preview).pack(anchor="w")
        fi = ttk.Frame(L); fi.pack(fill="x", pady=4)
        ttk.Button(fi, text="Картинка…", command=s.pick_img).pack(side="left"); ttk.Button(fi, text="Убрать", command=s.clear_img).pack(side="left", padx=3)
        ttk.Combobox(fi, textvariable=s.side, values=["слева", "справа"], width=8, state="readonly").pack(side="left")
        ttk.Separator(L).pack(fill="x", pady=4)
        row("Зазор (0 = сплошная), мм:", ent("gap")); row("Сдвиг по головке, мм:", ent("shift"))
        row("Скорость (1-6):", ent("speed")); row("Темнота (0-15):", ent("density"))
        ttk.Checkbutton(L, text="Термотрансферная лента (фольга/ribbon)", variable=s.ribbon).pack(anchor="w")
        row("Копий каждой:", lambda f: (setattr(s, "copies", tk.StringVar(value="1")), ttk.Entry(f, textvariable=s.copies, width=8))[1])
        b = ttk.Frame(L); b.pack(fill="x", pady=6)
        ttk.Button(b, text="Печать", command=s.print_all).pack(side="left", expand=True, fill="x")
        ttk.Button(b, text="Сохранить .prn", command=s.save_prn).pack(side="left", padx=3)
        for k in ("width", "length", "margin", "font", "font_size"): s.v[k].trace_add("write", lambda *a: s.preview())
        s.align.trace_add("write", lambda *a: s.preview()); s.side.trace_add("write", lambda *a: s.preview())
        ttk.Label(R, text="Предпросчёт (как ляжет на ленту):").pack(anchor="w")
        s.cv = tk.Label(R, bg="#ddd"); s.cv.pack(fill="both", expand=True, pady=4)
        s.preview()

    def opts(s):
        f = s.v["font"].get()
        path = s.fonts.get(f) or next((p for n, p in s.fonts.items() if n.lower() == f.lower()), None) or next(iter(s.fonts.values()), None)
        if not path: raise RuntimeError("Не найдены шрифты .ttf")
        g = lambda k: float(s.v[k].get().replace(",", "."))
        return dict(width=g("width"), length=g("length"), margin=g("margin"), font_path=path, font_size=g("font_size"),
                    bold=s.bold.get(), mirror=s.mirror.get(), align=s.align.get(), img_side=s.side.get(),
                    text_dir=s.dir.get(), gap=g("gap"), shift=g("shift"), speed=int(g("speed")), density=int(g("density")),
                    ribbon=s.ribbon.get())

    def labels(s):
        return [x.replace("|", "\n") for x in s.txt.get("1.0", "end").split("\n") if x.strip()]

    def preview(s):
        try:
            o = s.opts(); ls = s.labels() or [""]
            im = render(ls[0], o, s.img_path).convert("L")
            scale = min(1.0, 760 / im.width); im = im.resize((int(im.width * scale), int(im.height * scale)))
            s.tkimg = ImageTk.PhotoImage(im); s.cv.configure(image=s.tkimg)
        except Exception:
            pass

    def pick_img(s):
        p = filedialog.askopenfilename(filetypes=[("Картинки", "*.png *.jpg *.jpeg *.bmp *.gif")])
        if p: s.img_path = p; s.preview()
    def clear_img(s): s.img_path = None; s.preview()

    def payloads(s):
        o = s.opts(); n = int(s.copies.get())
        return [tspl(render(t, o, s.img_path), o, n) for t in s.labels()]

    def save_cfg(s):
        json.dump({k: v.get() for k, v in s.v.items()}, open(CFG_FILE, "w"))

    def print_all(s):
        try:
            p = s.payloads(); pr = s.v["printer"].get()
            if not pr: return messagebox.showwarning("Принтер", "Выберите принтер (TSC TE200)")
            for d in p: send_raw(pr, d)
            s.save_cfg(); messagebox.showinfo("Готово", f"Отправлено этикеток: {len(p)}")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))
    def save_prn(s):
        p = filedialog.asksaveasfilename(defaultextension=".prn")
        if p: open(p, "wb").write(b"".join(s.payloads()))

if __name__ == "__main__":
    App().mainloop()
