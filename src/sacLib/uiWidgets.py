from collections import OrderedDict
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image, ImageDraw, ImageTk

_IMG_CACHE = OrderedDict()


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple:
    h = str(hex_color).strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (24, 26, 31, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def make_rounded_rect_image(w: int, h: int, radius: int, fill: str, bg: str, outline: str = None, outline_width: int = 0) -> ImageTk.PhotoImage:
    """Render a 4x supersampled anti-aliased rounded rectangle as a cached PhotoImage."""
    w = max(4, int(w))
    h = max(4, int(h))
    key = (w, h, radius, fill, bg, outline, outline_width)
    cached = _IMG_CACHE.get(key)
    if cached is not None:
        _IMG_CACHE.move_to_end(key)
        return cached

    scale = 4
    sw, sh = w * scale, h * scale
    sr = min(radius * scale, sw // 2, sh // 2)
    img = Image.new("RGBA", (sw, sh), _hex_to_rgba(bg, 255))
    d = ImageDraw.Draw(img)

    pad = scale if outline and outline_width > 0 else 0
    box = [pad, pad, sw - 1 - pad, sh - 1 - pad]
    if outline and outline_width > 0:
        d.rounded_rectangle(
            box,
            radius=sr,
            fill=_hex_to_rgba(fill, 255),
            outline=_hex_to_rgba(outline, 255),
            width=max(1, int(outline_width * scale)),
        )
    else:
        d.rounded_rectangle(box, radius=sr, fill=_hex_to_rgba(fill, 255))

    out = img.resize((w, h), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(out)
    _IMG_CACHE[key] = photo
    while len(_IMG_CACHE) > 256:
        _IMG_CACHE.popitem(last=False)
    return photo


def make_radio_icon(size: int, selected: bool, accent: str, border: str, bg: str) -> ImageTk.PhotoImage:
    """Render a 4x supersampled anti-aliased radio circle icon."""
    size = max(12, int(size))
    key = ("radio", size, bool(selected), accent, border, bg)
    cached = _IMG_CACHE.get(key)
    if cached is not None:
        _IMG_CACHE.move_to_end(key)
        return cached

    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), _hex_to_rgba(bg, 255))
    d = ImageDraw.Draw(img)

    pad = scale
    ring_color = _hex_to_rgba(accent if selected else border, 255)
    d.ellipse([pad, pad, s - 1 - pad, s - 1 - pad], outline=ring_color, width=int(1.75 * scale))
    if selected:
        inset = int(s * 0.28)
        d.ellipse([inset, inset, s - 1 - inset, s - 1 - inset], fill=_hex_to_rgba(accent, 255))

    out = img.resize((size, size), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(out)
    _IMG_CACHE[key] = photo
    while len(_IMG_CACHE) > 256:
        _IMG_CACHE.popitem(last=False)
    return photo


def make_checkbox_icon(size: int, checked: bool, accent: str, border: str, check_fg: str, bg: str) -> ImageTk.PhotoImage:
    """Render a 4x supersampled anti-aliased rounded checkbox icon."""
    size = max(12, int(size))
    key = ("check", size, bool(checked), accent, border, check_fg, bg)
    cached = _IMG_CACHE.get(key)
    if cached is not None:
        _IMG_CACHE.move_to_end(key)
        return cached

    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), _hex_to_rgba(bg, 255))
    d = ImageDraw.Draw(img)

    pad = scale
    rad = int(3.5 * scale)
    if checked:
        d.rounded_rectangle([pad, pad, s - 1 - pad, s - 1 - pad], radius=rad, fill=_hex_to_rgba(accent, 255))
        pts = [
            (int(s * 0.25), int(s * 0.52)),
            (int(s * 0.43), int(s * 0.70)),
            (int(s * 0.76), int(s * 0.32)),
        ]
        d.line(pts, fill=_hex_to_rgba(check_fg, 255), width=int(2.1 * scale), joint="curve")
    else:
        d.rounded_rectangle(
            [pad, pad, s - 1 - pad, s - 1 - pad],
            radius=rad,
            outline=_hex_to_rgba(border, 255),
            width=int(1.6 * scale),
        )

    out = img.resize((size, size), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(out)
    _IMG_CACHE[key] = photo
    while len(_IMG_CACHE) > 256:
        _IMG_CACHE.popitem(last=False)
    return photo


def center_toplevel(top: tk.Toplevel, parent: tk.Misc):
    top.update_idletasks()
    w = top.winfo_reqwidth()
    h = top.winfo_reqheight()
    rx = parent.winfo_rootx()
    ry = parent.winfo_rooty()
    rw = parent.winfo_width()
    rh = parent.winfo_height()
    x = rx + (rw - w) // 2
    y = ry + (rh - h) // 2
    top.geometry(f"+{x}+{y}")
    top.deiconify()


class RoundedButton(tk.Canvas):
    """4x anti-aliased rounded-corner button supporting .config(text=..., state=..., font=...)."""

    _instances = []

    def __init__(
        self,
        parent,
        text="",
        command=None,
        accent=False,
        radius=9,
        padx=14,
        pady=6,
        font=None,
        state=tk.NORMAL,
    ):
        self._text = text
        self._command = command
        self._accent = accent
        self._radius = radius
        self._padx = padx
        self._pady = pady
        self._state = state
        self._hover = False
        self._pressed = False
        self._font = font or tkfont.nametofont("TkTextFont")
        self._photo = None

        self._bg_parent = "#181a1f"
        self._fill = "#232730"
        self._hover_fill = "#2f3542"
        self._fg = "#e6eaf0"
        self._disabled_bg = "#1d2028"
        self._disabled_fg = "#5c6473"

        super().__init__(parent, highlightthickness=0, bd=0, takefocus=0, bg=self._bg_parent, cursor="hand2")
        RoundedButton._instances.append(self)

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<Destroy>", self._on_destroy)
        self._redraw()

    def _on_destroy(self, event):
        if event.widget is self and self in RoundedButton._instances:
            RoundedButton._instances.remove(self)

    def _measure(self):
        tw = self._font.measure(self._text)
        th = self._font.metrics("linespace")
        w = max(78, tw + self._padx * 2)
        h = max(30, th + self._pady * 2)
        return w, h

    def _redraw(self):
        if not self.winfo_exists():
            return
        w, h = self._measure()
        super().configure(width=w, height=h, bg=self._bg_parent)
        self.delete("all")

        if self._state == tk.DISABLED:
            fill = self._disabled_bg
            fg = self._disabled_fg
            super().configure(cursor="")
        else:
            fill = self._hover_fill if self._hover else self._fill
            fg = self._fg
            super().configure(cursor="hand2")

        self._photo = make_rounded_rect_image(w, h, self._radius, fill, self._bg_parent)
        self.create_image(0, 0, image=self._photo, anchor="nw")
        self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)

    def _on_enter(self, _):
        if self._state != tk.DISABLED:
            self._hover = True
            self._redraw()

    def _on_leave(self, _):
        self._pressed = False
        if self._hover:
            self._hover = False
            self._redraw()

    def _on_press(self, _):
        if self._state != tk.DISABLED:
            self._pressed = True

    def _on_click(self, event):
        was_pressed = self._pressed
        self._pressed = False
        if was_pressed and self._state != tk.DISABLED and self._command is not None:
            if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
                self._command()

    def apply_theme(self, th: dict):
        if not self.winfo_exists():
            return
        self._bg_parent = th["bg"]
        if self._accent:
            self._fill = th["accent"]
            self._hover_fill = th["accent_hover"]
            self._fg = th["accent_fg"]
        else:
            self._fill = th["surface"]
            self._hover_fill = th["surface_hover"]
            self._fg = th["fg"]
        self._disabled_bg = th["disabled_bg"]
        self._disabled_fg = th["disabled_fg"]
        self._redraw()

    def config(self, **kwargs):
        changed = False
        if "text" in kwargs:
            self._text = kwargs.pop("text")
            changed = True
        if "state" in kwargs:
            self._state = kwargs.pop("state")
            if self._state == tk.DISABLED:
                self._hover = False
                self._pressed = False
            changed = True
        if "font" in kwargs:
            self._font = kwargs.pop("font")
            changed = True
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if kwargs:
            super().configure(**kwargs)
        if changed:
            self._redraw()

    configure = config


