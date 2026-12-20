"""Interface gráfica do Macro Mouse (Tkinter, sem dependências extras)."""

import ctypes
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from pathlib import Path
from tkinter import ttk

from pynput import keyboard as pynput_keyboard

import macro_mouse
from macro_mouse import (
    PRESETS_DIR,
    MacroRecorder,
    format_duration,
    list_presets,
    sanitize_preset_name,
)

# --------------------------------------------------------------------------- #
# Tema e escala (DIPs a 96 dpi; multiplicamos medidas de canvas por _DIP)
# --------------------------------------------------------------------------- #
BG = "#000000"
SURFACE = "#0B0B0C"
SURFACE_2 = "#151517"
SURFACE_3 = "#1F1F22"
INPUT = "#070708"
PREVIEW_BG = "#050506"
BORDER = "#26262A"
BORDER_SOFT = "#1B1B1E"
BORDER_HI = "#3A3A40"
TEXT = "#F5F5F7"
TEXT_2 = "#BDBDC6"
MUTED = "#85858E"
ACCENT = "#7869FF"
ACCENT_HOVER = "#8D82FF"
ACCENT_PRESS = "#6555E8"
ACCENT_LIGHT = "#C9C3FF"
CYAN = "#38BDF8"
ROSE = "#E63E60"
ROSE_HOVER = "#F45675"
ROSE_PRESS = "#CC3453"
EMERALD = "#19C992"
EMERALD_HOVER = "#2ADBA5"
EMERALD_PRESS = "#12AD7D"
EMERALD_DARK = "#04231A"
AMBER = "#F5B84B"
PURPLE = "#C4B5FD"
TRANSPARENT = "#010203"

_DIP = 1.0
FONTS = None
FONT_FAMILY = "Segoe UI"
FONT_MONO = "Consolas"


def S(value) -> int:
    """Escala uma medida em DIPs para pixels físicos."""
    return int(round(value * _DIP))


class Fonts:
    def __init__(self, root):
        families = set(tkfont.families(root))
        global FONT_FAMILY, FONT_MONO
        FONT_FAMILY = "Segoe UI" if "Segoe UI" in families else "Arial"
        FONT_MONO = "Cascadia Mono" if "Cascadia Mono" in families else "Consolas"

        def f(size, weight="normal", family=None, mono=False):
            return tkfont.Font(
                root=root,
                family=family or (FONT_MONO if mono else FONT_FAMILY),
                size=size,
                weight=weight,
            )

        self.title = f(19, "bold")
        self.h2 = f(14, "bold")
        self.h3 = f(11, "bold")
        self.body = f(10)
        self.body_bold = f(10, "bold")
        self.small = f(9)
        self.small_bold = f(9, "bold")
        self.tiny = f(8)
        self.tiny_bold = f(8, "bold")
        self.stat = f(16, "bold")
        self.button = f(10, "bold")
        self.button_small = f(9, "bold")
        self.mono = f(9, mono=True)
        self.mono_bold = f(9, "bold", mono=True)


def init_ui(root):
    global _DIP, FONTS
    _DIP = max(1.0, root.winfo_fpixels("1i") / 96.0)
    FONTS = Fonts(root)


# --------------------------------------------------------------------------- #
# Utilidades de cor / desenho
# --------------------------------------------------------------------------- #
def _rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def blend(c1, c2, t):
    """Interpola duas cores hex (t=0 -> c1, t=1 -> c2)."""
    t = max(0.0, min(1.0, t))
    a, b = _rgb(c1), _rgb(c2)
    return "#%02X%02X%02X" % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


PATH_STOPS = ("#38BDF8", "#7869FF", "#F472B6")


def gradient_color(t):
    t = max(0.0, min(1.0, t))
    if t <= 0.5:
        return blend(PATH_STOPS[0], PATH_STOPS[1], t * 2)
    return blend(PATH_STOPS[1], PATH_STOPS[2], (t - 0.5) * 2)


