"""A wrapped, keyboard-accessible reader for local meeting transcripts."""
from __future__ import annotations

import tkinter as tk

from signal_theme import CARD, LINE_STRONG, MUTED, SUBTLE, TEAL, TEXT, SlimScrollbar


class TranscriptView(tk.Frame):
    """Transcript turns with the small Treeview interface used by MeetingScribe.

    A single Text widget keeps long meetings responsive and lets Tk handle word
    wrapping when the window changes size. The text is read-only; correction is
    delegated to the application's double-click handler (also invoked by Enter).
    """

    COLORS = ('#9e8cfc', '#e99a86', '#7ab8f5', '#e5b869', '#d895c7')

    def __init__(self, parent, background=CARD, **kwargs):
        super().__init__(parent, background=background, **kwargs)
        self._background = background
        self._rows = {}
        self._order = []
        self._selected = None
        self._serial = 0
        self._speaker_colors = {}
        self._edit_callback = None

        self._text = tk.Text(
            self, wrap='word', background=background, foreground=TEXT,
            font=('Segoe UI', 11), borderwidth=0, highlightthickness=1,
            highlightbackground=background, highlightcolor=LINE_STRONG,
            padx=20, pady=8, cursor='arrow', takefocus=True, state='disabled',
            insertwidth=0, selectbackground='#253042', selectforeground=TEXT,
            height=8, width=40, exportselection=False, undo=False,
        )
        self._text.pack(side='left', fill='both', expand=True)
        self._scroll = SlimScrollbar(self, command=self._text.yview, bg=background)
        self._scroll.pack(side='right', fill='y', padx=(0, 3), pady=4)
        self._text.configure(yscrollcommand=self._scroll.set)
        self._text.tag_configure('header', font=('Segoe UI Semibold', 10),
                                 spacing1=14, spacing3=4, lmargin1=4, lmargin2=4)
        self._text.tag_configure('time', foreground=SUBTLE, font=('Segoe UI', 9))
        self._text.tag_configure('body', lmargin1=22, lmargin2=22,
                                 rmargin=16, spacing1=0, spacing2=4, spacing3=12)
        self._text.tag_configure('selected', background='#1c222d')
        self._text.bind('<Button-1>', self._on_click)
        self._text.bind('<Double-Button-1>', self._on_edit)
        self._text.bind('<Up>', lambda event: self._move(-1))
        self._text.bind('<Down>', lambda event: self._move(1))
        self._text.bind('<Home>', lambda event: self._select_edge(False))
        self._text.bind('<End>', lambda event: self._select_edge(True))
        self._text.bind('<Return>', self._on_edit)
        self._text.bind('<KP_Enter>', self._on_edit)
        self._text.bind('<Tab>', lambda event: self._move_focus(False))
        self._text.bind('<Shift-Tab>', lambda event: self._move_focus(True))
        self._text.bind('<Control-c>', self._copy_selected)
        self._text.bind('<Control-C>', self._copy_selected)

        self._empty = tk.Frame(self, background=background)
        tk.Label(self._empty, text='\u25ce', font=('Segoe UI', 24),
                 foreground=TEAL, background=background).pack(pady=(0, 8))
        tk.Label(self._empty, text='Your conversation, ready to read',
                 font=('Segoe UI Semibold', 13), foreground=TEXT,
                 background=background).pack()
        self._empty_hint = tk.Label(
            self._empty,
            text='Your transcript appears after recording.\n'
                 'Speaker labels, timestamps, and edits stay on this PC.',
            font=('Segoe UI', 9), foreground=MUTED, background=background,
            justify='center', wraplength=400,
        )
        self._empty_hint.pack(pady=(6, 0))
        self.bind('<Configure>', self._on_resize)
        self._show_empty()

    def bind(self, sequence=None, func=None, add=None):
        if sequence in ('<Double-1>', '<Double-Button-1>') and func is not None:
            self._edit_callback = func
            return self._text.bind('<Double-Button-1>', self._on_edit)
        return super().bind(sequence, func, add)

    def get_children(self, item=None):
        return tuple(self._order) if not item else ()

    def insert(self, parent, index, iid=None, values=(), **kwargs):
        if parent:
            raise ValueError('Transcript turns cannot have child rows.')
        if len(values) != 3:
            raise ValueError('A transcript turn needs time, speaker, and text.')
        self._serial += 1
        iid = str(iid) if iid is not None else f'turn-{self._serial}'
        if iid in self._rows:
            raise ValueError(f'Transcript row {iid!r} already exists.')
        position = len(self._order) if index == 'end' else max(0, min(int(index), len(self._order)))
        at = ('end-1c' if position == len(self._order)
              else str(self._text.tag_ranges(self._rows[self._order[position]]['tag'])[0]))
        when, speaker, body = (str(value) for value in values)
        tag = f'turn_{self._serial}'
        color_tag = self._color_tag(speaker)
        self._text.configure(state='normal')
        self._text.mark_set('turn_end', at)
        self._text.mark_gravity('turn_end', 'right')
        self._text.insert('turn_end', f'\u25cf  {speaker}', (tag, 'header', color_tag))
        self._text.insert('turn_end', f'    {when}\n', (tag, 'header', 'time'))
        self._text.insert('turn_end', body.strip() + '\n', (tag, 'body'))
        self._text.mark_unset('turn_end')
        self._text.configure(state='disabled')
        self._rows[iid] = {'tag': tag, 'values': (when, speaker, body)}
        self._order.insert(position, iid)
        self._empty.place_forget()
        return iid

    def delete(self, *items):
        targets = {str(item) for item in items if str(item) in self._rows}
        if not targets:
            return
        self._text.configure(state='normal')
        if len(targets) == len(self._rows):
            self._text.delete('1.0', 'end')
            for row in self._rows.values():
                self._text.tag_delete(row['tag'])
            self._rows.clear()
            self._order.clear()
            self._selected = None
        else:
            for iid in targets:
                tag = self._rows.pop(iid)['tag']
                span = self._text.tag_ranges(tag)
                if span:
                    self._text.delete(span[0], span[-1])
                self._text.tag_delete(tag)
                self._order.remove(iid)
                if self._selected == iid:
                    self._selected = None
        self._text.configure(state='disabled')
        self._show_empty()

    def selection(self):
        return (self._selected,) if self._selected is not None else ()

    def selection_set(self, iid):
        if isinstance(iid, (tuple, list)):
            iid = iid[0] if iid else None
        iid = str(iid) if iid is not None else None
        self._text.tag_remove('selected', '1.0', 'end')
        self._selected = iid if iid in self._rows else None
        if self._selected is not None:
            span = self._text.tag_ranges(self._rows[self._selected]['tag'])
            if span:
                self._text.tag_add('selected', span[0], span[-1])
                self._text.tag_raise('selected')
        self.event_generate('<<TreeviewSelect>>')

    def see(self, iid):
        if str(iid) in self._rows:
            span = self._text.tag_ranges(self._rows[str(iid)]['tag'])
            if span:
                self._text.see(span[0])

    def yview(self, *args):
        return self._text.yview(*args)

    def focus_set(self):
        self._text.focus_set()

    def _color_tag(self, speaker):
        if speaker not in self._speaker_colors:
            color = TEAL if speaker.casefold() == 'you' else self.COLORS[len(self._speaker_colors) % len(self.COLORS)]
            tag = f'speaker_{len(self._speaker_colors)}'
            self._speaker_colors[speaker] = tag
            self._text.tag_configure(tag, foreground=color)
        return self._speaker_colors[speaker]

    def _show_empty(self):
        if not self._rows:
            self._empty.place(relx=.5, rely=.46, anchor='center')
        else:
            self._empty.place_forget()

    def _on_resize(self, event):
        self._empty_hint.configure(wraplength=max(180, min(420, event.width - 60)))

    def _row_at(self, event):
        tags = self._text.tag_names(self._text.index(f'@{event.x},{event.y}'))
        for iid in self._order:
            if self._rows[iid]['tag'] in tags:
                return iid
        return None

    def _on_click(self, event):
        self._text.focus_set()
        iid = self._row_at(event)
        if iid is not None:
            self.selection_set(iid)
        return 'break'

    def _on_edit(self, event):
        if getattr(event, 'num', None) == 1:
            self._on_click(event)
        if self._selected is not None and self._edit_callback is not None:
            self._edit_callback(event)
        return 'break'

    def _move(self, direction):
        if not self._order:
            return 'break'
        position = (self._order.index(self._selected) + direction
                    if self._selected in self._rows else (0 if direction > 0 else len(self._order) - 1))
        iid = self._order[max(0, min(position, len(self._order) - 1))]
        self.selection_set(iid)
        self.see(iid)
        return 'break'

    def _select_edge(self, end):
        if self._order:
            iid = self._order[-1 if end else 0]
            self.selection_set(iid)
            self.see(iid)
        return 'break'

    def _copy_selected(self, event=None):
        if self._selected in self._rows:
            when, speaker, body = self._rows[self._selected]['values']
            self.clipboard_clear()
            self.clipboard_append(f'[{when}] {speaker}: {body}')
        return 'break'

    def _move_focus(self, backwards):
        target = self._text.tk_focusPrev() if backwards else self._text.tk_focusNext()
        if target is not None:
            target.focus_set()
        return 'break'