class RoundedEntry(tk.Canvas):
    """4x anti-aliased rounded-corner search/input box wrapping a borderless tk.Entry."""

    _instances = []

    def __init__(self, parent, width_px=310, height_px=32, radius=9, font=None, textvariable=None):
        self._font = font or tkfont.nametofont("TkTextFont")
        line_h = self._font.metrics("linespace")
        self._box_w = width_px
        self._box_h = max(height_px, line_h + 12)
        self._radius = radius
        self._focused = False
        self._photo = None

        self._bg_parent = "#181a1f"
        self._fill = "#111318"
        self._fg = "#e6eaf0"
        self._accent = "#4da3ff"
        self._border = "#303642"

        super().__init__(parent, width=self._box_w, height=self._box_h, highlightthickness=0, bd=0, takefocus=0, bg=self._bg_parent)
        RoundedEntry._instances.append(self)

        self.entry = tk.Entry(
            self,
            font=self._font,
            textvariable=textvariable,
            bd=0,
            highlightthickness=0,
            relief=tk.FLAT,
            bg=self._fill,
            fg=self._fg,
            insertbackground=self._accent,
        )
        self._win_id = self.create_window(12, self._box_h // 2, window=self.entry, anchor="w", width=self._box_w - 24)

        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        super().bind("<Button-1>", lambda e: self.entry.focus_set())
        super().bind("<Destroy>", self._on_destroy)
        self._redraw()

    def _on_destroy(self, event):
        if event.widget is self and self in RoundedEntry._instances:
            RoundedEntry._instances.remove(self)

    def _on_focus_in(self, _):
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _):
        self._focused = False
        self._redraw()

    def _redraw(self):
        if not self.winfo_exists():
            return
        super().configure(bg=self._bg_parent)
        super().delete("bg_shape")
        outline = self._accent if self._focused else self._border
        self._photo = make_rounded_rect_image(
            self._box_w,
            self._box_h,
            self._radius,
            self._fill,
            self._bg_parent,
            outline=outline,
            outline_width=1,
        )
        self.create_image(0, 0, image=self._photo, anchor="nw", tags="bg_shape")
        self.tag_lower("bg_shape")

    def apply_theme(self, th: dict):
        if not self.winfo_exists():
            return
        self._bg_parent = th["bg"]
        self._fill = th["entry_bg"]
        self._fg = th["fg"]
        self._accent = th["accent"]
        self._border = th["border"]
        self.entry.configure(
            bg=self._fill,
            fg=self._fg,
            insertbackground=self._accent,
            disabledbackground=th["disabled_bg"],
            disabledforeground=th["disabled_fg"],
        )
        self._redraw()

    def get(self):
        return self.entry.get()

    def insert(self, index, string):
        return self.entry.insert(index, string)

    def delete(self, first, last=None):
        return self.entry.delete(first, last)

    def bind(self, sequence=None, func=None, add=None):
        return self.entry.bind(sequence, func, add)

    def focus_set(self):
        return self.entry.focus_set()

    def config(self, **kwargs):
        return self.entry.configure(**kwargs)

    configure = config


