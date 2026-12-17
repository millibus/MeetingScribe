"""Signal's small, dependency-free visual components."""
import math
import tkinter as tk
from tkinter import ttk

BG = '#0d0f13'
SIDEBAR = '#090b0e'
CARD = '#14171d'
SURFACE_2 = '#1b1f27'
FIELD = '#1b1f27'
HOVER = '#232834'
LINE = '#222733'
LINE_STRONG = '#313849'
TEXT = '#f2f4f8'
MUTED = '#8a93a2'
SUBTLE = '#5d6574'
DISABLED_FG = '#555d6d'

TEAL = '#46d9b8'
TEAL_HOVER = '#64e5c8'
TEAL_INK = '#07201b'
TEAL_SOFT = '#122825'

VIOLET = '#9e8cfc'
VIOLET_SOFT = '#1f1b33'

CORAL = '#f06e6e'
CORAL_HOVER = '#f68d8d'
CORAL_INK = '#290c0e'
CORAL_SOFT = '#2c181b'

RECORDING = CORAL
RECORDING_DIM = '#5c2c30'


def rounded_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    """Draw a crisp rounded rectangle using arcs + rectangles (no spline blur)."""
    r = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    if r <= 1:
        return [canvas.create_rectangle(x1, y1, x2, y2, **kwargs)]
    fill = kwargs.get('fill', '')
    outline = kwargs.get('outline', '')
    width = kwargs.get('width', 1)
    tags = kwargs.get('tags', ())
    items = []
    if fill:
        items.append(canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline='', tags=tags))
        items.append(canvas.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline='', tags=tags))
        for cx, cy in [(x1, y1), (x2 - 2 * r, y1), (x1, y2 - 2 * r), (x2 - 2 * r, y2 - 2 * r)]:
            items.append(canvas.create_oval(cx, cy, cx + 2 * r, cy + 2 * r, fill=fill, outline='', tags=tags))
    if outline:
        items.append(canvas.create_line(x1 + r, y1, x2 - r, y1, fill=outline, width=width, tags=tags))
        items.append(canvas.create_line(x1 + r, y2, x2 - r, y2, fill=outline, width=width, tags=tags))
        items.append(canvas.create_line(x1, y1 + r, x1, y2 - r, fill=outline, width=width, tags=tags))
        items.append(canvas.create_line(x2, y1 + r, x2, y2 - r, fill=outline, width=width, tags=tags))
        for cx, cy, start in [
            (x1, y1, 90), (x2 - 2 * r, y1, 0),
            (x1, y2 - 2 * r, 180), (x2 - 2 * r, y2 - 2 * r, 270),
        ]:
            items.append(canvas.create_arc(cx, cy, cx + 2 * r, cy + 2 * r,
                                           start=start, extent=90, style='arc',
                                           outline=outline, width=width, tags=tags))
    return items