def round_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    r = max(0.0, min(float(radius), (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    kwargs.pop("outline", None)
    if r <= 0.5:
        return canvas.create_rectangle(x1, y1, x2, y2, outline="", **kwargs)
    steps = 6
    pts = []
    for cx, cy, a0, a1 in (
        (x2 - r, y1 + r, -90.0, 0.0),
        (x2 - r, y2 - r, 0.0, 90.0),
        (x1 + r, y2 - r, 90.0, 180.0),
        (x1 + r, y1 + r, 180.0, 270.0),
    ):
        for i in range(steps + 1):
            ang = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append(cx + r * math.cos(ang))
            pts.append(cy + r * math.sin(ang))
    return canvas.create_polygon(pts, outline="", **kwargs)


def draw_round_box(canvas, x1, y1, x2, y2, radius, fill, border=None, border_width=None, tags=None):
    """Desenha uma caixa arredondada com preenchimento e borda opcional."""
    extra = {"tags": tags} if tags else {}
    if border:
        bw = border_width if border_width is not None else max(1, S(1))
        round_rect(canvas, x1, y1, x2, y2, radius, fill=border, **extra)
        round_rect(canvas, x1 + bw, y1 + bw, x2 - bw, y2 - bw, max(0, radius - bw), fill=fill, **extra)
    else:
        round_rect(canvas, x1, y1, x2, y2, radius, fill=fill, **extra)


def _widget_bg(widget):
    try:
        return widget.cget("bg")
    except Exception:
        try:
            return widget.cget("background")
        except Exception:
            return SURFACE


def truncate_text(font, text, max_width):
    if font.measure(text) <= max_width:
        return text
    ellipsis = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.measure(text[:mid] + ellipsis) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ellipsis


def draw_icon(canvas, kind, cx, cy, size, color, width=None):
    """Ícones vetoriais simples desenhados diretamente no Canvas."""
    w = width if width is not None else max(2, int(round(size * 0.11)))
    s = float(size)
    if kind == "record":
        r = s * 0.33
        canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="")
    elif kind == "stop":
        r = s * 0.31
        round_rect(canvas, cx - r, cy - r, cx + r, cy + r, s * 0.1, fill=color)
    elif kind == "play":
        pts = [cx - s * 0.27, cy - s * 0.38, cx + s * 0.4, cy, cx - s * 0.27, cy + s * 0.38]
        canvas.create_polygon(pts, fill=color, outline=color, width=max(1, S(1)), joinstyle=tk.ROUND)
    elif kind == "save":
        p = s * 0.4
        canvas.create_line(
            cx - p, cy - s * 0.25, cx - s * 0.26, cy - s * 0.25,
            cx - s * 0.26, cy - s * 0.42, cx + s * 0.22, cy - s * 0.42,
            cx + p, cy - s * 0.22, cx + p, cy + p, cx - p, cy + p, cx - p, cy - s * 0.25,
            fill=color, width=w, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
        canvas.create_rectangle(cx - s * 0.2, cy - s * 0.4, cx + s * 0.12, cy - s * 0.14, outline=color, width=w)
        canvas.create_rectangle(cx - s * 0.23, cy + s * 0.08, cx + s * 0.23, cy + s * 0.4, outline=color, width=w)
    elif kind == "download":
        canvas.create_line(cx, cy - s * 0.42, cx, cy + s * 0.08, fill=color, width=w, capstyle=tk.ROUND)
        canvas.create_line(
            cx - s * 0.24, cy - s * 0.14, cx, cy + s * 0.12, cx + s * 0.24, cy - s * 0.14,
            fill=color, width=w, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
        canvas.create_line(
            cx - s * 0.42, cy + s * 0.2, cx - s * 0.42, cy + s * 0.42,
            cx + s * 0.42, cy + s * 0.42, cx + s * 0.42, cy + s * 0.2,
            fill=color, width=w, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
    elif kind == "trash":
        canvas.create_line(cx - s * 0.4, cy - s * 0.27, cx + s * 0.4, cy - s * 0.27, fill=color, width=w, capstyle=tk.ROUND)
        canvas.create_line(
            cx - s * 0.15, cy - s * 0.27, cx - s * 0.12, cy - s * 0.42,
            cx + s * 0.12, cy - s * 0.42, cx + s * 0.15, cy - s * 0.27,
            fill=color, width=w, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
        canvas.create_line(
            cx - s * 0.29, cy - s * 0.27, cx - s * 0.23, cy + s * 0.42,
            cx + s * 0.23, cy + s * 0.42, cx + s * 0.29, cy - s * 0.27,
            fill=color, width=w, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
        canvas.create_line(cx - s * 0.09, cy - s * 0.1, cx - s * 0.07, cy + s * 0.25, fill=color, width=w, capstyle=tk.ROUND)
        canvas.create_line(cx + s * 0.09, cy - s * 0.1, cx + s * 0.07, cy + s * 0.25, fill=color, width=w, capstyle=tk.ROUND)
    elif kind == "folder":
        canvas.create_line(
            cx - s * 0.44, cy - s * 0.28, cx - s * 0.12, cy - s * 0.28, cx + s * 0.02, cy - s * 0.13,
            cx + s * 0.44, cy - s * 0.13, cx + s * 0.44, cy + s * 0.34, cx - s * 0.44, cy + s * 0.34,
            cx - s * 0.44, cy - s * 0.28,
            fill=color, width=w, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
    elif kind == "refresh":
        r = s * 0.34
        canvas.create_arc(cx - r, cy - r, cx + r, cy + r, start=55, extent=280, style=tk.ARC, outline=color, width=w)
        ang = math.radians(55)
        ex, ey = cx + r * math.cos(ang), cy - r * math.sin(ang)
        # seta tangente ao final do arco
        tx, ty = math.sin(ang), math.cos(ang)
        nx, ny = -ty, tx
        hs = s * 0.25
        canvas.create_polygon(
            ex + tx * hs * 0.55, ey + ty * hs * 0.55,
            ex - tx * hs * 0.45 + nx * hs * 0.62, ey - ty * hs * 0.45 + ny * hs * 0.62,
            ex - tx * hs * 0.45 - nx * hs * 0.62, ey - ty * hs * 0.45 - ny * hs * 0.62,
            fill=color, outline=color, width=1,
        )
    elif kind == "search":
        r = s * 0.27
        ccx, ccy = cx - s * 0.1, cy - s * 0.1
        canvas.create_oval(ccx - r, ccy - r, ccx + r, ccy + r, outline=color, width=w)
        canvas.create_line(ccx + r * 0.72, ccy + r * 0.72, cx + s * 0.38, cy + s * 0.38, fill=color, width=w, capstyle=tk.ROUND)
    elif kind == "x":
        p = s * 0.3
        canvas.create_line(cx - p, cy - p, cx + p, cy + p, fill=color, width=w, capstyle=tk.ROUND)
        canvas.create_line(cx - p, cy + p, cx + p, cy - p, fill=color, width=w, capstyle=tk.ROUND)
    elif kind == "plus":
        p = s * 0.32
        canvas.create_line(cx - p, cy, cx + p, cy, fill=color, width=w, capstyle=tk.ROUND)
        canvas.create_line(cx, cy - p, cx, cy + p, fill=color, width=w, capstyle=tk.ROUND)
    elif kind == "minus":
        p = s * 0.32
        canvas.create_line(cx - p, cy, cx + p, cy, fill=color, width=w, capstyle=tk.ROUND)
    elif kind == "check":
        canvas.create_line(
            cx - s * 0.34, cy + s * 0.02, cx - s * 0.1, cy + s * 0.26, cx + s * 0.36, cy - s * 0.27,
            fill=color, width=w, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
    elif kind == "alert":
        canvas.create_line(cx, cy - s * 0.36, cx, cy + s * 0.08, fill=color, width=w, capstyle=tk.ROUND)
        r = max(1.2, s * 0.07)
        canvas.create_oval(cx - r, cy + s * 0.24 - r, cx + r, cy + s * 0.24 + r, fill=color, outline="")
    elif kind == "info":
        r = s * 0.4
        canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=w)
        canvas.create_line(cx, cy - s * 0.04, cx, cy + s * 0.23, fill=color, width=w, capstyle=tk.ROUND)
        dr = max(1.2, s * 0.065)
        canvas.create_oval(cx - dr, cy - s * 0.24 - dr, cx + dr, cy - s * 0.24 + dr, fill=color, outline="")
    elif kind == "keyboard":
        p = s * 0.42
        canvas.create_rectangle(cx - p * 1.15, cy - p * 0.7, cx + p * 1.15, cy + p * 0.7, outline=color, width=w)
        for i in (-0.55, -0.18, 0.18, 0.55):
            r = max(1, s * 0.055)
            canvas.create_rectangle(cx + p * i - r, cy - p * 0.32 - r, cx + p * i + r, cy - p * 0.32 + r, fill=color, outline="")
        canvas.create_line(cx - p * 0.45, cy + p * 0.28, cx + p * 0.45, cy + p * 0.28, fill=color, width=w, capstyle=tk.ROUND)
    elif kind == "mouse":
        mw, mh = s * 0.28, s * 0.42
        canvas.create_line(
            cx - mw, cy - mh * 0.35, cx - mw, cy - mh * 0.6, cx - mw * 0.55, cy - mh,
            cx + mw * 0.55, cy - mh, cx + mw, cy - mh * 0.6, cx + mw, cy - mh * 0.35,
            fill=color, width=w, smooth=True, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
        canvas.create_line(
            cx - mw, cy - mh * 0.35, cx - mw, cy + mh * 0.55, cx - mw * 0.5, cy + mh,
            cx + mw * 0.5, cy + mh, cx + mw, cy + mh * 0.55, cx + mw, cy - mh * 0.35,
            fill=color, width=w, smooth=True, joinstyle=tk.ROUND, capstyle=tk.ROUND,
        )
        canvas.create_line(cx, cy - mh, cx, cy - mh * 0.38, fill=color, width=w, capstyle=tk.ROUND)
        canvas.create_line(cx - s * 0.07, cy - mh * 0.66, cx + s * 0.07, cy - mh * 0.66, fill=color, width=w, capstyle=tk.ROUND)
    elif kind == "diamond":
        r = s * 0.34
        canvas.create_polygon(cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy, fill=color, outline="")


# --------------------------------------------------------------------------- #
# Botão customizado (Canvas) com ícone vetorial, hover, foco e estado ativo
# --------------------------------------------------------------------------- #
BUTTON_STYLES = {
    "primary": dict(fill=ACCENT, hover=ACCENT_HOVER, press=ACCENT_PRESS, fg="#FFFFFF", border=None),
    "record": dict(fill=ROSE, hover=ROSE_HOVER, press=ROSE_PRESS, fg="#FFFFFF", border=None),
    "play": dict(fill=EMERALD, hover=EMERALD_HOVER, press=EMERALD_PRESS, fg=EMERALD_DARK, border=None),
    "secondary": dict(fill="#1A1A1D", hover="#25252A", press="#151518", fg=TEXT, border=BORDER_HI),
    "ghost": dict(fill=None, hover="#1C1C20", press="#151518", fg=TEXT_2, hover_fg=TEXT, border=None),
    "danger_ghost": dict(fill=None, hover="#2B191C", press="#221417", fg="#FF8FA1", hover_fg="#FFB0BC", border=None),
    "chip": dict(fill=INPUT, hover="#1C1C20", press="#1A1A1D", fg=TEXT_2, hover_fg=TEXT, border=BORDER_SOFT),
    "tab": dict(fill="#101012", hover="#1C1C20", press="#1A1A1D", fg=TEXT_2, hover_fg=TEXT, border=BORDER_SOFT),
}
ACTIVE_STYLE = {
    "chip": dict(fill="#25213D", hover="#302A4F", press="#201C35", fg="#E7E3FF", border=ACCENT),
    "tab": dict(fill="#25213D", hover="#302A4F", press="#201C35", fg="#EFEDFF", border=ACCENT),
}
DISABLED_BG = "#121214"
DISABLED_BORDER = "#1D1D20"
DISABLED_FG = "#56565F"


class FlatButton(tk.Canvas):
    def __init__(
        self,
        parent,
        text="",
        command=None,
        *,
        style="secondary",
        icon=None,
        width=None,
        height=40,
        font=None,
        radius=None,
        bg=None,
        padx=16,
        icon_size=None,
        gap=8,
        icon_only=False,
        active=False,
        enabled=True,
    ):
        self._parent_bg = bg if bg is not None else _widget_bg(parent)
        super().__init__(parent, bg=self._parent_bg, highlightthickness=0, bd=0, takefocus=1, cursor="hand2")
        self._text = text
        self._command = command
        self._style_name = style
        self._icon = icon
        self._font = font or FONTS.button
        self._ch = S(height)
        self._padx = S(padx)
        self._gap = S(gap)
        self._icon_size = S(icon_size) if icon_size else int(self._ch * 0.46)
        self._radius = S(radius) if radius is not None else min(S(12), self._ch // 2)
        self._fixed_width = S(width) if width else None
        self._icon_only = icon_only
        self._active = active
        self._enabled = enabled
        self._state = "normal"
        self._focused = False
        self._cw = 1
        self._req_w = 1
        self._compute_req_width()
        self.configure(width=self._req_w, height=self._ch)
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Return>", self._on_key)
        self.bind("<space>", self._on_key)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        if not enabled:
            self.configure(cursor="arrow")
        self._redraw()

    def _compute_req_width(self):
        if self._fixed_width is not None:
            w = self._fixed_width
        elif self._icon_only and not self._text:
            w = self._ch
        else:
            tw = self._font.measure(self._text) if self._text else 0
            if self._icon and self._text:
                w = self._padx * 2 + self._icon_size + self._gap + tw
            elif self._icon:
                w = self._padx * 2 + self._icon_size
            else:
                w = self._padx * 2 + tw
        self._req_w = int(w)

    def _colors(self):
        base = BUTTON_STYLES[self._style_name]
        if self._active and self._style_name in ACTIVE_STYLE:
            base = {**base, **ACTIVE_STYLE[self._style_name]}
        fill = base["fill"] if base["fill"] is not None else self._parent_bg
        hover = base["hover"]
        press = base["press"]
        fg = base["fg"]
        if not self._enabled:
            return DISABLED_BG, (DISABLED_BORDER if base.get("border") else None), DISABLED_FG
        if self._state == "press":
            return press, base.get("border"), base.get("hover_fg", fg) if self._state == "hover" else fg
        if self._state == "hover":
            return hover, base.get("border"), base.get("hover_fg", fg)
        return fill, base.get("border"), fg

    def _redraw(self):
        w = max(1, self._cw)
        h = self._ch
        self.delete("all")
        fill, border, fg = self._colors()
        if self._focused and self._enabled:
            border = ACCENT_LIGHT
        if border:
            draw_round_box(self, 1, 1, w - 1, h - 1, self._radius, fill, border)
        else:
            round_rect(self, 1, 1, w - 1, h - 1, self._radius, fill=fill)

        show_icon = self._icon and not (self._icon_only and self._text)
        show_text = bool(self._text) and not (self._icon_only and not self._text)
        if self._icon_only and not self._text:
            show_icon = bool(self._icon)
            show_text = False
        tw = self._font.measure(self._text) if show_text else 0
        iw = self._icon_size if show_icon else 0
        gap = self._gap if (show_icon and show_text) else 0
        total = tw + iw + gap
        x = (w - total) / 2.0
        if show_icon:
            draw_icon(self, self._icon, x + iw / 2.0, h / 2.0, iw, fg)
            x += iw + gap
        if show_text:
            self.create_text(x + tw / 2.0, h / 2.0, text=self._text, fill=fg, font=self._font, anchor="center")

    def _on_configure(self, event):
        if event.width != self._cw:
            self._cw = event.width
            self._redraw()

    def _on_enter(self, _event=None):
        if self._enabled:
            self._state = "hover"
            self._redraw()

    def _on_leave(self, _event=None):
        if self._enabled:
            self._state = "normal"
            self._redraw()

    def _inside(self, event):
        return 0 <= event.x <= self._cw and 0 <= event.y <= self._ch

    def _on_press(self, event):
        if not self._enabled:
            return
        self.focus_set()
        if self._inside(event):
            self._state = "press"
            self._redraw()

    def _on_release(self, event):
        if not self._enabled:
            return
        was_press = self._state == "press"
        self._state = "hover" if self._inside(event) else "normal"
        self._redraw()
        if was_press and self._inside(event) and self._command is not None:
            self._command()

    def _on_key(self, _event=None):
        if self._enabled and self._command is not None:
            self._command()
        return "break"

    def _on_focus_in(self, _event=None):
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _event=None):
        self._focused = False
        self._redraw()

    # API pública
    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self._enabled:
            return
        self._enabled = enabled
        self._state = "normal"
        self.configure(cursor="hand2" if enabled else "arrow")
        self._redraw()

    def set_text(self, text=None, icon=None):
        if text is not None:
            self._text = text
        if icon is not None:
            self._icon = icon
        if self._fixed_width is None:
            self._compute_req_width()
            self.configure(width=self._req_w)
            self._cw = self._req_w
        self._redraw()

    def set_active(self, active):
        active = bool(active)
        if active != self._active:
            self._active = active
            self._redraw()

    def set_style(self, style):
        self._style_name = style
        self._redraw()


class Tooltip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self._job = None
        self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Unmap>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self._job = self.widget.after(450, self._show)

    def _cancel(self):
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def _show(self):
        self._job = None
        if self._tip is not None or not self.widget.winfo_exists():
            return
        try:
            px, py = self.widget.winfo_pointerx(), self.widget.winfo_pointery()
            wx, wy = self.widget.winfo_rootx(), self.widget.winfo_rooty()
            ww, wh = self.widget.winfo_width(), self.widget.winfo_height()
            if not (wx <= px < wx + ww and wy <= py < wy + wh) or not self.widget.winfo_viewable():
                return
            x = wx + ww // 2
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + S(6)
            tip = tk.Toplevel(self.widget)
            tip.overrideredirect(True)
            tip.attributes("-topmost", True)
            frame = tk.Frame(tip, bg=SURFACE_3, highlightthickness=1, highlightbackground=BORDER_HI)
            tk.Label(
                frame, text=self.text, bg=SURFACE_3, fg=TEXT, font=FONTS.small,
                padx=S(9), pady=S(4),
            ).pack()
            frame.pack()
            tip.update_idletasks()
            w = tip.winfo_reqwidth()
            x = max(S(8), min(x - w // 2, self.widget.winfo_screenwidth() - w - S(8)))
            tip.geometry(f"+{x}+{y}")
            self._tip = tip
        except Exception:
            self._tip = None

    def _hide(self, _event=None):
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


class StatusPill(tk.Canvas):
    def __init__(self, parent, height=32, bg=BG):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=S(height))
        self._ch = S(height)
        self._text = "Pronto"
        self._color = ACCENT_LIGHT
        self._pulsing = False
        self._pulse_on = True
        self._cw = 100
        self.bind("<Configure>", self._on_configure)
        self._update_size()

    def _update_size(self):
        self._cw = S(14) + S(8) + S(8) + FONTS.small_bold.measure(self._text) + S(14)
        self.configure(width=self._cw)
        self._redraw()

    def _on_configure(self, event):
        self._cw = event.width
        self._redraw()

    def _redraw(self):
        w, h = max(1, self._cw), self._ch
        self.delete("all")
        draw_round_box(self, 1, 1, w - 1, h - 1, h // 2, "#161618", "#323238")
        cx, cy, r = S(16), h / 2.0, S(4)
        if self._pulsing:
            ring_r = r + S(3.5)
            ring_col = blend("#161618", self._color, 0.75 if self._pulse_on else 0.3)
            self.create_oval(cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r, outline=ring_col, width=max(1, S(1.5)))
            dot_col = self._color if self._pulse_on else blend("#161618", self._color, 0.55)
        else:
            dot_col = self._color
        self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=dot_col, outline="")
        self.create_text(S(28), cy, text=self._text, anchor="w", fill="#E8E8EE", font=FONTS.small_bold)

    def set(self, text, color, pulsing=False):
        self._text = text
        self._color = color
        self._pulsing = pulsing
        self._pulse_on = True
        self._update_size()

    def toggle_pulse(self):
        if self._pulsing:
            self._pulse_on = not self._pulse_on
            self._redraw()


class ShortcutHint(tk.Canvas):
    """Dica visual de atalhos: teclas F8 (gravar) e F9 (parar)."""

    def __init__(self, parent, bg=BG):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=S(32))
        self._pairs = (("F8", "gravar"), ("F9", "parar"))
        self._kw = S(27)
        self._item_gap = S(6)
        self._pair_gap = S(16)
        total = 0
        for i, (key, label) in enumerate(self._pairs):
            total += self._kw + self._item_gap + FONTS.small.measure(label)
            if i < len(self._pairs) - 1:
                total += self._pair_gap
        self._cw = total + S(2)
        self.configure(width=self._cw)
        self._draw()

    def _draw(self):
        h = S(32)
        self.delete("all")
        x = 0
        for i, (key, label) in enumerate(self._pairs):
            draw_round_box(self, x + 1, S(6), x + self._kw - 1, S(26), S(6), SURFACE_2, BORDER_HI)
            self.create_text(x + self._kw / 2.0, S(16), text=key, fill=TEXT, font=FONTS.tiny_bold)
            self.create_text(x + self._kw + self._item_gap, h / 2.0, text=label, anchor="w", fill=MUTED, font=FONTS.small)
            x += self._kw + self._item_gap + FONTS.small.measure(label) + self._pair_gap


class TagChip(tk.Canvas):
    def __init__(self, parent, height=22, bg=SURFACE):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=S(height))
        self._ch = S(height)
        self._text = ""
        self._fg = TEXT_2
        self._fill = SURFACE_2
        self._border = BORDER
        self._dot = None
        self._cw = 10
        self.configure(width=self._cw)
        self._draw()

    def set(self, text, fg, fill, border, dot=None):
        self._text = text
        self._fg, self._fill, self._border, self._dot = fg, fill, border, dot
        tw = FONTS.tiny_bold.measure(text)
        dot_w = S(11) if dot else 0
        self._cw = S(10) + dot_w + tw + S(10)
        self.configure(width=self._cw)
        self._draw()

    def _draw(self):
        w, h = self._cw, self._ch
        self.delete("all")
        draw_round_box(self, 1, 1, w - 1, h - 1, h // 2, self._fill, self._border)
        x = S(10)
        if self._dot:
            r = S(3)
            cy = h / 2.0
            self.create_oval(x - r, cy - r, x + r, cy + r, fill=self._dot, outline="")
            x += S(11)
        self.create_text(x, h / 2.0, text=self._text, anchor="w", fill=self._fg, font=FONTS.tiny_bold)


class RoundedCard(tk.Canvas):
    """Cartão com cantos arredondados que hospeda um Frame interno."""

    def __init__(
        self, parent, *, fill=SURFACE, border=BORDER, radius=16, padx=18, pady=18,
        bg=None, auto=True, min_height=0,
    ):
        outer = bg if bg is not None else _widget_bg(parent)
        super().__init__(parent, bg=outer, highlightthickness=0, bd=0, width=S(10), height=S(min_height) if auto and min_height else S(140))
        self._fill, self._border = fill, border
        self._radius, self._padx, self._pady = S(radius), S(padx), S(pady)
        self._auto = auto
        self._outer_bg = outer
        self._req_height = S(min_height) if auto else 0
        self._drawn_size = (0, 0)
        self.inner = tk.Frame(self, bg=fill)
        self._win = self.create_window(self._padx, self._pady, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._on_configure)
        self.inner.bind("<Configure>", self._on_inner_configure)

    def _draw(self, w, h):
        self.delete("bg")
        draw_round_box(self, 1, 1, w - 1, h - 1, self._radius, self._fill, self._border, tags="bg")
        self.tag_lower("bg")

    def _on_configure(self, event):
        w, h = max(1, event.width), max(1, event.height)
        if (w, h) != self._drawn_size:
            self._drawn_size = (w, h)
            self._draw(w, h)
        self.coords(self._win, self._padx, self._pady)
        inner_w = max(1, w - 2 * self._padx)
        if self._auto:
            inner_h = max(1, self.inner.winfo_reqheight())
        else:
            inner_h = max(1, h - 2 * self._pady)
        self.itemconfigure(self._win, width=inner_w, height=inner_h)

    def _on_inner_configure(self, event):
        if not self._auto:
            return
        needed = event.height + 2 * self._pady
        if needed != self._req_height and needed > 0:
            self._req_height = needed
            self.configure(height=needed)


class Stepper(tk.Canvas):
    """Campo numérico com botões − / + e edição por clique no valor."""

    def __init__(
        self, parent, *, value=1, minimum=0, maximum=9999, step=1, decimals=0, unit="",
        width=126, height=38, on_change=None, bg=None,
    ):
        self._parent_bg = bg if bg is not None else _widget_bg(parent)
        super().__init__(parent, width=S(width), height=S(height), bg=self._parent_bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._cw, self._ch = S(width), S(height)
        self._btn_w = S(34)
        self.minimum, self.maximum = minimum, maximum
        self.step, self.decimals, self.unit = step, decimals, unit
        self._on_change = on_change
        self._value = self._clamp(value)
        self._hover = 0  # -1 esquerda, 1 direita, 0 neutro
        self._editing = False
        self._edit_entry = None
        self._edit_item = None
        self._edit_var = tk.StringVar()
        self.bind("<Configure>", self._on_configure)
        self.bind("<ButtonPress-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<MouseWheel>", self._on_wheel)
        self._redraw()

    # formatação
    def _clamp(self, value):
        try:
            v = float(value)
        except (TypeError, ValueError):
            v = float(self.minimum)
        v = max(self.minimum, min(self.maximum, v))
        if self.decimals == 0:
            return int(round(v))
        return round(v, self.decimals)

    def _format(self, value=None):
        v = self._value if value is None else value
        if self.decimals == 0:
            text = str(int(round(v)))
        else:
            text = f"{v:.{self.decimals}f}".replace(".", ",")
        return f"{text} {self.unit}".strip() if self.unit else text

    def _raw_edit(self):
        if self.decimals == 0:
            return str(int(self._value))
        return f"{self._value:.{self.decimals}f}".replace(".", ",")

    def get(self):
        return self._value

    def set_value(self, value, notify=False):
        new = self._clamp(value)
        changed = new != self._value
        self._value = new
        if self._editing:
            self._cancel_edit()
        self._redraw()
        if notify and changed and self._on_change:
            self._on_change(self._value)

    # desenho
    def _on_configure(self, event):
        self._cw = max(1, event.width)
        self._ch = max(1, event.height)
        self._redraw()

    def _redraw(self):
        self.delete("bg")
        self.delete("hover")
        w, h, bw = self._cw, self._ch, self._btn_w
        border = ACCENT if self._editing else BORDER
        draw_round_box(self, 1, 1, w - 1, h - 1, S(10), INPUT, border, tags="bg")
        self.create_line(bw, S(8), bw, h - S(8), fill=BORDER_SOFT, tags="bg")
        self.create_line(w - bw, S(8), w - bw, h - S(8), fill=BORDER_SOFT, tags="bg")
        can_dec = self._value > self.minimum + 1e-9
        can_inc = self._value < self.maximum - 1e-9
        if self._hover == -1 and can_dec:
            draw_round_box(self, S(4), S(4), bw - 1, h - S(4), S(7), "#1C1C20", tags="hover")
        elif self._hover == 1 and can_inc:
            draw_round_box(self, w - bw + 1, S(4), w - S(4), h - S(4), S(7), "#1C1C20", tags="hover")
        col_dec = (TEXT if self._hover == -1 else TEXT_2) if can_dec else blend(INPUT, MUTED, 0.35)
        col_inc = (TEXT if self._hover == 1 else TEXT_2) if can_inc else blend(INPUT, MUTED, 0.35)
        draw_icon(self, "minus", bw / 2.0, h / 2.0, S(15), col_dec)
        draw_icon(self, "plus", w - bw / 2.0, h / 2.0, S(15), col_inc)
        if not self._editing:
            self.create_text(w / 2.0, h / 2.0, text=self._format(), fill=TEXT, font=FONTS.body_bold, tags="bg")

    # interação
    def _zone(self, x):
        if x < self._btn_w:
            return -1
        if x > self._cw - self._btn_w:
            return 1
        return 0

    def _on_motion(self, event):
        zone = self._zone(event.x)
        cursor = "xterm" if zone == 0 else "hand2"
        try:
            self.configure(cursor=cursor)
        except tk.TclError:
            pass
        if zone != self._hover:
            self._hover = zone
            self._redraw()

    def _on_leave(self, _event=None):
        if self._hover != 0:
            self._hover = 0
            self._redraw()

    def _on_wheel(self, event):
        if self._editing:
            return "break"
        self._step_value(1 if event.delta > 0 else -1)
        return "break"

    def _step_value(self, direction):
        new = self._clamp(self._value + direction * self.step)
        if new != self._value:
            self._value = new
            self._redraw()
            if self._on_change:
                self._on_change(self._value)

    def _on_click(self, event):
        zone = self._zone(event.x)
        if self._editing:
            self._commit_edit()
        if zone == -1:
            self._step_value(-1)
        elif zone == 1:
            self._step_value(1)
        else:
            self._begin_edit()

    def _begin_edit(self):
        if self._editing:
            return
        self._editing = True
        self._edit_var.set(self._raw_edit())
        entry = tk.Entry(
            self, textvariable=self._edit_var, bg=INPUT, fg=TEXT, insertbackground=TEXT,
            relief="flat", bd=0, highlightthickness=0, justify="center", font=FONTS.body_bold,
            selectbackground=ACCENT, selectforeground="#FFFFFF",
        )
        self._edit_entry = entry
        self._edit_item = self.create_window(
            self._btn_w, self._ch / 2.0, anchor="w", width=self._cw - 2 * self._btn_w, window=entry,
        )
        entry.bind("<Return>", lambda e: (self._commit_edit(), "break")[1])
        entry.bind("<Escape>", lambda e: (self._cancel_edit(), "break")[1])
        entry.bind("<FocusOut>", lambda e: self._commit_edit())
        entry.bind("<Up>", lambda e: (self._step_value(1), "break")[1])
        entry.bind("<Down>", lambda e: (self._step_value(-1), "break")[1])
        entry.bind("<MouseWheel>", self._on_wheel)
        def validate(new_text):
            if new_text == "":
                return True
            cleaned = new_text.replace(".", ",")
            if any(ch not in "0123456789," for ch in cleaned):
                return False
            return cleaned.count(",") <= 1
        vcmd = (self.register(validate), "%P")
        entry.configure(validate="key", validatecommand=vcmd)
        self._redraw()
        entry.focus_set()
        entry.select_range(0, tk.END)
        entry.icursor(tk.END)

    def _end_edit_widget(self):
        entry = self._edit_entry
        self._editing = False
        self._edit_entry = None
        if self._edit_item is not None:
            try:
                self.delete(self._edit_item)
            except tk.TclError:
                pass
            self._edit_item = None
        if entry is not None:
            try:
                entry.destroy()
            except tk.TclError:
                pass

    def _commit_edit(self):
        if not self._editing:
            return
        raw = self._edit_var.get().strip().replace(",", ".")
        self._end_edit_widget()
        try:
            parsed = float(raw)
        except ValueError:
            parsed = None
        if parsed is not None:
            new = self._clamp(parsed)
            if new != self._value:
                self._value = new
                self._redraw()
                if self._on_change:
                    self._on_change(self._value)
                return
        self._redraw()

    def _cancel_edit(self):
        if not self._editing:
            return
        self._end_edit_widget()
        self._redraw()


class RangeSlider(tk.Canvas):
    def __init__(
        self, parent, *, minimum=0.25, maximum=3.0, value=1.0, step=0.05,
        on_change=None, bg=None, height=34,
    ):
        self._parent_bg = bg if bg is not None else _widget_bg(parent)
        super().__init__(parent, height=S(height), width=S(200), bg=self._parent_bg,
                         highlightthickness=0, bd=0, takefocus=1, cursor="hand2")
        self.minimum, self.maximum, self.step = minimum, maximum, step
        self._on_change = on_change
        self._value = self._clamp(value)
        self._dragging = False
        self._focused = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Left>", lambda e: (self._nudge(-1), "break")[1])
        self.bind("<Right>", lambda e: (self._nudge(1), "break")[1])
        self.bind("<Home>", lambda e: (self._set_from_user(self.minimum), "break")[1])
        self.bind("<End>", lambda e: (self._set_from_user(self.maximum), "break")[1])
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)

    def _clamp(self, value):
        value = max(self.minimum, min(self.maximum, float(value)))
        steps = round((value - self.minimum) / self.step)
        value = self.minimum + steps * self.step
        return round(max(self.minimum, min(self.maximum, value)), 4)

    def get(self):
        return self._value

    def set_value(self, value, notify=False):
        new = self._clamp(value)
        changed = new != self._value
        self._value = new
        self._redraw()
        if notify and changed and self._on_change:
            self._on_change(self._value)

    def _set_from_user(self, value):
        new = self._clamp(value)
        if new != self._value:
            self._value = new
            self._redraw()
            if self._on_change:
                self._on_change(self._value)

    def _nudge(self, direction):
        self._set_from_user(self._value + direction * self.step)

    def _pad(self):
        return S(11)

    def _x_to_value(self, x):
        w = max(1, self.winfo_width())
        usable = max(1, w - 2 * self._pad())
        frac = max(0.0, min(1.0, (x - self._pad()) / usable))
        return self.minimum + frac * (self.maximum - self.minimum)

    def _on_press(self, event):
        self.focus_set()
        self._dragging = True
        self._set_from_user(self._x_to_value(event.x))
        self._redraw()

    def _on_drag(self, event):
        if self._dragging:
            self._set_from_user(self._x_to_value(event.x))

    def _on_release(self, _event=None):
        self._dragging = False
        self._redraw()

    def _on_enter(self, _event=None):
        self._hover = True
        self._redraw()

    def _on_leave(self, _event=None):
        self._hover = False
        self._redraw()

    def _on_focus_in(self, _event=None):
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _event=None):
        self._focused = False
        self._redraw()

    def _redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        pad = self._pad()
        track_h = S(6)
        cy = h / 2.0
        frac = (self._value - self.minimum) / (self.maximum - self.minimum)
        tx = pad + frac * (w - 2 * pad)
        x0, x1 = pad, w - pad
        # trilho
        self.create_line(x0, cy, x1, cy, fill="#2A2A30", width=track_h, capstyle=tk.ROUND)
        if tx > x0 + 1:
            self.create_line(x0, cy, tx, cy, fill=ACCENT, width=track_h, capstyle=tk.ROUND)
        # marcas discretas
        for i in range(6):
            mx = x0 + (x1 - x0) * i / 5.0
            self.create_oval(mx - 1, cy + S(9), mx + 1, cy + S(9), fill="#3A3A42", outline="")
        # thumb
        r = S(9) if (self._hover or self._dragging) else S(8)
        if self._focused or self._dragging:
            ring = r + S(4)
            self.create_oval(tx - ring, cy - ring, tx + ring, cy + ring, outline=blend(self._parent_bg, ACCENT, 0.55), width=max(1, S(2)))
        self.create_oval(tx - r, cy - r, tx + r, cy + r, fill="#0A0A0B", outline=ACCENT, width=max(2, S(3)))
        self.create_oval(tx - S(2.5), cy - S(2.5), tx + S(2.5), cy + S(2.5), fill=ACCENT_LIGHT, outline="")


class RoundedEntry(tk.Canvas):
    """Campo de texto arredondado com placeholder, ícone de busca e botão limpar."""

    def __init__(
        self, parent, *, placeholder="", width=200, height=38, search=False,
        on_change=None, bg=None, initial="", font=None,
    ):
        self._parent_bg = bg if bg is not None else _widget_bg(parent)
        super().__init__(parent, height=S(height), width=S(width), bg=self._parent_bg, highlightthickness=0, bd=0)
        self._placeholder = placeholder
        self._search = search
        self._on_change = on_change
        self._font = font or FONTS.body
        self._cw, self._ch = S(width), S(height)
        self._left = S(36) if search else S(12)
        self._right = S(30) if search else S(12)
        self._focused = False
        self._ph_active = False
        self._entry = tk.Entry(
            self, bg=INPUT, fg=TEXT, insertbackground=TEXT, relief="flat", bd=0,
            highlightthickness=0, font=self._font, selectbackground=ACCENT, selectforeground="#FFFFFF",
        )
        self._win = self.create_window(self._left, self._ch / 2.0, anchor="w", window=self._entry)
        self.bind("<Configure>", self._on_configure)
        self.bind("<ButtonPress-1>", self._on_canvas_click)
        self._entry.bind("<FocusIn>", self._on_focus_in)
        self._entry.bind("<FocusOut>", self._on_focus_out)
        self._entry.bind("<KeyRelease>", self._on_key_release)
        if initial:
            self._entry.insert(0, initial)
            self._entry.configure(fg=TEXT)
        else:
            self._show_placeholder()
        self._sync_geometry()
        self._redraw()

    def _show_placeholder(self):
        if self._focused:
            return
        self._ph_active = True
        self._entry.delete(0, tk.END)
        if self._placeholder:
            self._entry.insert(0, self._placeholder)
        self._entry.configure(fg=MUTED)

    def _hide_placeholder(self):
        self._ph_active = False
        self._entry.delete(0, tk.END)
        self._entry.configure(fg=TEXT)

    def get(self):
        if self._ph_active:
            return ""
        return self._entry.get()

    def set_text(self, text, notify=False):
        self._ph_active = False
        self._entry.delete(0, tk.END)
        if text:
            self._entry.insert(0, text)
            self._entry.configure(fg=TEXT)
        else:
            if not self._focused:
                self._show_placeholder()
        self._redraw()
        self._entry.icursor(tk.END)
        if notify and self._on_change:
            self._on_change(self.get())

    def clear(self, notify=True):
        self.set_text("", notify=notify)
        if self._focused:
            self._entry.configure(fg=TEXT)

    def focus_entry(self):
        self._entry.focus_set()

    def select_all(self):
        self._entry.select_range(0, tk.END)
        self._entry.icursor(tk.END)

    def _sync_geometry(self):
        w = max(self._cw, 10)
        self.coords(self._win, self._left, self._ch / 2.0)
        self.itemconfigure(self._win, width=max(10, w - self._left - self._right))

    def _on_configure(self, event):
        self._cw = max(1, event.width)
        self._ch = max(1, event.height)
        self._sync_geometry()
        self._redraw()

    def _on_canvas_click(self, event):
        if self._search and self.get() and event.x >= self._cw - S(30):
            self.clear(notify=True)
            self._entry.focus_set()
            return
        self._entry.focus_set()

    def _on_focus_in(self, _event=None):
        self._focused = True
        if self._ph_active:
            self._hide_placeholder()
        self._redraw()

    def _on_focus_out(self, _event=None):
        self._focused = False
        if not self.get():
            self._show_placeholder()
        self._redraw()

    def _on_key_release(self, _event=None):
        self._redraw()
        if self._on_change:
            self._on_change(self.get())

    def _redraw(self):
        self.delete("bg")
        w, h = self._cw, self._ch
        border = ACCENT if self._focused else BORDER
        draw_round_box(self, 1, 1, w - 1, h - 1, S(10), INPUT, border, tags="bg")
        if self._search:
            draw_icon(self, "search", S(18), h / 2.0, S(15), TEXT_2 if self._focused else MUTED)
            if self.get():
                cx = w - S(16)
                cy = h / 2.0
                r = S(9)
                self.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#232327", outline="", tags="bg")
                draw_icon(self, "x", cx, cy, S(10), TEXT_2, width=max(2, S(1.5)))
        self.tag_raise(self._win)


class ScrollFrame(tk.Frame):
    def __init__(self, parent, *, bg=SURFACE):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Slim.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window(0, 0, anchor="nw", window=self.inner)
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.inner.bind("<MouseWheel>", self._on_mousewheel)
        self._vbar_visible = False

    def bind_wheel(self, widget):
        widget.bind("<MouseWheel>", self._on_mousewheel, add="+")

    def _on_scroll(self, first, last):
        self.vbar.set(first, last)
        need = not (float(first) <= 0.001 and float(last) >= 0.999)
        if need != self._vbar_visible:
            self._vbar_visible = need
            if need:
                self.vbar.grid(row=0, column=1, sticky="ns", padx=(S(5), 0))
            else:
                self.vbar.grid_remove()

    def _on_inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all") or (0, 0, 0, 0))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self._win, width=event.width)
        self.canvas.configure(scrollregion=self.canvas.bbox("all") or (0, 0, 0, 0))

    def _on_mousewheel(self, event):
        delta = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(delta * 2, "units")
        return "break"

    def scroll_to_top(self):
        self.canvas.yview_moveto(0.0)


class PresetRow(tk.Canvas):
    HEIGHT = 60

    def __init__(self, parent, meta, *, selected=False, on_select=None, on_open=None):
        self.meta = meta
        self._selected = selected
        self._hover = False
        self._on_select = on_select
        self._on_open = on_open
        self._ch = S(self.HEIGHT)
        super().__init__(parent, bg=SURFACE, height=self._ch, highlightthickness=0, bd=0, cursor="hand2")
        self._cw = 1
        self.bind("<Configure>", self._on_configure)
        self.bind("<ButtonPress-1>", self._on_click)
        self.bind("<Double-Button-1>", self._on_double)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self._redraw()

    @property
    def path(self):
        return self.meta["path"]

    def _on_configure(self, event):
        if event.width != self._cw:
            self._cw = event.width
            self._redraw()

    def _on_click(self, _event=None):
        if self._on_select:
            self._on_select(self.path)

    def _on_double(self, _event=None):
        if self._on_open:
            self._on_open(self.path)

    def _on_enter(self, _event=None):
        self._hover = True
        self._redraw()

    def _on_leave(self, _event=None):
        self._hover = False
        self._redraw()

    def set_selected(self, selected):
        selected = bool(selected)
        if selected != self._selected:
            self._selected = selected
            self._redraw()

    def _redraw(self):
        self.delete("all")
        w, h = max(1, self._cw), self._ch
        if self._selected:
            fill, border = "#22202B", ACCENT
        elif self._hover:
            fill, border = "#1A1A1D", "#303036"
        else:
            fill, border = "#111113", "#212125"
        draw_round_box(self, 1, 1, w - 1, h - 1, S(12), fill, border)
        if self._selected:
            round_rect(self, 1, S(13), S(4), h - S(13), S(2), fill=ACCENT_LIGHT)
        # ícone
        icon_box = S(34)
        ix1, iy1 = S(12), (h - icon_box) / 2.0
        tile_fill = "#2B2748" if self._selected else "#1A1A1E"
        draw_round_box(self, ix1, iy1, ix1 + icon_box, iy1 + icon_box, S(9), tile_fill)
        icon_col = ACCENT_LIGHT if self._selected else "#9A9AA6"
        if self.meta.get("valid", True):
            draw_icon(self, "play", ix1 + icon_box / 2.0 + S(1), h / 2.0, S(15), icon_col)
        else:
            draw_icon(self, "alert", ix1 + icon_box / 2.0, h / 2.0, S(16), ROSE_HOVER)
        # textos
        tx = ix1 + icon_box + S(11)
        max_text_w = max(20, w - tx - S(10))
        name = truncate_text(FONTS.body_bold, self.meta["name"], max_text_w)
        self.create_text(tx, h * 0.35, text=name, anchor="w", fill=TEXT, font=FONTS.body_bold)
        if not self.meta.get("valid", True):
            meta_text, meta_color = "Arquivo inválido", "#FF9AAA"
        else:
            count = self.meta.get("count", 0)
            dur = self.meta.get("duration", "—")
            meta_text = f"{count} eventos  ·  {dur}"
            meta_color = TEXT_2 if self._selected else MUTED
            meta_text = truncate_text(FONTS.small, meta_text, max_text_w)
        self.create_text(tx, h * 0.66, text=meta_text, anchor="w", fill=meta_color, font=FONTS.small)


def set_click_through(win):
    """Torna uma janela Toplevel transparente a cliques (Windows)."""
    try:
        win.update_idletasks()
        user32 = ctypes.windll.user32
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            get_long = user32.GetWindowLongPtrW
            set_long = user32.SetWindowLongPtrW
            get_long.restype = ctypes.c_longlong
            get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
            set_long.restype = ctypes.c_longlong
            set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong]
        else:
            get_long = user32.GetWindowLongW
            set_long = user32.SetWindowLongW
            get_long.restype = ctypes.c_long
            get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
            set_long.restype = ctypes.c_long
            set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
        user32.GetParent.restype = ctypes.c_void_p
        user32.GetParent.argtypes = [ctypes.c_void_p]
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        gwl_exstyle = -20
        flags = 0x00000020 | 0x00080000 | 0x00000080 | 0x08000000
        style = get_long(hwnd, gwl_exstyle)
        if style:
            set_long(hwnd, gwl_exstyle, style | flags)
    except Exception:
        pass


def count_stats(events):
    """Retorna (total, duração_formatada, cliques, movimentos, rolagens)."""
    if not events:
        return 0, "—", 0, 0, 0
    clicks = sum(1 for ev in events if ev.get("type") == "click" and ev.get("action", "down") == "down")
    moves = sum(1 for ev in events if ev.get("type") == "move")
    scrolls = sum(1 for ev in events if ev.get("type") == "scroll")
    return len(events), format_duration(events), clicks, moves, scrolls


class StatsStrip(tk.Canvas):
    def __init__(self, parent, height=62, bg=SURFACE):
        super().__init__(parent, bg=bg, height=S(height), highlightthickness=0, bd=0)
        self._ch = S(height)
        self._stats = [("EVENTOS", "0"), ("DURAÇÃO", "—"), ("CLIQUES", "0"), ("MOVIMENTOS", "0")]
        self._cw = 1
        self.bind("<Configure>", self._on_configure)

    def set_events(self, events):
        total, dur, clicks, moves, _scrolls = count_stats(events)
        self._stats = [
            ("EVENTOS", str(total)),
            ("DURAÇÃO", dur),
            ("CLIQUES", str(clicks)),
            ("MOVIMENTOS", str(moves)),
        ]
        self._redraw()

    def _on_configure(self, event):
        self._cw = event.width
        self._redraw()

    def _redraw(self):
        self.delete("all")
        w, h = self._cw, self._ch
        if w < 20:
            return
        gap = S(8)
        tw = (w - 3 * gap) / 4.0
        for i, (label, value) in enumerate(self._stats):
            x1 = i * (tw + gap)
            x2 = x1 + tw
            draw_round_box(self, x1, 0, x2, h, S(10), "#111113", "#222226")
            self.create_text(x1 + S(12), h * 0.35, text=value, anchor="w", fill=TEXT, font=FONTS.stat)
            self.create_text(x1 + S(12), h * 0.73, text=label, anchor="w", fill=MUTED, font=FONTS.tiny_bold)


class MapPreview(tk.Canvas):
    """Pré-visualização vetorial do caminho do mouse e dos cliques."""

    def __init__(self, parent, bg=PREVIEW_BG):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0)
        self.events = []
        self._redraw_job = None
        self.bind("<Configure>", self._schedule_redraw)

    def set_events(self, events):
        self.events = list(events or [])
        self._schedule_redraw()

    def _schedule_redraw(self, _event=None):
        if self._redraw_job is not None:
            try:
                self.after_cancel(self._redraw_job)
            except Exception:
                pass
        self._redraw_job = self.after_idle(self._redraw)

    @staticmethod
    def _xy(ev):
        x, y = ev.get("x"), ev.get("y")
        if isinstance(x, bool) or isinstance(y, bool):
            return None
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            return None
        return float(x), float(y)

    def _redraw(self):
        self._redraw_job = None
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20 or h < 20:
            return
        # grade de fundo
        step = S(34)
        for gx in range(step, w, step):
            self.create_line(gx, S(8), gx, h - S(8), fill="#171719", dash=(2, 6))
        for gy in range(step, h, step):
            self.create_line(S(8), gy, w - S(8), gy, fill="#171719", dash=(2, 6))

        pts_ev = [(i, ev, self._xy(ev)) for i, ev in enumerate(self.events) if self._xy(ev)]
        if not pts_ev:
            self._draw_empty(w, h)
            return

        xs = [p[2][0] for p in pts_ev]
        ys = [p[2][1] for p in pts_ev]
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        bw, bh = max_x - min_x, max_y - min_y

        pad = S(26)
        legend_h = S(28)
        area_w = max(10, w - 2 * pad)
        area_h = max(10, h - 2 * pad - legend_h)
        scales = []
        if bw > 0:
            scales.append(area_w / bw)
        if bh > 0:
            scales.append(area_h / bh)
        scale = min(scales) if scales else 1.0
        sx = scale if bw > 0 else 0.0
        sy = scale if bh > 0 else 0.0
        ox = pad + (area_w - bw * sx) / 2.0
        oy = pad + (area_h - bh * sy) / 2.0

        def project(x, y):
            return ox + (x - min_x) * sx, oy + (y - min_y) * sy

        times = [float(ev.get("t", 0.0)) for _, ev, _ in pts_ev]
        t0, t1 = min(times), max(times)
        span = max(t1 - t0, 1e-6)

        # trajetória com gradiente temporal
        last = None
        for _i, ev, (x, y) in pts_ev:
            px, py = project(x, y)
            typ = ev.get("type")
            if typ == "move":
                if last is not None:
                    t = (float(ev.get("t", 0.0)) - t0) / span
                    self.create_line(
                        last[0], last[1], px, py, fill=gradient_color(t),
                        width=max(2, S(2.2)), capstyle=tk.ROUND, joinstyle=tk.ROUND,
                    )
                last = (px, py)
            else:
                last = (px, py)

        # marcadores de clique / rolagem
        button_colors = {"left": "#FBBF24", "right": "#FB7185", "middle": "#38BDF8"}
        has_scroll = False
        for _i, ev, (x, y) in pts_ev:
            px, py = project(x, y)
            typ = ev.get("type")
            if typ == "click":
                if ev.get("action") == "up":
                    continue
                col = button_colors.get(ev.get("button", "left"), "#FBBF24")
                r = S(7)
                self.create_oval(px - r, py - r, px + r, py + r, fill=PREVIEW_BG, outline=col, width=max(2, S(2.2)))
                r2 = S(2.5)
                self.create_oval(px - r2, py - r2, px + r2, py + r2, fill=col, outline="")
            elif typ == "scroll":
                has_scroll = True
                r = S(5)
                self.create_polygon(px, py - r, px + r, py, px, py + r, px - r, py, fill=PURPLE, outline="")

        # início / fim
        first_ev, first_pos = pts_ev[0][1], pts_ev[0][2]
        last_ev, last_pos = pts_ev[-1][1], pts_ev[-1][2]
        fx, fy = project(*first_pos)
        lx, ly = project(*last_pos)
        r = S(5)
        self.create_oval(fx - r, fy - r, fx + r, fy + r, fill=EMERALD, outline="#06231B", width=max(1, S(2)))
        self.create_oval(lx - r, ly - r, lx + r, ly + r, fill="#F472B6", outline="#3A1025", width=max(1, S(2)))
        r2 = S(1.8)
        self.create_oval(lx - r2, ly - r2, lx + r2, ly + r2, fill="#FFFFFF", outline="")

        # legenda
        self._draw_legend(w, h, pad, has_scroll)

    def _draw_empty(self, w, h):
        cx, cy = w / 2.0, h / 2.0 - S(22)
        tile = S(72)
        draw_round_box(self, cx - tile / 2, cy - tile / 2, cx + tile / 2, cy + tile / 2, S(20), "#151517", "#2E2E34")
        # mini rota decorativa
        self.create_line(
            cx - S(18), cy + S(12), cx - S(6), cy - S(8), cx + S(8), cy + S(6), cx + S(19), cy - S(14),
            fill="#4A4A55", width=max(2, S(2)), smooth=True, capstyle=tk.ROUND,
        )
        for dx, dy, col in ((-18, 12, CYAN), (19, -14, "#F472B6")):
            r = S(3.5)
            self.create_oval(cx + dx - r, cy + dy - r, cx + dx + r, cy + dy + r, fill=col, outline="")
        r = S(26)
        self.create_oval(cx - r, cy - S(4) - r, cx + r, cy - S(4) + r, fill=PREVIEW_BG, outline="")
        draw_icon(self, "mouse", cx, cy - S(4), S(46), ACCENT_LIGHT, width=max(2, S(2.2)))
        self.create_text(cx, cy + S(60), text="Nenhuma sequência ainda", fill=TEXT_2, font=FONTS.body_bold, anchor="center")
        self.create_text(
            cx, cy + S(84), text="Grave uma macro ou carregue um preset da biblioteca.",
            fill=MUTED, font=FONTS.small, anchor="center", width=max(60, w - S(60)), justify="center",
        )

    def _draw_legend(self, w, h, pad, has_scroll):
        y = h - S(15)
        x = pad
        items = [("dot", EMERALD, "Início"), ("ring", "#FBBF24", "Cliques")]
        if has_scroll:
            items.append(("diamond", PURPLE, "Rolagem"))
        items.append(("dot", "#F472B6", "Fim"))
        for kind, col, label in items:
            tw = FONTS.tiny.measure(label)
            need = S(8) + S(5) + tw + S(14)
            if x + need > w - S(12):
                break
            if kind == "dot":
                r = S(3.5)
                self.create_oval(x + S(4) - r, y - r, x + S(4) + r, y + r, fill=col, outline="")
            elif kind == "ring":
                r = S(4)
                self.create_oval(x + S(4) - r, y - r, x + S(4) + r, y + r, outline=col, width=max(1, S(1.6)))
                self.create_oval(x + S(4.8) - r, y - S(1.2), x + S(4.8) + S(1.2), y + S(1.2), fill=col, outline="")
            else:
                r = S(3.8)
                self.create_polygon(x + S(4), y - r, x + S(4) + r, y, x + S(4), y + r, x + S(4) - r, y, fill=col, outline="")
            self.create_text(x + S(4) + S(5), y, text=label, anchor="w", fill=MUTED, font=FONTS.tiny)
            x += need


class Toast(tk.Toplevel):
    """Notificação flutuante e transitória, ancorada no canto superior direito."""

    KINDS = {
        "success": (EMERALD, "check"),
        "error": (ROSE_HOVER, "alert"),
        "info": (CYAN, "info"),
        "warning": (AMBER, "alert"),
    }

    def __init__(self, root):
        super().__init__(root)
        self.withdraw()
        self.overrideredirect(True)
        try:
            self.attributes("-topmost", True)
            self.attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            pass
        self.configure(bg=TRANSPARENT)
        self._canvas = tk.Canvas(self, bg=TRANSPARENT, highlightthickness=0, bd=0)
        self._canvas.pack(fill="both", expand=True)
        self._job = None
        self._cw, self._ch = 1, S(42)

    def show(self, message, kind="success", root=None):
        color, icon = self.KINDS.get(kind, self.KINDS["info"])
        tw = FONTS.body.measure(message)
        w = S(16) + S(24) + S(10) + tw + S(18)
        h = S(44)
        self._cw, self._ch = w, h
        self._canvas.configure(width=w, height=h)
        self._canvas.delete("all")
        draw_round_box(self._canvas, 1, 1, w - 1, h - 1, S(12), "#161618", blend("#161618", color, 0.55))
        draw_icon(self._canvas, icon, S(24), h / 2.0, S(17), color, width=max(2, S(1.8)))
        self._canvas.create_text(S(42), h / 2.0, text=message, anchor="w", fill=TEXT, font=FONTS.body)
        # posicionar próximo ao canto superior direito da janela principal
        if root is not None:
            try:
                root.update_idletasks()
                if root.state() == "normal":
                    rx, ry = root.winfo_rootx(), root.winfo_rooty()
                    rw = root.winfo_width()
                    x = rx + rw - w - S(26)
                    y = ry + S(76)
                else:
                    x = self.winfo_screenwidth() - w - S(24)
                    y = S(24)
            except tk.TclError:
                x, y = S(40), S(40)
        else:
            x, y = S(40), S(40)
        x = max(S(8), min(x, self.winfo_screenwidth() - w - S(8)))
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.deiconify()
        self.lift()
        set_click_through(self)
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.after(3200, self.hide)

    def hide(self):
        self._job = None
        try:
            self.withdraw()
        except tk.TclError:
            pass


class Hud(tk.Toplevel):
    """Pílula flutuante (clicável através) exibida durante contagem/gravação/reprodução."""

    def __init__(self, root):
        super().__init__(root)
        self.withdraw()
        self.overrideredirect(True)
        try:
            self.attributes("-topmost", True)
            self.attributes("-alpha", 0.97)
            self.attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            pass
        self.configure(bg=TRANSPARENT)
        self._canvas = tk.Canvas(self, bg=TRANSPARENT, highlightthickness=0, bd=0)
        self._canvas.pack(fill="both", expand=True)
        self._cw, self._ch = S(380), S(58)
        self._pulse = True

    def _render(self, title, subtitle, color, pulsing=True, big=None):
        w, h = self._cw, self._ch
        self._canvas.delete("all")
        draw_round_box(self._canvas, 1, 1, w - 1, h - 1, S(16), "#131315", blend("#131315", color, 0.6), border_width=max(1, S(1.5)))
        cx, cy = S(23), h / 2.0
        if pulsing:
            ring = S(9)
            self._canvas.create_oval(cx - ring, cy - ring, cx + ring, cy + ring, outline=blend("#131315", color, 0.65), width=max(1, S(2)))
        r = S(4.5)
        self._canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="")
        self._canvas.create_text(S(43), S(19), text=title, anchor="w", fill=TEXT, font=FONTS.body_bold)
        self._canvas.create_text(S(43), S(37), text=subtitle, anchor="w", fill=TEXT_2, font=FONTS.small)
        if big is not None:
            self._canvas.create_text(w - S(36), h / 2.0, text=str(big), anchor="center", fill=color, font=FONTS.title)

    def show(self, title, subtitle, color, *, pulsing=True, big=None):
        self._pulse = pulsing
        w = S(374 if big is not None else 372)
        h = S(56)
        self._cw, self._ch = w, h
        self._last_args = (title, subtitle, color, pulsing, big)
        self._canvas.configure(width=w, height=h)
        self._render(title, subtitle, color, pulsing, big)
        x = (self.winfo_screenwidth() - w) // 2
        y = S(26)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.deiconify()
        self.lift()
        set_click_through(self)

    def update(self, title, subtitle, color, *, pulsing=True):
        if not self.winfo_viewable():
            return
        self._render(title, subtitle, color, pulsing, None)

    def hide(self):
        try:
            self.withdraw()
        except tk.TclError:
            pass


class ModalBase(tk.Toplevel):
    """Janela modal sem moldura, com cantos arredondados e fundo escurecido."""

    def __init__(self, app, width, height):
        super().__init__(app.root)
        self.app = app
        self.withdraw()
        self.overrideredirect(True)
        self.configure(bg=TRANSPARENT)
        try:
            self.attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            pass
        self._cw, self._ch = S(width), S(height)
        self._overlay = None
        self.result = None
        self._closed = False
        self.canvas = tk.Canvas(self, bg=TRANSPARENT, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=SURFACE)
        self._win = self.canvas.create_window(S(22), S(20), anchor="nw", window=self.inner,
                                              width=self._cw - S(44), height=self._ch - S(40))
        self.bind("<Escape>", lambda e: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)

    def _draw_frame(self):
        w, h = self._cw, self._ch
        self.canvas.configure(width=w, height=h)
        draw_round_box(self.canvas, 1, 1, w - 1, h - 1, S(16), SURFACE, BORDER_HI, border_width=max(1, S(1.5)))

    def _position(self):
        root = self.app.root
        try:
            root.update_idletasks()
            rx, ry = root.winfo_rootx(), root.winfo_rooty()
            rw, rh = root.winfo_width(), root.winfo_height()
            if rw <= 1 or root.state() != "normal":
                rx, ry, rw, rh = 0, 0, self.winfo_screenwidth(), self.winfo_screenheight()
        except tk.TclError:
            rx, ry, rw, rh = 0, 0, self.winfo_screenwidth(), self.winfo_screenheight()
        x = rx + (rw - self._cw) // 2
        y = ry + (rh - self._ch) // 2
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = max(S(8), min(x, sw - self._cw - S(8)))
        y = max(S(8), min(y, sh - self._ch - S(44)))
        return x, y

    def _focus_first(self):
        pass

    def show(self):
        self._draw_frame()
        x, y = self._position()
        root = self.app.root
        try:
            if root.state() == "normal" and root.winfo_viewable():
                self._overlay = tk.Toplevel(root)
                self._overlay.overrideredirect(True)
                self._overlay.configure(bg="#000000")
                try:
                    self._overlay.attributes("-alpha", 0.5)
                except tk.TclError:
                    pass
                ox = root.winfo_rootx()
                oy = root.winfo_rooty()
                ow = root.winfo_width()
                oh = root.winfo_height()
                self._overlay.geometry(f"{ow}x{oh}+{ox}+{oy}")
        except tk.TclError:
            self._overlay = None
        self.geometry(f"{self._cw}x{self._ch}+{x}+{y}")
        self.deiconify()
        self.lift()
        try:
            self.transient(root)
        except tk.TclError:
            pass
        self.update_idletasks()
        if self._overlay is not None:
            try:
                self._overlay.lift(self)
            except tk.TclError:
                pass
            self.lift()
        try:
            self.wait_visibility()
        except tk.TclError:
            pass
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.app._modal_open = getattr(self.app, "_modal_open", 0) + 1
        try:
            self.focus_force()
            self.after(40, self._focus_first)
            self.wait_window(self)
        finally:
            self.app._modal_open = max(0, getattr(self.app, "_modal_open", 1) - 1)
        return self.result

    def _close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if self._overlay is not None:
            try:
                self._overlay.destroy()
            except tk.TclError:
                pass
            self._overlay = None
        try:
            self.destroy()
        except tk.TclError:
            pass

    def cancel(self):
        self.result = None
        self._close()

    def confirm(self):
        self._close()


class ConfirmDialog(ModalBase):
    def __init__(self, app, title, message, *, confirm_label="Confirmar", cancel_label="Cancelar",
                 icon="trash", icon_color=ROSE_HOVER, confirm_style="record", width=440, height=222):
        super().__init__(app, width, height)
        self._confirm_style = confirm_style
        self._confirm_label = confirm_label

        tk.Label(self.inner, text=title, bg=SURFACE, fg=TEXT, font=FONTS.h3, anchor="w").pack(fill="x")
        row = tk.Frame(self.inner, bg=SURFACE)
        row.pack(fill="both", expand=True, pady=(S(12), S(8)))
        icon_canvas = tk.Canvas(row, width=S(44), height=S(44), bg=SURFACE, highlightthickness=0, bd=0)
        icon_canvas.pack(side="left", anchor="n", padx=(0, S(12)))
        icon_canvas.create_oval(1, 1, S(43), S(43), fill=blend(SURFACE, icon_color, 0.16), outline=blend(SURFACE, icon_color, 0.45), width=max(1, S(1)))
        draw_icon(icon_canvas, icon, S(22), S(22), S(20), icon_color)
        tk.Label(
            row, text=message, bg=SURFACE, fg=TEXT_2, font=FONTS.body, justify="left", anchor="nw",
            wraplength=S(width) - S(44) - S(44) - S(12),
        ).pack(side="left", fill="both", expand=True)
        btns = tk.Frame(self.inner, bg=SURFACE)
        btns.pack(side="bottom", fill="x")
        FlatButton(btns, confirm_label, self._on_confirm, style=confirm_style, width=118, height=38, bg=SURFACE, radius=10).pack(side="right")
        FlatButton(btns, cancel_label, self.cancel, style="secondary", width=104, height=38, bg=SURFACE, radius=10).pack(side="right", padx=(0, S(10)))
        self.bind("<Return>", lambda e: self._on_confirm())

    def _focus_first(self):
        self.focus_force()

    def _on_confirm(self):
        self.result = True
        self._close()


class SaveDialog(ModalBase):
    def __init__(self, app, initial_name, existing_names):
        super().__init__(app, 446, 264)
        self._existing = set(existing_names)
        self._valid = False
        self._sanitized = ""
        self._exists = False
        self.title_lbl = tk.Label(self.inner, text="Salvar preset", bg=SURFACE, fg=TEXT, font=FONTS.h3, anchor="w")
        self.title_lbl.pack(fill="x")
        tk.Label(
            self.inner, text="Dê um nome para encontrar esta macro depois na biblioteca.",
            bg=SURFACE, fg=MUTED, font=FONTS.small, anchor="w",
        ).pack(fill="x", pady=(S(3), S(12)))
        tk.Label(self.inner, text="NOME DO PRESET", bg=SURFACE, fg=MUTED, font=FONTS.tiny_bold, anchor="w").pack(fill="x")
        self.entry = RoundedEntry(
            self.inner, placeholder="Ex: rotina_diaria", height=40, bg=SURFACE,
            on_change=lambda _v: self._validate(), initial=initial_name, font=FONTS.body,
        )
        self.entry.pack(fill="x", pady=(S(6), S(8)))
        self.hint = tk.Label(self.inner, text="", bg=SURFACE, fg=MUTED, font=FONTS.small, anchor="w", justify="left")
        self.hint.pack(fill="x")
        btns = tk.Frame(self.inner, bg=SURFACE)
        btns.pack(side="bottom", fill="x")
        self.save_btn = FlatButton(btns, "Salvar", self._submit, style="primary", width=116, height=38, bg=SURFACE, radius=10)
        self.save_btn.pack(side="right")
        FlatButton(btns, "Cancelar", self.cancel, style="secondary", width=104, height=38, bg=SURFACE, radius=10).pack(side="right", padx=(0, S(10)))
        self.bind("<Return>", lambda e: self._submit())
        self._validate()

    def _validate(self):
        raw = self.entry.get().strip()
        sanitized = sanitize_preset_name(raw)
        if not raw:
            self._valid, self._exists, self._sanitized = False, False, ""
            self.hint.configure(text="O arquivo será salvo na pasta presets.", fg=MUTED)
        elif not sanitized:
            self._valid, self._exists, self._sanitized = False, False, ""
            self.hint.configure(text="Use pelo menos uma letra ou número no nome.", fg="#FF9AAA")
        elif sanitized.lower() in self._existing:
            self._valid, self._exists, self._sanitized = True, True, sanitized
            self.hint.configure(
                text=f"Já existe “{sanitized}.json”. Salvar irá substituí-lo.",
                fg=AMBER,
            )
        else:
            self._valid, self._exists, self._sanitized = True, False, sanitized
            self.hint.configure(text=f"Arquivo: {sanitized}.json", fg="#B3B3BD")
        if self._exists:
            self.save_btn.set_style("record")
            self.save_btn.set_text("Substituir")
        else:
            self.save_btn.set_style("primary")
            self.save_btn.set_text("Salvar")
        self.save_btn.set_enabled(self._valid)

    def _focus_first(self):
        self.entry.focus_entry()
        self.entry.select_all()

    def _submit(self):
        if not self._valid:
            return
        self.result = self.entry.get().strip()
        self._close()


class MacroMouseApp:
    def __init__(self, root):
        self.root = root
        self.recorder = MacroRecorder()
        self.state = "idle"
        self.clean = True
        self.current_preset_path = None
        self.selected_preset = None
        self.presets = []
        self._preset_rows = []
        self._search_text = ""
        self._result_queue = queue.Queue()
        self._countdown_job = None
        self._countdown_mode = None
        self._countdown_left = 0
        self._snapshot = None
        self._play_loop = None
        self._closing = False
        self._pulse_counter = 0
        self._toast = None
        self._worker_thread = None
        self._hud_count = -1
        self._hud_loop = None
        self._close_deadline = 0.0
        self._hotkey_listener = None
        self._modal_open = 0

        self.repeat_value = 1
        self.speed_value = 1.0
        self.pause_value = 0.5

        self._configure_window()
        self._configure_styles()
        self.hud = Hud(root)
        self.toast = Toast(root)
        self._build_ui()
        self._bind_global()
        self.refresh_library(auto_load=True)
        self.update_session_ui()
        self._start_hotkey_listener()
        self.root.after(50, self._poll_queue)
        self.root.after(450, self._pulse_tick)

    # ------------------------------------------------------------- janela
    def _configure_window(self):
        root = self.root
        root.title("Macro Mouse")
        root.configure(bg=BG)
        try:
            root.tk.call("tk", "windowingsystem")
        except tk.TclError:
            pass
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w = min(S(1180), sw - S(50))
        h = min(S(740), sh - S(112))
        x = max(0, (sw - w) // 2)
        y = max(S(8), (sh - h) // 2 - S(14))
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.minsize(min(S(1020), sw - S(30)), min(S(660), sh - S(90)))
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(2, weight=1)
        icon_path = macro_mouse.resource_path("assets", "icon.ico")
        if icon_path.exists():
            try:
                # No Tk 9, iconbitmap(default=...) não aplica WM_SETICON na janela;
                # o caminho direto (sem default) define o ícone da janela/tarefa.
                root.iconbitmap(str(icon_path))
            except tk.TclError:
                pass
        png_icon = macro_mouse.resource_path("assets", "icon.png")
        if png_icon.exists():
            try:
                self._window_icon = tk.PhotoImage(file=str(png_icon))
                root.iconphoto(False, self._window_icon)
            except tk.TclError:
                pass
        self._apply_dark_titlebar()

    def _apply_dark_titlebar(self):
        try:
            root = self.root
            root.update_idletasks()
            user32 = ctypes.windll.user32
            dwm = ctypes.windll.dwmapi
            user32.GetParent.restype = ctypes.c_void_p
            user32.GetParent.argtypes = [ctypes.c_void_p]
            hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
            on = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(20), ctypes.byref(on), ctypes.sizeof(on))
            caption = ctypes.c_int(0x00000000)  # preto
            border = ctypes.c_int(0x002A2626)   # #26262A
            text = ctypes.c_int(0x00F7F5F5)     # #F5F5F7
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(35), ctypes.byref(caption), ctypes.sizeof(caption))
            try:
                dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(34), ctypes.byref(border), ctypes.sizeof(border))
                dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(36), ctypes.byref(text), ctypes.sizeof(text))
            except Exception:
                pass
        except Exception:
            pass

    def _configure_styles(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.layout("Slim.Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {
                "sticky": "ns",
                "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
            }),
        ])
        style.configure(
            "Slim.Vertical.TScrollbar", troughcolor=SURFACE, background="#3A3A40",
            bordercolor=SURFACE, lightcolor="#3A3A40", darkcolor="#3A3A40",
            gripcount=0, relief="flat", width=max(6, S(7)), arrowsize=1,
        )
        style.map("Slim.Vertical.TScrollbar", background=[("active", "#50505A"), ("pressed", ACCENT)])
        style.configure(
            "Events.Treeview", background=PREVIEW_BG, fieldbackground=PREVIEW_BG,
            foreground=TEXT_2, font=FONTS.small, rowheight=S(27), borderwidth=0, relief="flat",
        )
        style.map("Events.Treeview", background=[("selected", "#28243C")], foreground=[("selected", TEXT)])
        style.configure(
            "Events.Treeview.Heading", background="#171719", foreground=MUTED,
            font=FONTS.tiny_bold, relief="flat", borderwidth=0, padding=(S(8), S(7)),
        )
        style.map("Events.Treeview.Heading", background=[("active", "#1F1F23")], foreground=[("active", TEXT_2)])
        style.layout("Events.Treeview", [("Events.Treeview.treearea", {"sticky": "nswe"})])

    # ---------------------------------------------------------------- layout
    def _build_ui(self):
        root = self.root
        # Cabeçalho
        self.header = tk.Frame(root, bg=BG, height=S(68))
        self.header.grid(row=0, column=0, sticky="ew", padx=S(24), pady=(S(14), S(10)))
        self.header.grid_propagate(False)
        self.header.grid_columnconfigure(1, weight=1)
        logo = tk.Canvas(self.header, width=S(42), height=S(42), bg=BG, highlightthickness=0, bd=0)
        logo.grid(row=0, column=0, rowspan=2, sticky="w")
        draw_round_box(logo, 1, 1, S(41), S(41), S(12), ACCENT, "#978CFF")
        draw_icon(logo, "mouse", S(21), S(21), S(25), "#FFFFFF", width=max(2, S(2)))
        logo.create_oval(S(30), S(7), S(36), S(13), fill=CYAN, outline="")
        tk.Label(self.header, text="Macro Mouse", bg=BG, fg=TEXT, font=FONTS.title, anchor="w").grid(
            row=0, column=1, sticky="sw", padx=(S(12), 0))
        tk.Label(self.header, text="Gravador e reprodutor de macros", bg=BG, fg=MUTED, font=FONTS.small, anchor="w").grid(
            row=1, column=1, sticky="nw", padx=(S(12), 0), pady=(S(1), 0))
        right = tk.Frame(self.header, bg=BG)
        right.grid(row=0, column=2, rowspan=2, sticky="e")
        ShortcutHint(right, bg=BG).pack(side="left", padx=(0, S(16)))
        self.status_pill = StatusPill(right, height=32, bg=BG)
        self.status_pill.pack(side="left")

        tk.Frame(root, bg=BORDER_SOFT, height=1).grid(row=1, column=0, sticky="ew", padx=S(24))

        # Corpo
        self.body = tk.Frame(root, bg=BG)
        self.body.grid(row=2, column=0, sticky="nsew", padx=S(22), pady=(S(14), S(10)))
        self.body.grid_rowconfigure(0, weight=1)
        self.body.grid_columnconfigure(0, minsize=S(286), weight=0)
        self.body.grid_columnconfigure(1, weight=1)

        self._build_sidebar()
        self._build_main()

        # Rodapé
        footer = tk.Frame(root, bg=BG)
        footer.grid(row=3, column=0, sticky="ew", padx=S(24), pady=(0, S(10)))
        tk.Label(footer, text="F8 inicia a gravação em qualquer lugar  ·  F9 interrompe gravação e reprodução.", bg=BG, fg=MUTED, font=FONTS.tiny, anchor="w").pack(side="left")
        tk.Label(footer, text="Fail-safe: mouse no canto superior esquerdo cancela a reprodução.", bg=BG, fg=MUTED, font=FONTS.tiny, anchor="e").pack(side="right")

    def _build_sidebar(self):
        self.sidebar_card = RoundedCard(self.body, auto=False, padx=16, pady=16, bg=BG, radius=16)
        self.sidebar_card.grid(row=0, column=0, sticky="nsew")
        inner = self.sidebar_card.inner

        head = tk.Frame(inner, bg=SURFACE)
        head.pack(fill="x")
        title_row = tk.Frame(head, bg=SURFACE)
        title_row.pack(side="left", fill="x", expand=True)
        tk.Label(title_row, text="Presets", bg=SURFACE, fg=TEXT, font=FONTS.h2).pack(side="left")
        self.count_badge = TagChip(title_row, height=20, bg=SURFACE)
        self.count_badge.pack(side="left", padx=(S(8), 0))
        self.count_badge.set("0", TEXT_2, SURFACE_2, BORDER)
        self.refresh_btn = FlatButton(head, command=self.refresh_library_clicked, style="ghost", icon="refresh",
                                      width=30, height=30, padx=0, bg=SURFACE, radius=8, icon_size=15, icon_only=True)
        self.refresh_btn.pack(side="right")
        Tooltip(self.refresh_btn, "Atualizar lista de presets")
        tk.Label(inner, text="Macros salvas na biblioteca", bg=SURFACE, fg=MUTED, font=FONTS.small, anchor="w").pack(
            fill="x", pady=(S(2), 0))

        self.search = RoundedEntry(inner, placeholder="Buscar presets...", search=True, height=38,
                                   on_change=self._on_search_change, bg=SURFACE)
        self.search.pack(fill="x", pady=(S(12), S(10)))

        list_wrap = tk.Frame(inner, bg=SURFACE)
        list_wrap.pack(fill="both", expand=True)
        self.scroll = ScrollFrame(list_wrap, bg=SURFACE)
        self.scroll.pack(fill="both", expand=True)

        self.load_btn = FlatButton(inner, "Carregar preset", self.load_selected_preset, style="primary", icon="download",
                                   height=40, bg=SURFACE, radius=10, icon_size=16)
        self.load_btn.pack(fill="x", pady=(S(12), S(8)))
        row = tk.Frame(inner, bg=SURFACE)
        row.pack(fill="x")
        self.delete_btn = FlatButton(row, "Excluir", self.delete_selected_preset, style="danger_ghost", icon="trash",
                                     width=122, height=36, padx=6, gap=6, bg=SURFACE, radius=9,
                                     font=FONTS.button_small, icon_size=14)
        self.delete_btn.pack(side="left")
        self.folder_btn = FlatButton(row, "Abrir pasta", self.open_presets_folder, style="ghost", icon="folder",
                                     width=122, height=36, padx=6, gap=6, bg=SURFACE, radius=9,
                                     font=FONTS.button_small, icon_size=14)
        self.folder_btn.pack(side="left", padx=(S(8), 0))

    def _build_main(self):
        main = tk.Frame(self.body, bg=BG)
        main.grid(row=0, column=1, sticky="nsew", padx=(S(16), 0))
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        # ---- Cartão da sessão
        self.session_card = RoundedCard(main, auto=True, padx=20, pady=15, bg=BG, radius=16)
        self.session_card.grid(row=0, column=0, sticky="ew")
        s = self.session_card.inner
        top = tk.Frame(s, bg=SURFACE)
        top.pack(fill="x")
        left = tk.Frame(top, bg=SURFACE)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="SESSÃO ATUAL", bg=SURFACE, fg=ACCENT_LIGHT, font=FONTS.tiny_bold, anchor="w").pack(fill="x")
        name_row = tk.Frame(left, bg=SURFACE)
        name_row.pack(fill="x", pady=(S(1), 0))
        self.name_lbl = tk.Label(name_row, text="Nenhuma macro", bg=SURFACE, fg=TEXT, font=FONTS.h2, anchor="w")
        self.name_lbl.pack(side="left")
        self.session_chip = TagChip(name_row, height=22, bg=SURFACE)
        self.session_chip.pack(side="left", padx=(S(10), 0), pady=(S(2), 0))
        self.meta_lbl = tk.Label(top, text="", bg=SURFACE, fg=MUTED, font=FONTS.small, anchor="ne", justify="right")
        self.meta_lbl.pack(side="right", anchor="n", pady=(S(16), 0))

        self.stats = StatsStrip(s, height=60, bg=SURFACE)
        self.stats.pack(fill="x", pady=(S(11), S(13)))

        actions = tk.Frame(s, bg=SURFACE)
        actions.pack(fill="x")
        self.record_btn = FlatButton(actions, "Gravar macro · F8", self.start_recording_clicked, style="record", icon="record",
                                     width=188, height=42, bg=SURFACE, radius=11, icon_size=16)
        self.record_btn.pack(side="left")
        Tooltip(self.record_btn, "Clique ou pressione F8 em qualquer lugar para iniciar a gravação")
        self.play_btn = FlatButton(actions, "Reproduzir", self.start_playback_clicked, style="play", icon="play",
                                   width=150, height=42, bg=SURFACE, radius=11, icon_size=15)
        self.play_btn.pack(side="left", padx=(S(10), 0))
        self.clear_btn = FlatButton(actions, "Limpar", self.clear_current, style="ghost", icon="x",
                                    width=94, height=42, bg=SURFACE, radius=10, icon_size=13, font=FONTS.button_small)
        self.clear_btn.pack(side="right")
        self.save_btn = FlatButton(actions, "Salvar preset", self.save_current_preset, style="secondary", icon="save",
                                   width=150, height=42, bg=SURFACE, radius=11, icon_size=15, font=FONTS.button_small)
        self.save_btn.pack(side="right", padx=(0, S(8)))

        # ---- Área inferior
        bottom = tk.Frame(main, bg=BG)
        bottom.grid(row=1, column=0, sticky="nsew", pady=(S(12), 0))
        bottom.grid_rowconfigure(0, weight=1)
        bottom.grid_columnconfigure(0, minsize=S(316), weight=0)
        bottom.grid_columnconfigure(1, weight=1)

        self._build_settings(bottom)
        self._build_preview(bottom)

    def _build_settings(self, parent):
        self.settings_card = RoundedCard(parent, auto=False, padx=17, pady=15, bg=BG, radius=16)
        self.settings_card.grid(row=0, column=0, sticky="nsew", padx=(0, S(12)))
        c = self.settings_card.inner
        tk.Label(c, text="Reprodução", bg=SURFACE, fg=TEXT, font=FONTS.h2, anchor="w").pack(fill="x")
        tk.Label(c, text="Ajustes aplicados ao iniciar a macro.", bg=SURFACE, fg=MUTED, font=FONTS.small, anchor="w").pack(
            fill="x", pady=(S(1), 0))

        # Repetições
        row = tk.Frame(c, bg=SURFACE)
        row.pack(fill="x", pady=(S(12), 0))
        labels = tk.Frame(row, bg=SURFACE)
        labels.pack(side="left", fill="x", expand=True)
        tk.Label(labels, text="Repetições", bg=SURFACE, fg=TEXT, font=FONTS.body_bold, anchor="w").pack(fill="x")
        tk.Label(labels, text="0 = repetir até parar (F9)", bg=SURFACE, fg=MUTED, font=FONTS.tiny, anchor="w").pack(fill="x")
        self.repeat_stepper = Stepper(row, value=self.repeat_value, minimum=0, maximum=9999, step=1,
                                      width=112, height=38, on_change=self._on_repeat_change, bg=SURFACE)
        self.repeat_stepper.pack(side="right")

        # Velocidade
        vhead = tk.Frame(c, bg=SURFACE)
        vhead.pack(fill="x", pady=(S(10), 0))
        tk.Label(vhead, text="Velocidade", bg=SURFACE, fg=TEXT, font=FONTS.body_bold, anchor="w").pack(side="left")
        self.speed_lbl = tk.Label(vhead, text="1,00x", bg=SURFACE, fg=ACCENT_LIGHT, font=FONTS.small_bold, anchor="e")
        self.speed_lbl.pack(side="right")
        self.slider = RangeSlider(c, minimum=0.25, maximum=3.0, value=self.speed_value, step=0.05,
                                  on_change=self._on_speed_change, bg=SURFACE, height=32)
        self.slider.pack(fill="x", pady=(S(2), 0))
        chips = tk.Frame(c, bg=SURFACE)
        chips.pack(fill="x", pady=(S(2), 0))
        self.speed_chips = []
        for i, value in enumerate((0.5, 1.0, 1.5, 2.0)):
            label = (f"{value:.1f}".replace(".", ",") if value != int(value) else str(int(value))) + "x"
            btn = FlatButton(chips, label, command=lambda v=value: self._set_speed(v), style="chip",
                             width=64, height=27, padx=4, bg=SURFACE, radius=14, font=FONTS.button_small)
            btn.pack(side="left", padx=(0, S(6)) if i < 3 else 0)
            self.speed_chips.append((value, btn))

        # Pausa
        prow = tk.Frame(c, bg=SURFACE)
        prow.pack(fill="x", pady=(S(11), 0))
        plabels = tk.Frame(prow, bg=SURFACE)
        plabels.pack(side="left", fill="x", expand=True)
        tk.Label(plabels, text="Pausa entre repetições", bg=SURFACE, fg=TEXT, font=FONTS.body_bold, anchor="w").pack(fill="x")
        tk.Label(plabels, text="Antes de cada novo ciclo", bg=SURFACE, fg=MUTED, font=FONTS.tiny, anchor="w").pack(fill="x")
        self.pause_stepper = Stepper(prow, value=self.pause_value, minimum=0.0, maximum=60.0, step=0.1, decimals=1,
                                     unit="s", width=112, height=38, on_change=self._on_pause_change, bg=SURFACE)
        self.pause_stepper.pack(side="right")

        # Dica
        info = RoundedCard(c, fill="#111113", border="#2A2A30", radius=11, padx=11, pady=9, bg=SURFACE, auto=True)
        info.pack(side="bottom", fill="x", pady=(S(8), 0))
        ib = info.inner
        ic = tk.Canvas(ib, width=S(20), height=S(20), bg="#111113", highlightthickness=0, bd=0)
        ic.pack(side="left", anchor="n", padx=(0, S(8)))
        draw_icon(ic, "keyboard", S(10), S(10), S(17), CYAN, width=max(2, S(1.6)))
        tk.Label(
            ib, text="F8 inicia a gravação. Durante a gravação ou reprodução, pressione F9 para interromper.",
            bg="#111113", fg="#B3B3BD", font=FONTS.tiny, justify="left", anchor="w", wraplength=S(206),
        ).pack(side="left", fill="x", expand=True)

    def _build_preview(self, parent):
        self.preview_card = RoundedCard(parent, auto=False, padx=17, pady=15, bg=BG, radius=16)
        self.preview_card.grid(row=0, column=1, sticky="nsew")
        p = self.preview_card.inner
        head = tk.Frame(p, bg=SURFACE)
        head.pack(fill="x")
        tk.Label(head, text="Pré-visualização", bg=SURFACE, fg=TEXT, font=FONTS.h2, anchor="w").pack(side="left")
        tabs = tk.Frame(head, bg=SURFACE)
        tabs.pack(side="right")
        self.tab_map = FlatButton(tabs, "Mapa", lambda: self.switch_view("map"), style="tab", width=76, height=29,
                                  padx=4, bg=SURFACE, radius=15, font=FONTS.button_small, active=True)
        self.tab_map.pack(side="left")
        self.tab_events = FlatButton(tabs, "Eventos", lambda: self.switch_view("events"), style="tab", width=88, height=29,
                                     padx=4, bg=SURFACE, radius=15, font=FONTS.button_small)
        self.tab_events.pack(side="left", padx=(S(6), 0))

        self.preview_body = tk.Frame(p, bg=PREVIEW_BG, highlightthickness=1, highlightbackground=BORDER_SOFT,
                                     highlightcolor=BORDER_SOFT)
        self.preview_body.pack(fill="both", expand=True, pady=(S(11), 0))
        self.map_preview = MapPreview(self.preview_body, bg=PREVIEW_BG)
        self.map_preview.pack(fill="both", expand=True)

        self.tree_frame = tk.Frame(self.preview_body, bg=PREVIEW_BG)
        self.tree = ttk.Treeview(self.tree_frame, columns=("idx", "time", "type", "details"), show="headings",
                                 style="Events.Treeview", selectmode="browse")
        for col, label, width, stretch, anchor in (
            ("idx", "#", 48, False, "e"),
            ("time", "TEMPO", 84, False, "w"),
            ("type", "TIPO", 98, False, "w"),
            ("details", "DETALHES", 210, True, "w"),
        ):
            self.tree.heading(col, text=label, anchor=anchor)
            self.tree.column(col, width=S(width), minwidth=S(40), stretch=stretch, anchor=anchor)
        self.tree.tag_configure("move", foreground=TEXT_2)
        self.tree.tag_configure("click", foreground="#FFD58A")
        self.tree.tag_configure("scroll", foreground=PURPLE)
        self.tree.tag_configure("other", foreground=MUTED)
        self.tree_vbar = ttk.Scrollbar(self.tree_frame, orient="vertical", command=self.tree.yview,
                                       style="Slim.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=self.tree_vbar.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(S(6), 0), pady=S(6))
        self.tree_vbar.pack(side="right", fill="y", padx=(S(2), S(4)), pady=S(6))
        self.current_view = "map"

    def _bind_global(self):
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<F5>", lambda e: self.refresh_library_clicked())
        self.root.bind("<Control-s>", lambda e: self.save_current_preset() if self.state == "idle" else None)
        self.root.bind("<Control-l>", lambda e: self.load_selected_preset() if self.state == "idle" else None)


    # ------------------------------------------------------------ biblioteca
    def _load_presets_meta(self):
        metas = []
        for path in list_presets():
            meta = {"path": path, "file_name": path.name, "name": path.stem, "count": 0,
                    "duration": "—", "valid": True, "created_at": None, "mtime": 0.0}
            try:
                meta["mtime"] = path.stat().st_mtime
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("events"), list):
                    raise ValueError("formato inválido")
                events = data["events"]
                meta["name"] = str(data.get("name") or path.stem)
                meta["count"] = len(events)
                meta["duration"] = format_duration(events)
                meta["created_at"] = data.get("created_at")
            except Exception:
                meta["valid"] = False
            metas.append(meta)
        metas.sort(key=lambda m: (not m["valid"], m["name"].lower()))
        return metas

    def refresh_library(self, auto_load=False, select=None):
        previous = select if select is not None else (None if auto_load else self.selected_preset)
        self.presets = self._load_presets_meta()
        self.count_badge.set(str(len(self.presets)), TEXT_2, SURFACE_2, BORDER)
        paths = {m["path"] for m in self.presets}
        self.selected_preset = previous if previous in paths else None

        if auto_load and self.presets:
            valid = [m for m in self.presets if m["valid"]] or self.presets
            newest = max(valid, key=lambda m: m["mtime"])
            self.selected_preset = newest["path"]
            self._load_preset(newest["path"], silent=True, keep_selection=True)

        self._rebuild_preset_rows()
        self.update_sidebar_buttons()

    def refresh_library_clicked(self):
        if self.state != "idle":
            return
        self.refresh_library(select=self.selected_preset)
        self.show_toast("Biblioteca atualizada.", "info")

    def _on_search_change(self, text):
        self._search_text = (text or "").strip()
        self._rebuild_preset_rows()
        self.scroll.scroll_to_top()

    def _rebuild_preset_rows(self):
        inner = self.scroll.inner
        for child in inner.winfo_children():
            child.destroy()
        self._preset_rows = []
        query = self._search_text.lower()
        filtered = []
        for meta in self.presets:
            hay = (meta["name"] + " " + meta["file_name"]).lower()
            if not query or query in hay:
                filtered.append(meta)
        if not filtered:
            self._build_empty_library(bool(self.presets))
            return
        for meta in filtered:
            row = PresetRow(inner, meta, selected=(meta["path"] == self.selected_preset),
                            on_select=self._on_preset_row_select, on_open=self._on_preset_row_open)
            row.pack(fill="x", padx=(0, S(2)), pady=S(3))
            self.scroll.bind_wheel(row)
            self._preset_rows.append(row)

    def _build_empty_library(self, searching):
        wrap = tk.Frame(self.scroll.inner, bg=SURFACE)
        wrap.pack(fill="both", expand=True, pady=(S(34), 0))
        cv = tk.Canvas(wrap, width=S(58), height=S(58), bg=SURFACE, highlightthickness=0, bd=0)
        cv.pack()
        cv.create_oval(S(4), S(4), S(54), S(54), fill="#17171A", outline="#2E2E34")
        draw_icon(cv, "search" if searching else "folder", S(29), S(29), S(23), "#8B8B96", width=max(2, S(1.8)))
        title = "Nada encontrado" if searching else "Nenhum preset salvo"
        hint = ("Tente buscar por outro nome." if searching
                else "Grave uma macro e clique em “Salvar preset” para começar.")
        tk.Label(wrap, text=title, bg=SURFACE, fg=TEXT_2, font=FONTS.body_bold).pack(pady=(S(10), S(3)))
        lbl = tk.Label(wrap, text=hint, bg=SURFACE, fg=MUTED, font=FONTS.small, justify="center", wraplength=S(200))
        lbl.pack()
        for widget in (wrap, cv, lbl):
            self.scroll.bind_wheel(widget)

    def _on_preset_row_select(self, path):
        if self.state != "idle":
            return
        self.selected_preset = path
        for row in self._preset_rows:
            row.set_selected(row.path == path)
        self.update_sidebar_buttons()

    def _on_preset_row_open(self, path):
        if self.state != "idle":
            return
        self._on_preset_row_select(path)
        self.load_selected_preset()

    def _suggest_preset_name(self):
        existing = {p.stem.lower() for p in list_presets()}
        index = 1
        while f"macro_{index}".lower() in existing:
            index += 1
        return f"macro_{index}"

    def load_selected_preset(self):
        if self.state != "idle" or self.selected_preset is None:
            return
        self._load_preset(self.selected_preset, silent=False)

    def _load_preset(self, path, silent=False, keep_selection=False):
        try:
            self.recorder.load_preset(path)
        except ValueError as exc:
            self.show_toast(str(exc), "error")
            return False
        self.current_preset_path = path
        self.clean = True
        self.selected_preset = path
        if not keep_selection:
            for row in self._preset_rows:
                row.set_selected(row.path == path)
        self.update_session_ui()
        if not silent:
            self.show_toast(f"Preset “{self.recorder.preset_name}” carregado.", "success")
        return True

    def save_current_preset(self):
        if self.state != "idle" or not self.recorder.events:
            return
        existing = {p.stem.lower() for p in list_presets()}
        initial = self.recorder.preset_name or self._suggest_preset_name()
        dlg = SaveDialog(self, initial, existing)
        raw = dlg.show()
        if not raw:
            return
        try:
            path = self.recorder.save_preset(raw)
        except (ValueError, OSError) as exc:
            self.show_toast(f"Não foi possível salvar: {exc}", "error")
            return
        self.current_preset_path = path
        self.clean = True
        self.selected_preset = path
        self._search_text = ""
        self.search.set_text("", notify=False)
        self.refresh_library(select=path)
        self.update_session_ui()
        self.show_toast(f"Preset “{self.recorder.preset_name}” salvo.", "success")

    def delete_selected_preset(self):
        if self.state != "idle" or self.selected_preset is None:
            return
        path = self.selected_preset
        meta = next((m for m in self.presets if m["path"] == path), None)
        name = meta["name"] if meta else path.stem
        dlg = ConfirmDialog(
            self, "Excluir preset?",
            f"O preset “{name}” será removido da biblioteca. Esta ação não pode ser desfeita.",
            confirm_label="Excluir", cancel_label="Cancelar", icon="trash", icon_color=ROSE_HOVER,
        )
        if not dlg.show():
            return
        try:
            path.unlink()
        except OSError as exc:
            self.show_toast(f"Não foi possível excluir: {exc}", "error")
            return
        if self.current_preset_path == path:
            self.current_preset_path = None
            self.clean = False
            self.update_session_ui()
        self.selected_preset = None
        self.refresh_library()
        self.show_toast("Preset excluído.", "info")

    def open_presets_folder(self):
        try:
            PRESETS_DIR.mkdir(parents=True, exist_ok=True)
            if hasattr(os, "startfile"):
                os.startfile(str(PRESETS_DIR))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(PRESETS_DIR)])
            else:
                subprocess.Popen(["xdg-open", str(PRESETS_DIR)])
        except Exception as exc:
            self.show_toast(f"Não foi possível abrir a pasta: {exc}", "error")

    def clear_current(self):
        if self.state != "idle" or not self.recorder.events:
            return
        dlg = ConfirmDialog(
            self, "Limpar sessão?",
            "A sequência atual será removida da sessão. Os presets salvos não serão afetados.",
            confirm_label="Limpar", cancel_label="Cancelar", icon="trash", icon_color=AMBER,
            confirm_style="record",
        )
        if not dlg.show():
            return
        self.recorder.clear()
        self.current_preset_path = None
        self.clean = True
        self.update_session_ui()
        self.show_toast("Sessão limpa.", "info")

    # ------------------------------------------------------------- sessão/UI
    def _on_repeat_change(self, value):
        self.repeat_value = int(value)

    def _on_pause_change(self, value):
        self.pause_value = float(value)

    def _on_speed_change(self, value):
        self.speed_value = float(value)
        self._refresh_speed_widgets()

    def _set_speed(self, value):
        self.slider.set_value(value, notify=False)
        self._on_speed_change(self.slider.get())

    def _refresh_speed_widgets(self):
        self.speed_lbl.configure(text=f"{self.speed_value:.2f}".replace(".", ",") + "x")
        for value, btn in self.speed_chips:
            btn.set_active(abs(value - self.speed_value) < 0.001)

    @staticmethod
    def _fmt_time(seconds):
        return f"{float(seconds):.2f}".replace(".", ",") + " s"

    @staticmethod
    def _describe_event(ev):
        typ = ev.get("type", "?")
        x, y = ev.get("x", 0), ev.get("y", 0)
        if typ == "move":
            return "Movimento", f"→ ({x}, {y})"
        if typ == "click":
            btn = {"left": "Esquerdo", "right": "Direito", "middle": "Meio"}.get(ev.get("button"), "Esquerdo")
            act = "pressionado" if ev.get("action") == "down" else "solto"
            return "Clique", f"{btn} {act} em ({x}, {y})"
        if typ == "scroll":
            dy = int(ev.get("dy", 0) or 0)
            direction = "↑" if dy > 0 else ("↓" if dy < 0 else "↕")
            return "Rolagem", f"{direction} {abs(dy)} em ({x}, {y})"
        return str(typ), f"({x}, {y})"

    def _populate_events_tree(self):
        tree = self.tree
        tree.delete(*tree.get_children())
        for idx, ev in enumerate(self.recorder.events, 1):
            typ = ev.get("type")
            type_label, desc = self._describe_event(ev)
            tag = typ if typ in ("move", "click", "scroll") else "other"
            tree.insert("", "end", values=(idx, self._fmt_time(ev.get("t", 0.0)), type_label, desc), tags=(tag,))

    def update_session_ui(self):
        events = self.recorder.events
        has = bool(events)
        if not has:
            name = "Nenhuma macro"
        elif self.recorder.preset_name:
            name = self.recorder.preset_name
        else:
            name = "Macro sem título"
        self.name_lbl.configure(text=name)

        if not has:
            self.session_chip.set("Vazia", MUTED, SURFACE_2, BORDER, None)
            meta = ""
        elif self.clean:
            self.session_chip.set("Salva", "#7CE7C1", blend(SURFACE, EMERALD, 0.15),
                                  blend(SURFACE, EMERALD, 0.5), EMERALD)
            meta = ""
            if self.recorder.preset_created_at:
                try:
                    dt = datetime.strptime(str(self.recorder.preset_created_at), "%Y-%m-%d %H:%M:%S")
                    meta = dt.strftime("Salvo em %d/%m/%Y às %H:%M")
                except ValueError:
                    meta = ""
        else:
            self.session_chip.set("Não salva", "#FFD58A", blend(SURFACE, AMBER, 0.13),
                                  blend(SURFACE, AMBER, 0.45), AMBER)
            meta = "Alterações ainda não salvas" if self.recorder.preset_name else ""
        self.meta_lbl.configure(text=meta)

        self.stats.set_events(events)
        self.map_preview.set_events(events)
        self._populate_events_tree()
        self._refresh_speed_widgets()
        self.update_action_buttons()

    def update_action_buttons(self):
        idle = self.state == "idle"
        has = bool(self.recorder.events)
        self.record_btn.set_enabled(idle)
        self.play_btn.set_enabled(idle and has)
        self.save_btn.set_enabled(idle and has)
        self.clear_btn.set_enabled(idle and has)
        self.refresh_btn.set_enabled(idle)
        self.update_sidebar_buttons()

    def update_sidebar_buttons(self):
        idle = self.state == "idle"
        has_sel = self.selected_preset is not None
        self.load_btn.set_enabled(idle and has_sel)
        self.delete_btn.set_enabled(idle and has_sel)
        self.folder_btn.set_enabled(idle)

    def set_state(self, state):
        self.state = state
        mapping = {
            "idle": ("Pronto", ACCENT_LIGHT, False),
            "countdown_record": ("Preparando gravação…", AMBER, True),
            "recording": ("Gravando", ROSE_HOVER, True),
            "countdown_play": ("Preparando reprodução…", AMBER, True),
            "playing": ("Reproduzindo", EMERALD, True),
        }
        text, color, pulsing = mapping.get(state, mapping["idle"])
        self.status_pill.set(text, color, pulsing)
        self.update_action_buttons()

    def switch_view(self, view):
        if view == self.current_view:
            return
        self.current_view = view
        if view == "map":
            self.tree_frame.pack_forget()
            self.map_preview.pack(fill="both", expand=True)
            self.map_preview._schedule_redraw()
        else:
            self.map_preview.pack_forget()
            self.tree_frame.pack(fill="both", expand=True)
        self.tab_map.set_active(view == "map")
        self.tab_events.set_active(view == "events")

    def show_toast(self, message, kind="success"):
        try:
            self.toast.show(message, kind, self.root)
        except Exception:
            pass


    # ------------------------------------------------------ atalho global F8
    def _start_hotkey_listener(self):
        if self._closing or self._hotkey_listener is not None:
            return
        try:
            listener = pynput_keyboard.Listener(on_press=self._on_global_hotkey)
            listener.daemon = True
            listener.start()
            self._hotkey_listener = listener
        except Exception:
            self._hotkey_listener = None

    def _stop_hotkey_listener(self):
        listener = self._hotkey_listener
        self._hotkey_listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                pass

    def _on_global_hotkey(self, key):
        if key == pynput_keyboard.Key.f8:
            self._result_queue.put(("hotkey_record", None))

    def _handle_hotkey_record(self):
        if self._closing or self.state != "idle" or self._modal_open > 0:
            return
        self.start_recording_clicked()

    # --------------------------------------------------- gravação/reprodução
    def start_recording_clicked(self):
        if self.state != "idle":
            return
        self._snapshot = (
            list(self.recorder.events), self.recorder.preset_name,
            self.recorder.preset_created_at, self.clean, self.current_preset_path,
        )
        self._hud_count = -1
        self._hud_loop = None
        self.set_state("countdown_record")
        self._start_countdown("record")

    def start_playback_clicked(self):
        if self.state != "idle" or not self.recorder.events:
            return
        self._play_loop = None
        self._hud_count = -1
        self._hud_loop = None
        self.set_state("countdown_play")
        self._start_countdown("play")

    def _start_countdown(self, mode):
        self._stop_hotkey_listener()
        self._countdown_mode = mode
        self._countdown_left = 3
        try:
            self.root.iconify()
        except tk.TclError:
            pass
        self._draw_countdown_hud()
        self._countdown_job = self.root.after(1000, self._countdown_tick)

    def _draw_countdown_hud(self):
        if self._countdown_mode == "record":
            title, subtitle = "Preparando gravação", "A gravação começa em instantes"
        else:
            title, subtitle = "Preparando reprodução", "A macro começa em instantes"
        self.hud.show(title, subtitle, AMBER, pulsing=True, big=self._countdown_left)

    def _countdown_tick(self):
        self._countdown_job = None
        if self._closing:
            return
        self._countdown_left -= 1
        if self._countdown_left > 0:
            self._draw_countdown_hud()
            self._countdown_job = self.root.after(1000, self._countdown_tick)
        else:
            self._begin_active(self._countdown_mode)

    def _begin_active(self, mode):
        if mode == "record":
            self.set_state("recording")
            self.hud.show("Gravando", "0 eventos  ·  F9 para parar", ROSE_HOVER, pulsing=True)
        else:
            self.set_state("playing")
            self.hud.show("Reproduzindo", "Preparando repetição  ·  F9 para parar", EMERALD, pulsing=True)
        try:
            self.root.iconify()
        except tk.TclError:
            pass
        self.root.after(180, lambda: self._launch_worker(mode))

    def _launch_worker(self, mode):
        if self._closing or self.state not in ("recording", "playing"):
            return
        if mode == "record":
            target = self._record_worker
            args = ()
        else:
            target = self._play_worker
            args = (int(self.repeat_value), float(self.speed_value), float(self.pause_value))
        thread = threading.Thread(target=target, args=args, daemon=True)
        self._worker_thread = thread
        thread.start()

    def _record_worker(self):
        try:
            self.recorder.record()
            self._result_queue.put(("record_done", {"error": None}))
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self._result_queue.put(("record_done", {"error": str(exc)}))

    def _play_worker(self, repeat, speed, pause):
        try:
            result = self.recorder.play(
                repeat=repeat, speed=speed, delay_between_loops=pause,
                countdown=0.0, on_loop=self._on_loop_from_worker,
            )
            self._result_queue.put(("play_done", result))
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self._result_queue.put(("play_done", {"status": "error", "error": str(exc), "loops": 0}))

    def _on_loop_from_worker(self, loop_idx, total):
        self._play_loop = (loop_idx, total)

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self._result_queue.get_nowait()
                if kind == "record_done":
                    self._handle_record_done(payload)
                elif kind == "play_done":
                    self._handle_play_done(payload)
                elif kind == "hotkey_record":
                    self._handle_hotkey_record()
        except queue.Empty:
            pass
        if self._closing:
            return
        self._update_hud_live()
        self.root.after(50, self._poll_queue)

    def _update_hud_live(self):
        if self.state == "recording":
            count = len(self.recorder.events)
            if count != self._hud_count:
                self._hud_count = count
                word = "evento" if count == 1 else "eventos"
                self.hud.update("Gravando", f"{count} {word}  ·  F9 para parar", ROSE_HOVER, pulsing=True)
        elif self.state == "playing":
            loop = self._play_loop
            if loop is not None and loop != self._hud_loop:
                self._hud_loop = loop
                idx, total = loop
                if total is None:
                    text = f"Repetição {idx}  ·  F9 para parar"
                else:
                    text = f"Repetição {idx} de {total}  ·  F9 para parar"
                self.hud.update("Reproduzindo", text, EMERALD, pulsing=True)

    def _restore_snapshot(self, snapshot):
        events, name, created, clean, current_path = snapshot
        self.recorder.events = events
        self.recorder.preset_name = name
        self.recorder.preset_created_at = created
        self.clean = clean
        self.current_preset_path = current_path

    def _handle_record_done(self, payload):
        if self._closing:
            return
        snapshot = self._snapshot
        self._snapshot = None
        error = payload.get("error") if isinstance(payload, dict) else "erro desconhecido"
        if error:
            if snapshot is not None:
                self._restore_snapshot(snapshot)
            self._finish_active()
            self.update_session_ui()
            self.show_toast(f"Erro na gravação: {error}", "error")
            return
        events = list(self.recorder.events)
        if not events:
            if snapshot is not None:
                self._restore_snapshot(snapshot)
            self._finish_active()
            self.update_session_ui()
            self.show_toast("Nenhum evento capturado. A sequência anterior foi mantida.", "info")
            return
        self.recorder.preset_name = None
        self.recorder.preset_created_at = None
        self.current_preset_path = None
        self.clean = False
        duration = format_duration(events)
        self._finish_active()
        self.update_session_ui()
        self.show_toast(f"Gravação finalizada · {len(events)} eventos em {duration}", "success")

    def _handle_play_done(self, result):
        if self._closing:
            return
        status = result.get("status") if isinstance(result, dict) else "error"
        loops = int(result.get("loops", 0)) if isinstance(result, dict) else 0
        self._finish_active()
        if status == "completed":
            if loops > 1:
                msg = f"Reprodução concluída · {loops} repetições."
            else:
                msg = "Reprodução concluída."
            self.show_toast(msg, "success")
        elif status == "aborted":
            self.show_toast("Reprodução interrompida.", "info")
        elif status == "failsafe":
            self.show_toast("Interrompido pelo fail-safe (canto superior esquerdo).", "warning")
        elif status == "empty":
            self.show_toast("Nenhum evento para reproduzir.", "info")
        else:
            err = result.get("error", "erro desconhecido") if isinstance(result, dict) else "erro desconhecido"
            self.show_toast(f"Erro na reprodução: {err}", "error")

    def _finish_active(self):
        self.hud.hide()
        self._hud_count = -1
        self._hud_loop = None
        self._play_loop = None
        self._countdown_job = None
        self.set_state("idle")
        self._restore_window()
        self._start_hotkey_listener()

    def _restore_window(self):
        if self._closing:
            return
        try:
            self.root.deiconify()
            self.root.state("normal")
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(120, self._drop_topmost)
            self.root.focus_force()
        except tk.TclError:
            pass

    def _drop_topmost(self):
        if self._closing:
            return
        try:
            self.root.attributes("-topmost", False)
        except tk.TclError:
            pass

    # -------------------------------------------------------------- diversos
    def _pulse_tick(self):
        if self._closing:
            return
        if self.state != "idle":
            self.status_pill.toggle_pulse()
        self.root.after(450, self._pulse_tick)

    def on_close(self):
        if self._closing:
            return
        self._closing = True
        if self._countdown_job is not None:
            try:
                self.root.after_cancel(self._countdown_job)
            except Exception:
                pass
            self._countdown_job = None
        if self.state in ("recording", "playing"):
            self.recorder.request_stop()
        self._stop_hotkey_listener()
        self.hud.hide()
        try:
            self.toast.destroy()
        except Exception:
            pass
        self._close_deadline = time.time() + 2.0
        self._close_wait()

    def _close_wait(self):
        worker = getattr(self, "_worker_thread", None)
        if worker is not None and worker.is_alive() and time.time() < self._close_deadline:
            self.root.after(40, self._close_wait)
            return
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def main():
    # Garante DPI awareness por monitor antes de criar a janela Tk.
    macro_mouse.enable_dpi_awareness()
    root = tk.Tk()
    init_ui(root)
    MacroMouseApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