class ModernScrollbar(tk.Canvas):
    """Sleek pill-shaped vertical scrollbar with 4x anti-aliased thumb and hover/drag highlight."""

    _instances = []

    def __init__(self, parent, command=None, width=10, trough_key="bg"):
        self._command = command
        self._bar_w = max(8, int(width))
        self._trough_key = trough_key
        self._first = 0.0
        self._last = 1.0
        self._hover = False
        self._dragging = False
        self._drag_offset = 0.0
        self._thumb_photo = None

        self._trough = "#181a1f"
        self._track = "#1b1f29"
        self._thumb_idle = "#2a303e"
        self._thumb = "#525d73"
        self._thumb_hover = "#6e7c99"
        self._thumb_drag = "#4da3ff"

        super().__init__(
            parent,
            width=self._bar_w,
            highlightthickness=0,
            bd=0,
            takefocus=0,
            bg=self._trough,
            cursor="hand2",
        )
        ModernScrollbar._instances.append(self)

        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Destroy>", self._on_destroy)

    def _on_destroy(self, event):
        if event.widget is self and self in ModernScrollbar._instances:
            ModernScrollbar._instances.remove(self)

    def config(self, **kwargs):
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if kwargs:
            super().configure(**kwargs)

    configure = config

    def set(self, first, last):
        try:
            self._first = max(0.0, min(1.0, float(first)))
            self._last = max(0.0, min(1.0, float(last)))
        except (ValueError, TypeError):
            return
        self._redraw()

    def _thumb_geom(self):
        h = max(1, self.winfo_height())
        pad_y = 3
        usable = max(1, h - pad_y * 2)
        frac = max(0.0, self._last - self._first)
        if frac >= 0.999:
            return pad_y, usable, pad_y, usable, False
        thumb_h = max(28, int(usable * frac))
        max_top = max(0, usable - thumb_h)
        denom = max(1e-6, 1.0 - frac)
        y0 = pad_y + int((self._first / denom) * max_top)
        return y0, thumb_h, pad_y, usable, True

    def _redraw(self):
        if not self.winfo_exists():
            return
        super().configure(bg=self._trough)
        self.delete("all")
        h = self.winfo_height()
        if h < 12:
            return
        pad_x = 2
        tw = max(6, self._bar_w - pad_x * 2)
        # Subtle rounded rail
        self._track_photo = make_rounded_rect_image(tw, max(8, h - 6), tw // 2, self._track, self._trough)
        self.create_image(pad_x, 3, image=self._track_photo, anchor="nw")

        y0, thumb_h, _, _, scrollable = self._thumb_geom()
        if not scrollable:
            super().configure(cursor="")
            self._thumb_photo = make_rounded_rect_image(tw, max(8, thumb_h), tw // 2, self._thumb_idle, self._track)
            self.create_image(pad_x, y0, image=self._thumb_photo, anchor="nw")
            return

        super().configure(cursor="hand2")
        fill = self._thumb_drag if self._dragging else (self._thumb_hover if self._hover else self._thumb)
        self._thumb_photo = make_rounded_rect_image(tw, thumb_h, tw // 2, fill, self._track)
        self.create_image(pad_x, y0, image=self._thumb_photo, anchor="nw")

    def _on_enter(self, _):
        self._hover = True
        self._redraw()

    def _on_leave(self, _):
        self._hover = False
        if not self._dragging:
            self._redraw()

    def _on_press(self, event):
        y0, thumb_h, pad_y, usable, scrollable = self._thumb_geom()
        if not scrollable or self._command is None:
            return
        if y0 <= event.y <= y0 + thumb_h:
            self._dragging = True
            self._drag_offset = event.y - y0
            self._redraw()
        else:
            max_top = max(1, usable - thumb_h)
            target_y = max(0, min(max_top, event.y - pad_y - thumb_h // 2))
            frac = max(0.0, self._last - self._first)
            pos = (target_y / max_top) * max(0.0, 1.0 - frac)
            self._command("moveto", pos)

    def _on_drag(self, event):
        if not self._dragging or self._command is None:
            return
        _, thumb_h, pad_y, usable, scrollable = self._thumb_geom()
        if not scrollable:
            return
        max_top = max(1, usable - thumb_h)
        target_y = max(0, min(max_top, event.y - pad_y - self._drag_offset))
        frac = max(0.0, self._last - self._first)
        pos = (target_y / max_top) * max(0.0, 1.0 - frac)
        self._command("moveto", pos)

    def _on_release(self, _):
        if self._dragging:
            self._dragging = False
            self._redraw()

    def apply_theme(self, th: dict):
        if not self.winfo_exists():
            return
        is_dark = th["bg"].lower().startswith("#1")
        self._trough = th.get(self._trough_key, th["bg"])
        self._track = "#1b1f29" if is_dark else "#e2e8f0"
        self._thumb_idle = "#2a303e" if is_dark else "#cbd5e1"
        self._thumb = "#525d73" if is_dark else "#94a3b8"
        self._thumb_hover = "#6e7c99" if is_dark else "#64748b"
        self._thumb_drag = th["accent"]
        self._redraw()


class RoundedPanel(tk.Canvas):
    """4x anti-aliased rounded container hosting an inner tk.Frame (self.body)."""

    _instances = []

    def __init__(self, parent, width_px=680, height_px=230, radius=11, pad=7, fill_key="log_bg"):
        self._box_w = int(width_px)
        self._box_h = int(height_px)
        self._radius = int(radius)
        self._pad = int(pad)
        self._fill_key = fill_key
        self._photo = None

        self._bg_parent = "#181a1f"
        self._fill = "#101217"
        self._border = "#303642"

        super().__init__(
            parent,
            width=self._box_w,
            height=self._box_h,
            highlightthickness=0,
            bd=0,
            takefocus=0,
            bg=self._bg_parent,
        )
        RoundedPanel._instances.append(self)

        self.body = tk.Frame(self, bg=self._fill, bd=0, highlightthickness=0)
        self._win_id = self.create_window(
            self._pad,
            self._pad,
            window=self.body,
            anchor="nw",
            width=max(20, self._box_w - self._pad * 2),
            height=max(20, self._box_h - self._pad * 2),
        )
        super().bind("<Destroy>", self._on_destroy)
        self._redraw()

    def _on_destroy(self, event):
        if event.widget is self and self in RoundedPanel._instances:
            RoundedPanel._instances.remove(self)

    def _redraw(self):
        if not self.winfo_exists():
            return
        super().configure(bg=self._bg_parent)
        self.body.configure(bg=self._fill)
        super().delete("bg_shape")
        self._photo = make_rounded_rect_image(
            self._box_w,
            self._box_h,
            self._radius,
            self._fill,
            self._bg_parent,
            outline=self._border,
            outline_width=1,
        )
        self.create_image(0, 0, image=self._photo, anchor="nw", tags="bg_shape")
        self.tag_lower("bg_shape")

    def apply_theme(self, th: dict):
        if not self.winfo_exists():
            return
        self._bg_parent = th["bg"]
        self._fill = th.get(self._fill_key, th["log_bg"])
        self._border = th["border"]
        self._redraw()