def configure_styles(root):
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', font=('Segoe UI', 10), background=BG, foreground=TEXT)
    style.configure('TFrame', background=BG)
    style.configure('TLabel', background=BG, foreground=TEXT)

    style.configure('TButton', background=SURFACE_2, foreground=TEXT, bordercolor=LINE,
                    lightcolor=SURFACE_2, darkcolor=SURFACE_2, borderwidth=1, padding=(13, 7),
                    focusthickness=1, focuscolor=TEAL)
    style.map('TButton', background=[('disabled', CARD), ('active', HOVER)],
              bordercolor=[('active', LINE_STRONG), ('focus', TEAL)],
              foreground=[('disabled', DISABLED_FG)])

    for name, color, hover, ink in [('Accent', TEAL, TEAL_HOVER, TEAL_INK),
                                    ('Stop', CORAL, CORAL_HOVER, CORAL_INK)]:
        style.configure(name + '.TButton', background=color, foreground=ink,
                        bordercolor=color, lightcolor=color, darkcolor=color,
                        font=('Segoe UI Semibold', 10), padding=(20, 10))
        style.map(name + '.TButton', background=[('disabled', SURFACE_2), ('active', hover)],
                  bordercolor=[('disabled', LINE), ('active', hover)],
                  foreground=[('disabled', DISABLED_FG)])

    style.configure('Quiet.TButton', background=SURFACE_2, bordercolor=SURFACE_2, lightcolor=SURFACE_2,
                    darkcolor=SURFACE_2, foreground=MUTED, padding=(8, 5), font=('Segoe UI', 9))
    style.map('Quiet.TButton', background=[('active', HOVER)],
              foreground=[('active', TEXT), ('disabled', DISABLED_FG)])

    style.configure('Ghost.TButton', background=BG, bordercolor=BG, lightcolor=BG,
                    darkcolor=BG, foreground=MUTED, padding=(9, 5), font=('Segoe UI', 9))
    style.map('Ghost.TButton', background=[('active', SURFACE_2)],
              foreground=[('active', TEXT), ('disabled', DISABLED_FG)])

    style.configure('Nav.TButton', background=SIDEBAR, bordercolor=SIDEBAR,
                    lightcolor=SIDEBAR, darkcolor=SIDEBAR, foreground=MUTED,
                    anchor='w', padding=(14, 10), font=('Segoe UI', 10))
    style.map('Nav.TButton', background=[('active', CARD)],
              foreground=[('active', TEXT), ('disabled', DISABLED_FG)])

    style.configure('Selected.Nav.TButton', background=SURFACE_2, foreground=TEXT,
                    bordercolor=SURFACE_2, lightcolor=SURFACE_2, darkcolor=SURFACE_2,
                    anchor='w', padding=(14, 10), font=('Segoe UI Semibold', 10))
    style.map('Selected.Nav.TButton', background=[('active', HOVER)],
              foreground=[('disabled', DISABLED_FG)])

    style.configure('TEntry', fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT,
                    bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=(9, 7))
    style.map('TEntry', fieldbackground=[('disabled', CARD)],
              bordercolor=[('focus', LINE_STRONG)],
              foreground=[('disabled', DISABLED_FG)])

    style.configure('Title.TEntry', fieldbackground=BG, bordercolor=BG,
                    lightcolor=BG, darkcolor=BG, padding=(0, 3))
    style.map('Title.TEntry', bordercolor=[('focus', LINE_STRONG)],
              fieldbackground=[('disabled', BG)], foreground=[('disabled', TEXT)])

    style.configure('TCombobox', fieldbackground=FIELD, background=FIELD,
                    foreground=TEXT, arrowcolor=MUTED, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, padding=(9, 7))
    style.map('TCombobox', fieldbackground=[('readonly', FIELD), ('disabled', CARD)],
              bordercolor=[('focus', LINE_STRONG), ('active', LINE_STRONG)],
              foreground=[('disabled', DISABLED_FG), ('readonly', TEXT)],
              selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', TEXT)])
    root.option_add('*TCombobox*Listbox.background', SURFACE_2)
    root.option_add('*TCombobox*Listbox.foreground', TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground', '#273142')
    root.option_add('*TCombobox*Listbox.selectForeground', TEXT)
    root.option_add('*TCombobox*Listbox.font', ('Segoe UI', 10))

    style.configure('Compact.TCombobox', fieldbackground=SURFACE_2, background=SURFACE_2,
                    foreground=TEXT, arrowcolor=MUTED, bordercolor=SURFACE_2,
                    lightcolor=SURFACE_2, darkcolor=SURFACE_2, padding=(6, 3),
                    font=('Segoe UI', 9))
    style.map('Compact.TCombobox', fieldbackground=[('readonly', SURFACE_2), ('disabled', SURFACE_2)],
              bordercolor=[('focus', LINE_STRONG), ('active', LINE_STRONG)],
              foreground=[('disabled', DISABLED_FG), ('readonly', TEXT)],
              selectbackground=[('readonly', SURFACE_2)], selectforeground=[('readonly', TEXT)])

    style.configure('Horizontal.TProgressbar', background=VIOLET, troughcolor=LINE,
                    borderwidth=0, lightcolor=VIOLET, darkcolor=VIOLET, thickness=2)

    style.configure('Vertical.TScrollbar', background=LINE_STRONG, troughcolor=CARD,
                    arrowcolor=CARD, bordercolor=CARD, lightcolor=CARD, darkcolor=CARD,
                    borderwidth=0, width=8)

    style.configure('Treeview', background=CARD, fieldbackground=CARD, foreground=TEXT,
                    bordercolor=CARD, lightcolor=CARD, darkcolor=CARD, rowheight=46,
                    font=('Segoe UI', 10))
    style.map('Treeview', background=[('selected', '#1e2634')], foreground=[('selected', TEXT)])
    style.configure('Treeview.Heading', background=CARD, foreground=SUBTLE,
                    bordercolor=LINE, relief='flat', padding=(14, 9), font=('Segoe UI Semibold', 9))
    style.map('Treeview.Heading', background=[('active', SURFACE_2)], foreground=[('active', MUTED)])
    return style


def label(parent, text=None, *, size=10, color=TEXT, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=color,
                    font=('Segoe UI Semibold' if bold else 'Segoe UI', size),
                    bd=0, highlightthickness=0, **kwargs)


def card(parent, bg=CARD, border=LINE, **kwargs):
    return tk.Frame(parent, bg=bg, highlightbackground=border, highlightthickness=1, **kwargs)


class _StateMixin:
    """ttk-compatible state/instate helper for custom Canvas controls."""

    def _init_state(self, state='normal'):
        self._state = state

    def instate(self, statespec):
        specs = (statespec,) if isinstance(statespec, str) else tuple(statespec)
        for spec in specs:
            negated = spec.startswith('!')
            name = spec[1:] if negated else spec
            active = (self._state == 'disabled') if name == 'disabled' else False
            if active == negated:
                return False
        return True

    def state(self, statespec=None):
        if statespec is None:
            return ('disabled',) if self._state == 'disabled' else ()
        specs = (statespec,) if isinstance(statespec, str) else statespec
        state = None
        for spec in specs:
            if spec == 'disabled':
                state = 'disabled'
            elif spec == '!disabled':
                state = 'normal'
        if state is not None:
            self.configure(state=state)
        return self.state()


class PillButton(_StateMixin, tk.Canvas):
    """Smooth capsule button with keyboard focus and ttk-compatible state API."""

    def __init__(self, parent, text='', command=None, *, bg=TEAL, hover=TEAL_HOVER,
                 fg=TEAL_INK, disabled_bg=SURFACE_2, disabled_fg=DISABLED_FG,
                 font=('Segoe UI Semibold', 10), pad_x=22, height=38, state='normal'):
        super().__init__(parent, bg=parent.cget('bg'), height=height,
                         highlightthickness=0, bd=0, takefocus=1, cursor='hand2')
        self._init_state(state)
        self._text = text
        self._command = command
        self._fill = bg
        self._hover_fill = hover
        self._fg = fg
        self._disabled_bg = disabled_bg
        self._disabled_fg = disabled_fg
        self._font = font
        self._pad_x = pad_x
        self._height = height
        self._hovered = False
        self._focused = False
        self._size_to_text()

        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<Button-1>', self._on_click)
        self.bind('<FocusIn>', lambda e: self._set_focus(True))
        self.bind('<FocusOut>', lambda e: self._set_focus(False))
        self.bind('<Return>', self._on_click)
        self.bind('<space>', self._on_click)
        self.bind('<Configure>', lambda e: self._redraw())
        self._redraw()

    def _size_to_text(self):
        probe = self.create_text(0, 0, text=self._text, font=self._font)
        bbox = self.bbox(probe)
        self.delete(probe)
        text_w = (bbox[2] - bbox[0]) if bbox else len(self._text) * 8
        super().configure(width=max(96, text_w + self._pad_x * 2), height=self._height)

    def _set_hover(self, hovered):
        self._hovered = hovered
        self._redraw()

    def _set_focus(self, focused):
        self._focused = focused
        self._redraw()

    def _on_click(self, event=None):
        if self._state != 'disabled' and self._command:
            self._command()
        return 'break'

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        redraw = False
        if 'state' in kwargs:
            self._state = kwargs.pop('state')
            super().configure(cursor='' if self._state == 'disabled' else 'hand2',
                              takefocus=0 if self._state == 'disabled' else 1)
            redraw = True
        if 'text' in kwargs:
            self._text = kwargs.pop('text')
            self._size_to_text()
            redraw = True
        if 'command' in kwargs:
            self._command = kwargs.pop('command')
        if kwargs:
            super().configure(**kwargs)
            redraw = True
        if redraw:
            self._redraw()

    config = configure

    def cget(self, key):
        if key == 'state':
            return self._state
        if key == 'text':
            return self._text
        return super().cget(key)

    def _redraw(self):
        self.delete('all')
        w = max(self.winfo_width(), int(super().cget('width')))
        h = max(self.winfo_height(), self._height)
        disabled = self._state == 'disabled'
        fill = self._disabled_bg if disabled else (self._hover_fill if self._hovered else self._fill)
        fg = self._disabled_fg if disabled else self._fg
        outline = LINE_STRONG if self._focused and not disabled else (LINE if disabled else '')
        rounded_rect(self, 1, 1, w - 2, h - 2, (h - 2) / 2, fill=fill, outline=outline)
        self.create_text(w / 2, h / 2, text=self._text, fill=fg, font=self._font)


class StatusPill(tk.Canvas):
    """Compact rounded status badge (Ready / Recording / Processing / Transcript ready)."""

    def __init__(self, parent, text='Ready', fg=TEAL, bg=TEAL_SOFT, height=28):
        super().__init__(parent, bg=parent.cget('bg'), height=height,
                         highlightthickness=0, bd=0)
        self._text = text
        self._fg = fg
        self._pill_bg = bg
        self._height = height
        self._font = ('Segoe UI Semibold', 9)
        self.bind('<Configure>', lambda e: self._redraw())
        self._resize_and_draw()

    def _resize_and_draw(self):
        probe = self.create_text(0, 0, text=self._text, font=self._font)
        bbox = self.bbox(probe)
        self.delete(probe)
        text_w = (bbox[2] - bbox[0]) if bbox else len(self._text) * 7
        super().configure(width=max(76, text_w + 26), height=self._height)
        self._redraw()

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        redraw = False
        if 'text' in kwargs:
            self._text = kwargs.pop('text')
            redraw = True
        if 'fg' in kwargs:
            self._fg = kwargs.pop('fg')
            redraw = True
        if 'bg' in kwargs:
            self._pill_bg = kwargs.pop('bg')
            redraw = True
        if kwargs:
            super().configure(**kwargs)
        if redraw:
            self._resize_and_draw()

    config = configure

    def cget(self, key):
        if key == 'text':
            return self._text
        if key == 'fg':
            return self._fg
        if key == 'bg':
            return self._pill_bg
        return super().cget(key)

    def _redraw(self):
        self.delete('all')
        w = max(self.winfo_width(), int(super().cget('width')))
        h = max(self.winfo_height(), self._height)
        rounded_rect(self, 1, 1, w - 2, h - 2, (h - 2) / 2, fill=self._pill_bg)
        self.create_text(w / 2, h / 2, text=self._text, fill=self._fg, font=self._font)


class ToggleSwitch(_StateMixin, tk.Canvas):
    """Minimal pill toggle switch bound to a tk.BooleanVar."""

    def __init__(self, parent, text='', variable=None, command=None, *,
                 text_side='left', text_color=MUTED, font=('Segoe UI', 9), state='normal'):
        super().__init__(parent, bg=parent.cget('bg'), height=24,
                         highlightthickness=0, bd=0, takefocus=1, cursor='hand2')
        self._init_state(state)
        self._text = text
        self._var = variable if variable is not None else tk.BooleanVar(self, value=False)
        self._command = command
        self._text_side = text_side
        self._text_color = text_color
        self._font = font
        self._focused = False
        self._track_w, self._track_h = 34, 18
        self._size_to_content()

        self._trace_id = self._var.trace_add('write', lambda *_: self._redraw())
        self.bind('<Destroy>', self._cleanup, add='+')
        self.bind('<Button-1>', self._toggle)
        self.bind('<space>', self._toggle)
        self.bind('<Return>', self._toggle)
        self.bind('<FocusIn>', lambda e: self._set_focus(True))
        self.bind('<FocusOut>', lambda e: self._set_focus(False))
        self.bind('<Configure>', lambda e: self._redraw())
        self._redraw()

    def _cleanup(self, event=None):
        if event is None or event.widget is self:
            try:
                self._var.trace_remove('write', self._trace_id)
            except tk.TclError:
                pass

    def _size_to_content(self):
        text_w = 0
        if self._text:
            probe = self.create_text(0, 0, text=self._text, font=self._font)
            bbox = self.bbox(probe)
            self.delete(probe)
            text_w = ((bbox[2] - bbox[0]) if bbox else len(self._text) * 7) + 10
        super().configure(width=self._track_w + text_w + 6, height=24)

    def _set_focus(self, focused):
        self._focused = focused
        self._redraw()

    def _toggle(self, event=None):
        if self._state == 'disabled':
            return 'break'
        self._var.set(not bool(self._var.get()))
        if self._command:
            self._command()
        return 'break'

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        redraw = False
        if 'state' in kwargs:
            self._state = kwargs.pop('state')
            super().configure(cursor='' if self._state == 'disabled' else 'hand2',
                              takefocus=0 if self._state == 'disabled' else 1)
            redraw = True
        if 'text' in kwargs:
            self._text = kwargs.pop('text')
            self._size_to_content()
            redraw = True
        if 'command' in kwargs:
            self._command = kwargs.pop('command')
        variable = kwargs.pop('variable', self._var)
        if variable is not self._var:
            if variable is None:
                variable = tk.BooleanVar(self, value=False)
            trace_id = variable.trace_add('write', lambda *_: self._redraw())
            self._cleanup()
            self._var = variable
            self._trace_id = trace_id
            redraw = True
        if kwargs:
            super().configure(**kwargs)
            redraw = True
        if redraw:
            self._redraw()

    config = configure

    def cget(self, key):
        if key == 'state':
            return self._state
        if key == 'text':
            return self._text
        if key == 'command':
            return self._command
        if key == 'variable':
            return self._var
        return super().cget(key)

    def _redraw(self):
        if not self.winfo_exists():
            return
        self.delete('all')
        w = max(self.winfo_width(), int(super().cget('width')))
        h = max(self.winfo_height(), 24)
        cy = h / 2
        on = bool(self._var.get())
        disabled = self._state == 'disabled'

        if self._text and self._text_side == 'left':
            tx1 = w - self._track_w - 2
            self.create_text(2, cy, text=self._text, anchor='w',
                             fill=DISABLED_FG if disabled else self._text_color, font=self._font)
        else:
            tx1 = 2
            if self._text:
                self.create_text(tx1 + self._track_w + 10, cy, text=self._text, anchor='w',
                                 fill=DISABLED_FG if disabled else self._text_color, font=self._font)

        ty1 = cy - self._track_h / 2
        tx2 = tx1 + self._track_w
        ty2 = ty1 + self._track_h
        track_fill = (TEAL_SOFT if on else LINE) if disabled else (TEAL if on else LINE_STRONG)
        outline = TEAL if self._focused and not disabled else ''
        rounded_rect(self, tx1, ty1, tx2, ty2, self._track_h / 2, fill=track_fill, outline=outline)

        pad = 2.5
        knob_d = self._track_h - pad * 2
        kx1 = (tx2 - pad - knob_d) if on else (tx1 + pad)
        knob_fill = MUTED if disabled else '#ffffff'
        self.create_oval(kx1, ty1 + pad, kx1 + knob_d, ty1 + pad + knob_d, fill=knob_fill, outline='')


class SlimScrollbar(tk.Canvas):
    """Auto-hiding 6px pill scrollbar; stays completely invisible when content fits."""

    def __init__(self, parent, command=None, *, bg=None, thumb=LINE_STRONG, hover=MUTED, width=10):
        super().__init__(parent, width=width, bg=bg or parent.cget('bg'),
                         highlightthickness=0, bd=0)
        self._command = command
        self._thumb = thumb
        self._hover = hover
        self._first = 0.0
        self._last = 1.0
        self._hovered = False
        self._dragging = False
        self._drag_offset = 0.0

        self.bind('<Configure>', lambda e: self._redraw())
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<ButtonPress-1>', self._on_press)
        self.bind('<B1-Motion>', self._on_drag)
        self.bind('<ButtonRelease-1>', self._on_release)

    def set(self, first, last):
        self._first = max(0.0, min(1.0, float(first)))
        self._last = max(0.0, min(1.0, float(last)))
        self._redraw()

    def _set_hover(self, hovered):
        self._hovered = hovered
        self._redraw()

    def _visible(self):
        return (self._last - self._first) < 0.995

    def _thumb_bounds(self):
        h = max(1, self.winfo_height())
        y1 = self._first * h
        y2 = self._last * h
        min_h = min(28, h * 0.4)
        if y2 - y1 < min_h:
            center = (y1 + y2) / 2
            y1 = max(0, min(h - min_h, center - min_h / 2))
            y2 = y1 + min_h
        return y1, y2

    def _on_press(self, event):
        if not self._visible() or not self._command:
            return
        y1, y2 = self._thumb_bounds()
        if y1 <= event.y <= y2:
            self._dragging = True
            self._drag_offset = event.y - y1
        else:
            h = max(1, self.winfo_height())
            span = self._last - self._first
            target = max(0.0, min(1.0 - span, (event.y / h) - span / 2))
            self._command('moveto', target)

    def _on_drag(self, event):
        if not self._dragging or not self._command:
            return
        h = max(1, self.winfo_height())
        y1, y2 = self._thumb_bounds()
        thumb_h = y2 - y1
        max_y = max(1, h - thumb_h)
        frac = max(0.0, min(1.0, (event.y - self._drag_offset) / max_y))
        span = self._last - self._first
        self._command('moveto', frac * max(0.0, 1.0 - span))

    def _on_release(self, event):
        self._dragging = False
        self._redraw()

    def _redraw(self):
        self.delete('all')
        if not self._visible():
            return
        w = max(6, self.winfo_width())
        y1, y2 = self._thumb_bounds()
        color = self._hover if (self._hovered or self._dragging) else self._thumb
        pad_x = max(1, (w - 5) / 2)
        rounded_rect(self, pad_x, max(2, y1 + 2), w - pad_x, max(y1 + 8, y2 - 2), 3, fill=color)


class Waveform(tk.Canvas):
    """Decorative idle mark; live movement is driven only by captured audio levels."""

    def __init__(self, parent, height=40, **kwargs):
        super().__init__(parent, bg=parent.cget('bg'), height=height,
                         highlightthickness=0, bd=0, **kwargs)
        self.level = None
        self.phase = 0
        self.bind('<Configure>', lambda event: self.draw())

    def update_level(self, level=None):
        self.level = level
        self.phase += .38
        self.draw()

    def draw(self):
        self.delete('all')
        width, height = self.winfo_width(), self.winfo_height()
        if width < 10:
            return
        count = min(48, max(16, width // 10))
        gap = min(10, (width - 24) / max(1, count - 1))
        left = (width - (count - 1) * gap) / 2
        start, end = (70, 217, 184), (158, 140, 252)
        base = (20, 23, 29)
        for index in range(count):
            x = index / max(1, count - 1)
            rgb = tuple(int(a + (b - a) * x) for a, b in zip(start, end))
            envelope = .18 + .82 * math.sin(math.pi * x) ** 2
            if self.level is None:
                amplitude = 2 + (5 + 6 * abs(math.sin(index * .52))) * envelope
                blended = tuple(int(b + (c - b) * .38) for b, c in zip(base, rgb))
                color = '#%02x%02x%02x' % blended
            else:
                amplitude = 2 + min(1, self.level * 5) * (height * .40) * envelope * (.38 + .62 * abs(math.sin(index * .54 + self.phase)))
                color = '#%02x%02x%02x' % rgb
            xx = left + index * gap
            self.create_line(xx, height / 2 - amplitude, xx, height / 2 + amplitude,
                             fill=color, width=2.5, capstyle='round')


class RecordingDot(tk.Canvas):
    """Small live-recording mark; pulses once per five poll ticks."""

    def __init__(self, parent):
        super().__init__(parent, width=12, height=12, bg=parent.cget('bg'), highlightthickness=0, bd=0)
        self.active, self.ticks, self.fill = False, 0, LINE
        self.dot = self.create_oval(2, 2, 10, 10, fill=LINE, outline='')

    def set_active(self, active):
        if active != self.active:
            self.active, self.ticks = active, 0
            self.paint(RECORDING if active else LINE)

    def tick(self):
        if not self.active:
            self.paint(LINE)
            return
        self.ticks += 1
        self.paint(RECORDING_DIM if self.ticks // 5 % 2 else RECORDING)

    def paint(self, fill):
        self.fill = fill
        self.itemconfigure(self.dot, fill=fill)


class AudioMeter(tk.Canvas):
    """Slim rounded continuous audio level bar."""

    def __init__(self, parent, color=TEAL):
        super().__init__(parent, height=6, bg=parent.cget('bg'), highlightthickness=0, bd=0)
        self.level, self.color = 0, color
        self.bind('<Configure>', lambda event: self.draw())

    def __setitem__(self, key, value):
        if key == 'value':
            self.level = max(0, min(1, float(value)))
            self.draw()
        else:
            super().__setitem__(key, value)

    def draw(self):
        self.delete('all')
        w = max(8, self.winfo_width())
        h = max(4, self.winfo_height())
        rounded_rect(self, 0, 1, w - 1, h - 1, (h - 2) / 2, fill=SURFACE_2)
        if self.level > .003:
            fill_w = max(h, min(w - 1, int(min(1.0, self.level * 5.0) * (w - 1))))
            rounded_rect(self, 0, 1, fill_w, h - 1, (h - 2) / 2, fill=self.color)
