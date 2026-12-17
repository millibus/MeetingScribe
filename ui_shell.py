"""Signal desktop layout. Recording and transcription live in app.py."""
from __future__ import annotations
import json
from datetime import datetime
import tkinter as tk
from tkinter import ttk

from core import timestamp
from signal_theme import (
    BG, SIDEBAR, CARD, SURFACE_2, FIELD, LINE, LINE_STRONG, TEXT, MUTED, SUBTLE,
    TEAL, TEAL_HOVER, TEAL_INK, TEAL_SOFT,
    VIOLET, VIOLET_SOFT,
    CORAL, CORAL_HOVER, CORAL_INK, CORAL_SOFT,
    configure_styles, label, card,
    Waveform, AudioMeter, RecordingDot, PillButton, StatusPill, ToggleSwitch, SlimScrollbar,
)
from transcript_view import TranscriptView
from live_speakers import speaker_label


class SignalShell:
    def build_interface(self):
        configure_styles(self)
        self.configure(bg=BG)
        self.page = 'capture'
        self.title_var = tk.StringVar(value='Untitled meeting')
        self.count_var = tk.StringVar(value='Automatic')
        self.status = tk.StringVar(value='Preparing your workspace…')
        self.signal_status = tk.StringVar(value='Audio meters activate when recording starts. English transcription.')
        self.location = tk.StringVar(value=str(self.output_root))
        self.root_location = tk.StringVar(value=str(self.output_root))

        side = tk.Frame(self, bg=SIDEBAR, width=194)
        side.pack(side='left', fill='y')
        side.pack_propagate(False)
        tk.Frame(self, bg=LINE, width=1).pack(side='left', fill='y')

        brand = tk.Frame(side, bg=SIDEBAR)
        brand.pack(fill='x', padx=16, pady=(24, 24))
        mark = tk.Canvas(brand, width=26, height=28, bg=SIDEBAR, highlightthickness=0, bd=0)
        mark.pack(side='left', padx=(0, 9))
        for x, h, c in [(4, 8, TEAL), (10, 18, '#5cc9e5'), (16, 24, '#80a4f5'), (22, 12, VIOLET)]:
            mark.create_line(x, 14 - h / 2, x, 14 + h / 2, fill=c, width=3, capstyle='round')
        label(brand, 'MeetingScribe', size=12, bold=True).pack(side='left')

        self.new_btn = ttk.Button(side, text='＋   New meeting', style='Selected.Nav.TButton', command=self.new_meeting)
        self.new_btn.pack(fill='x', padx=10, pady=2)
        self.current_btn = ttk.Button(side, text='◉   Current', style='Nav.TButton', command=self.show_current)
        self.current_btn.pack(fill='x', padx=10, pady=2)
        self.library_btn = ttk.Button(side, text='▤   Recordings', style='Nav.TButton', command=self.show_library)
        self.library_btn.pack(fill='x', padx=10, pady=2)
        self.settings_btn = ttk.Button(side, text='⚙   Settings', style='Nav.TButton', command=lambda: self.show_page('settings'))
        self.settings_btn.pack(fill='x', padx=10, pady=2)

        local = card(side, bg=CARD, border=LINE)
        local.pack(side='bottom', fill='x', padx=12, pady=16)
        local_inner = tk.Frame(local, bg=CARD)
        local_inner.pack(fill='x', padx=11, pady=9)
        label(local_inner, '●  On-device only', color=TEAL, size=9, bold=True).pack(anchor='w')
        label(local_inner, 'No bot · No cloud', color=SUBTLE, size=8).pack(anchor='w', pady=(2, 0))

        main = tk.Frame(self, bg=BG)
        main.pack(fill='both', expand=True, padx=28, pady=(20, 14))

        header = tk.Frame(main, bg=BG)
        header.pack(fill='x', pady=(0, 14))
        title_row = tk.Frame(header, bg=BG)
        title_row.pack(fill='x')
        self.badge = StatusPill(title_row, text='●  Ready', fg=TEAL, bg=TEAL_SOFT)
        self.badge.pack(side='right', padx=(14, 0))
        self.title_entry = ttk.Entry(title_row, textvariable=self.title_var, style='Title.TEntry',
                                     font=('Segoe UI Semibold', 21))
        self.title_entry.pack(side='left', fill='x', expand=True)
        self.heading = label(title_row, '', size=21, bold=True, anchor='w')
        self.subtitle = label(header, '', color=MUTED, size=9)

        footer = tk.Frame(main, bg=BG)
        footer.pack(side='bottom', fill='x', pady=(8, 0))
        tk.Frame(footer, bg=LINE, height=1).pack(fill='x', pady=(0, 8))
        footer_row = tk.Frame(footer, bg=BG)
        footer_row.pack(fill='x')
        self.folder_btn = ttk.Button(footer_row, text='Show files  ↗', style='Ghost.TButton', command=self.show_files)
        self.folder_btn.pack(side='right')
        self.choose_btn = ttk.Button(footer_row, text='Save location', style='Ghost.TButton', command=self.choose_location)
        self.choose_btn.pack(side='right', padx=(8, 4))
        path_col = tk.Frame(footer_row, bg=BG)
        path_col.pack(side='left', fill='x', expand=True)
        self.location_caption = label(path_col, 'SAVE NEW MEETINGS TO', size=7, color=SUBTLE, bold=True)
        self.location_caption.pack(anchor='w')
        self.path_label = label(path_col, textvariable=self.location, size=8, color=MUTED, anchor='w', justify='left')
        self.path_label.pack(anchor='w', pady=(1, 0))
        footer.bind('<Configure>', lambda e: self.path_label.configure(wraplength=max(200, e.width - 240)))

        status_panel = tk.Frame(main, bg=BG)
        status_panel.pack(side='bottom', fill='x', pady=(10, 0))
        self.progress = ttk.Progressbar(status_panel, mode='indeterminate')
        self.progress.pack(fill='x', pady=(0, 6))
        self.status_label = label(status_panel, textvariable=self.status, size=9, color=TEXT, anchor='w', justify='left')
        self.status_label.pack(fill='x')
        self.signal_label = label(status_panel, textvariable=self.signal_status, size=8, color=MUTED, anchor='w', justify='left')
        self.signal_label.pack(fill='x', pady=(2, 0))
        status_panel.bind('<Configure>', lambda e: [
            w.configure(wraplength=max(200, e.width - 6)) for w in (self.status_label, self.signal_label)
        ])

        self.pages_area = tk.Frame(main, bg=BG)
        self.pages_area.pack(fill='both', expand=True)
        self.pages_area.rowconfigure(0, weight=1)
        self.pages_area.columnconfigure(0, weight=1)
        self.pages = {key: tk.Frame(self.pages_area, bg=BG) for key in ('capture', 'transcript', 'library', 'settings')}
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky='nsew')
        self.build_capture()
        self.build_transcript()
        self.build_library()
        self.build_settings()
        self.show_page('capture')

    def build_capture(self):
        page = self.pages['capture']
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)

        record = card(page)
        record.grid(row=0, column=0, sticky='nsew')

        top = tk.Frame(record, bg=CARD)
        top.pack(fill='x', padx=20, pady=(14, 12))
        self.recording_dot = RecordingDot(top)
        self.recording_dot.pack(side='left', padx=(0, 10))
        self.timer = label(top, '00:00:00', size=24, bold=True)
        self.timer.pack(side='left')
        actions = tk.Frame(top, bg=CARD)
        actions.pack(side='right')
        self.stop_btn = PillButton(actions, text='■   Finish & transcribe', command=self.stop,
                                   bg=CORAL, hover=CORAL_HOVER, fg=CORAL_INK, state='disabled')
        self.start_btn = PillButton(actions, text='●   Start recording', command=self.start,
                                    bg=TEAL, hover=TEAL_HOVER, fg=TEAL_INK)
        self.start_btn.pack()
        self.waveform = Waveform(top, width=100, height=34)
        self.waveform.pack(side='left', fill='x', expand=True, padx=20)

        tk.Frame(record, bg=LINE, height=1).pack(fill='x', padx=20)

        sources = tk.Frame(record, bg=CARD)
        sources.pack(fill='x', padx=20, pady=(12, 12))
        sources.columnconfigure(0, weight=1, uniform='source')
        sources.columnconfigure(1, weight=0)
        sources.columnconfigure(2, weight=1, uniform='source')
        tk.Frame(sources, bg=LINE, width=1).grid(row=0, column=1, sticky='ns', padx=16, pady=2)

        for col, title, hint, color in [
            (0, 'Your microphone', 'Labelled “You”', TEAL),
            (2, 'Meeting audio', 'Matches Teams output', VIOLET),
        ]:
            source = tk.Frame(sources, bg=CARD)
            source.grid(row=0, column=col, sticky='nsew')
            src_head = tk.Frame(source, bg=CARD)
            src_head.pack(fill='x', pady=(0, 6))
            label(src_head, '●  ', color=color, size=9).pack(side='left')
            label(src_head, title, color=TEXT, bold=True, size=10).pack(side='left')
            label(src_head, hint, color=SUBTLE, size=8).pack(side='right')
            combo = ttk.Combobox(source, state='readonly', width=12)
            combo.pack(fill='x', pady=(0, 7))
            meter = AudioMeter(source, color=color)
            meter.pack(fill='x')
            if col == 0:
                self.mic, self.mic_meter = combo, meter
            else:
                self.output, self.out_meter = combo, meter

        tk.Frame(record, bg=LINE, height=1).pack(fill='x')
        options = tk.Frame(record, bg=SURFACE_2)
        options.pack(fill='x')
        options_inner = tk.Frame(options, bg=SURFACE_2)
        options_inner.pack(fill='x', padx=16, pady=7)

        self.refresh_btn = ttk.Button(options_inner, text='↻  Refresh', style='Quiet.TButton', command=self.refresh)
        self.refresh_btn.pack(side='left')
        tk.Frame(options_inner, bg=LINE_STRONG, width=1, height=14).pack(side='left', padx=10)
        label(options_inner, 'Other speakers', color=MUTED, size=9).pack(side='left', padx=(0, 6))
        self.count = ttk.Combobox(options_inner, textvariable=self.count_var,
                                  values=['Automatic'] + list(map(str, range(1, 31))),
                                  state='readonly', width=10, style='Compact.TCombobox')
        self.count.pack(side='left')

        self.live_enabled = tk.BooleanVar(value=self.saved_devices.get('live_preview', True))
        self.live_toggle = ToggleSwitch(options_inner, text='Live draft', variable=self.live_enabled,
                                        text_side='left', text_color=MUTED)
        self.live_toggle.pack(side='right')
        self.mute_note = label(options_inner, 'Mic records even when muted in Teams', color=SUBTLE, size=8)
        self.mute_note.pack(side='right', padx=(12, 16))
        options_inner.bind('<Configure>', self._sync_mute_note_visibility)

        live = card(page)
        live.grid(row=1, column=0, sticky='nsew', pady=(12, 0))
        self.live_card = live

        self.live_body = tk.Frame(live, bg=CARD)
        self.live_body.pack(fill='both', expand=True)

        self.people_rail = tk.Frame(self.live_body, bg=SURFACE_2, width=212)
        self.people_rail.pack_propagate(False)
        self.people_divider = tk.Frame(self.live_body, bg=LINE, width=1)

        people_head = tk.Frame(self.people_rail, bg=SURFACE_2)
        people_head.pack(fill='x', padx=14, pady=(11, 8))
        label(people_head, 'SPEAKERS', color=MUTED, size=8, bold=True).pack(side='left')
        tk.Frame(self.people_rail, bg=LINE, height=1).pack(fill='x')

        self.name_save_status = tk.StringVar(value='Provisional voice matches')
        label(self.people_rail, textvariable=self.name_save_status, color=SUBTLE, size=8,
              wraplength=184, justify='left', anchor='w').pack(side='bottom', fill='x', padx=14, pady=(6, 10))
        tk.Frame(self.people_rail, bg=LINE, height=1).pack(side='bottom', fill='x')

        scroll_area = tk.Frame(self.people_rail, bg=SURFACE_2)
        scroll_area.pack(fill='both', expand=True, padx=(12, 4), pady=8)
        self.names_canvas = tk.Canvas(scroll_area, bg=SURFACE_2, highlightthickness=0, bd=0, width=176)
        names_scroll = SlimScrollbar(scroll_area, command=self.names_canvas.yview, bg=SURFACE_2)
        names_scroll.pack(side='right', fill='y')
        self.names_canvas.pack(side='left', fill='both', expand=True)
        self.names_canvas.configure(yscrollcommand=names_scroll.set)
        self.names_inner = tk.Frame(self.names_canvas, bg=SURFACE_2)
        self.names_window = self.names_canvas.create_window(0, 0, window=self.names_inner, anchor='nw')
        self.names_inner.bind('<Configure>', lambda e: self.names_canvas.configure(scrollregion=self.names_canvas.bbox('all')))
        self.names_canvas.bind('<Configure>', lambda e: self.names_canvas.itemconfigure(self.names_window, width=e.width))
        self.live_name_entries = {}

        self.draft_col = tk.Frame(self.live_body, bg=CARD)
        self.draft_col.pack(side='left', fill='both', expand=True)

        self.live_head = tk.Frame(self.draft_col, bg=CARD)
        label(self.live_head, 'LIVE DRAFT', color=MUTED, bold=True, size=8).pack(side='left')
        self.live_status = tk.StringVar(value='Start recording to see a local draft and detected speakers.')
        self.hero_note = label(self.live_head, textvariable=self.live_status, color=SUBTLE, size=8, anchor='e', justify='right')
        self.hero_note.pack(side='right', fill='x', expand=True, padx=(12, 0))
        self.live_head_line = tk.Frame(self.draft_col, bg=LINE, height=1)

        reader = tk.Frame(self.draft_col, bg=CARD)
        reader.pack(fill='both', expand=True, padx=(14, 4), pady=8)
        self.live_text = tk.Text(
            reader, height=5, wrap='word', bg=CARD, fg=TEXT,
            font=('Segoe UI', 11), relief='flat', borderwidth=0, highlightthickness=0,
            padx=6, pady=6, state='disabled', selectbackground='#253042',
            selectforeground=TEXT, spacing2=3,
        )
        self.live_text.tag_configure('live_time', foreground=SUBTLE, font=('Segoe UI', 9))
        self.live_text.tag_configure('live_you', foreground=TEAL, font=('Segoe UI Semibold', 10))
        self.live_text.tag_configure('live_other', foreground=VIOLET, font=('Segoe UI Semibold', 10))
        self.live_text.pack(side='left', fill='both', expand=True)
        live_scroll = SlimScrollbar(reader, command=self.live_text.yview, bg=CARD)
        live_scroll.pack(side='right', fill='y', padx=(0, 2))
        self.live_text.configure(yscrollcommand=live_scroll.set)

        self.live_empty = tk.Frame(self.draft_col, bg=CARD)
        label(self.live_empty, '◎', color=TEAL, size=20).pack(pady=(0, 6))
        self.live_empty_title = label(self.live_empty, 'Live draft ready', color=TEXT, size=11, bold=True)
        self.live_empty_title.pack()
        self.live_empty_desc = label(
            self.live_empty,
            'Local transcript and detected speakers appear here once recording starts.',
            color=MUTED, size=9, justify='center', wraplength=380,
        )
        self.live_empty_desc.pack(pady=(4, 0))

        self.live_enabled.trace_add('write', lambda *_: self._sync_live_layout())
        self._sync_live_layout()

    def _sync_mute_note_visibility(self, event=None):
        width = event.width if event else self.winfo_width()
        if width < 760:
            if self.mute_note.winfo_manager():
                self.mute_note.pack_forget()
        elif not self.mute_note.winfo_manager():
            self.mute_note.pack(side='right', padx=(12, 16))

    def _sync_live_layout(self):
        has_speakers = bool(self.live_name_vars)
        if has_speakers:
            if not self.people_rail.winfo_manager():
                self.people_rail.pack(side='right', fill='y', before=self.draft_col)
                self.people_divider.pack(side='right', fill='y', before=self.draft_col)
        else:
            self.people_rail.pack_forget()
            self.people_divider.pack_forget()

        active_stream = bool(self.recorder or self.busy or self.live_rows)
        if active_stream:
            self.live_empty.place_forget()
            if not self.live_head.winfo_manager():
                self.live_head.pack(side='top', fill='x', padx=20, pady=(10, 7), before=self.live_text.master)
                self.live_head_line.pack(side='top', fill='x', before=self.live_text.master)
        else:
            self.live_head.pack_forget()
            self.live_head_line.pack_forget()
            enabled = bool(self.live_enabled.get())
            self.live_empty_title.configure(text='Live draft ready' if enabled else 'Live draft is off')
            self.live_empty_desc.configure(
                text=('Local transcript and detected speakers appear here once recording starts.'
                      if enabled else 'Audio will still be saved and transcribed locally after you finish.')
            )
            self.live_empty.place(relx=0.5, rely=0.5, anchor='center')

    def reset_live_view(self):
        if self.name_save_after:
            self.after_cancel(self.name_save_after)
            self.name_save_after = None
        self.live_rows = []
        self.live_name_vars = {}
        self.live_name_entries = {}
        for child in self.names_inner.winfo_children():
            child.destroy()
        self.name_save_status.set('Provisional voice matches')
        self.live_text.configure(state='normal')
        self.live_text.delete('1.0', 'end')
        self.live_text.configure(state='disabled')
        self.live_status.set('Waiting for speech…' if self.live_enabled.get() else 'Live preview is off. Audio will be transcribed after recording.')
        self._sync_live_layout()

    def sync_live_speakers(self, keys, saved=None):
        for key in keys:
            if key != 'You' and (not key.startswith('live:') or not key[5:].isdigit() or not 1 <= int(key[5:]) <= 30):
                continue
            if key in self.live_name_vars:
                continue
            row_head = tk.Frame(self.names_inner, bg=SURFACE_2)
            row_head.pack(fill='x', pady=(6, 3))
            dot_color = TEAL if key == 'You' else VIOLET
            label(row_head, '● ', size=8, color=dot_color).pack(side='left')
            label(row_head, speaker_label(key), size=9, color=MUTED).pack(side='left')
            var = tk.StringVar(value=(saved or {}).get(key, ''))
            entry = ttk.Entry(self.names_inner, textvariable=var, width=18)
            entry.configure(validate='key', validatecommand=(self.register(lambda value: len(value) <= 80), '%P'))
            entry.pack(fill='x', pady=(0, 6), padx=(0, 4))
            entry.configure(state='normal' if self.recorder and not self.busy else 'disabled')
            entry.bind('<FocusOut>', lambda event: self.persist_live_names())
            entry.bind('<Return>', lambda event: self.persist_live_names())
            entry.bind('<FocusIn>', lambda event, w=entry: self.names_canvas.yview_moveto(
                max(0, w.winfo_y() - 15) / max(1, self.names_inner.winfo_height())))
            var.trace_add('write', self.queue_name_save)
            self.live_name_vars[key], self.live_name_entries[key] = var, entry
        self._sync_live_layout()

    def update_live_view(self, preview):
        self.live_status.set(preview['state'])
        if preview.get('rows') is None:
            return
        self.live_rows = preview['rows']
        keys = list(preview.get('speakers', []))
        for row in self.live_rows:
            if row['speaker'] not in keys:
                keys.append(row['speaker'])
        self.sync_live_speakers(keys)
        self.render_live_rows()
        self._sync_live_layout()

    def render_live_rows(self):
        at_bottom = self.live_text.yview()[1] >= .98
        old_position = self.live_text.yview()[0]
        names = {key: ' '.join(var.get().split()) for key, var in self.live_name_vars.items() if var.get().strip()}
        text = '\n\n'.join(f"[{timestamp(row['start'])}] {names.get(row['speaker'], speaker_label(row['speaker']))}: {row['text']}" for row in self.live_rows)
        if text == self.live_text.get('1.0', 'end-1c'):
            return
        self.live_text.configure(state='normal')
        self.live_text.delete('1.0', 'end')
        for idx, row in enumerate(self.live_rows):
            if idx:
                self.live_text.insert('end', '\n\n')
            speaker_tag = 'live_you' if row['speaker'] == 'You' else 'live_other'
            display_name = names.get(row['speaker'], speaker_label(row['speaker']))
            self.live_text.insert('end', f"[{timestamp(row['start'])}] ", ('live_time',))
            self.live_text.insert('end', f"{display_name}:", (speaker_tag,))
            self.live_text.insert('end', f" {row['text']}")
        self.live_text.configure(state='disabled')
        if at_bottom:
            self.live_text.see('end')
        else:
            self.live_text.yview_moveto(old_position)

    def build_transcript(self):
        page = self.pages['transcript']
        toolbar = tk.Frame(page, bg=BG)
        toolbar.pack(fill='x', pady=(0, 12))
        self.rename_btn = ttk.Button(toolbar, text='Rename speaker', command=self.rename, state='disabled')
        self.rename_btn.pack(side='left')
        self.edit_btn = ttk.Button(toolbar, text='Edit text', command=self.edit, state='disabled')
        self.edit_btn.pack(side='left', padx=8)
        self.retry_btn = ttk.Button(toolbar, text='Transcribe / retry', style='Ghost.TButton', command=self.transcribe, state='disabled')
        self.retry_btn.pack(side='left')
        self.save_btn = PillButton(toolbar, text='↓  Save Word + text', command=self.save,
                                   bg=TEAL, hover=TEAL_HOVER, fg=TEAL_INK, height=34, pad_x=18, state='disabled')
        self.save_btn.pack(side='right')
        self.copy_btn = ttk.Button(toolbar, text='Copy Markdown', command=self.copy_markdown, state='disabled')
        self.copy_btn.pack(side='right', padx=(0, 10))

        reader = card(page)
        reader.pack(fill='both', expand=True)
        head = tk.Frame(reader, bg=CARD)
        head.pack(fill='x', padx=22, pady=(12, 10))
        self.transcript_meta = label(head, 'CONVERSATION', color=MUTED, size=8, bold=True)
        self.transcript_meta.pack(side='left')
        label(head, 'Double-click any turn to edit', color=SUBTLE, size=8).pack(side='right')
        tk.Frame(reader, bg=LINE, height=1).pack(fill='x')
        self.tree = TranscriptView(reader, background=CARD)
        self.tree.pack(fill='both', expand=True, padx=2, pady=(2, 6))
        self.tree.bind('<Double-1>', self.edit)

    def build_library(self):
        page = self.pages['library']
        top = tk.Frame(page, bg=BG)
        top.pack(fill='x', pady=(0, 12))
        self.open_btn = ttk.Button(top, text='Open from folder…', command=self.open_meeting)
        self.open_btn.pack(side='right')
        self.library_note = label(top, 'Double-click a meeting to open its transcript.', color=MUTED, size=9)
        self.library_note.pack(side='left', pady=4)

        panel = card(page)
        panel.pack(fill='both', expand=True)
        self.library_tree = ttk.Treeview(panel, columns=('title', 'created', 'state'), show='headings', selectmode='browse')
        for key, title, width in [('title', 'MEETING', 380), ('created', 'RECORDED', 165), ('state', 'STATUS', 140)]:
            self.library_tree.heading(key, text=title, anchor='w')
            self.library_tree.column(key, width=width, minwidth=80, stretch=key == 'title')
        self.library_tree.pack(side='left', fill='both', expand=True, padx=(8, 0), pady=8)
        bar = SlimScrollbar(panel, command=self.library_tree.yview, bg=CARD)
        bar.pack(side='right', fill='y', padx=(0, 4), pady=8)
        self.library_tree.configure(yscrollcommand=bar.set)
        self.library_tree.bind('<Double-1>', self.open_library_selection)
        self.library_tree.bind('<Return>', self.open_library_selection)
        self.library_folders = {}

    def build_settings(self):
        page = self.pages['settings']
        scroll_host = tk.Frame(page, bg=BG)
        scroll_host.pack(fill='both', expand=True)
        canvas = tk.Canvas(scroll_host, bg=BG, highlightthickness=0, bd=0)
        bar = SlimScrollbar(scroll_host, command=canvas.yview, bg=BG)
        bar.pack(side='right', fill='y', padx=(4, 0))
        canvas.pack(side='left', fill='both', expand=True)
        canvas.configure(yscrollcommand=bar.set)

        inner = tk.Frame(canvas, bg=BG)
        win_id = canvas.create_window(0, 0, window=inner, anchor='nw')
        inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(win_id, width=e.width))

        storage = card(inner)
        storage.pack(fill='x', pady=(0, 12))
        s_body = tk.Frame(storage, bg=CARD)
        s_body.pack(fill='x', padx=22, pady=18)
        s_top = tk.Frame(s_body, bg=CARD)
        s_top.pack(fill='x')
        s_titles = tk.Frame(s_top, bg=CARD)
        s_titles.pack(side='left', fill='x', expand=True)
        label(s_titles, 'Recordings folder', size=11, bold=True).pack(anchor='w')
        label(s_titles, 'Audio tracks and transcripts stay on this computer.', color=MUTED, size=9).pack(anchor='w', pady=(2, 0))
        self.settings_location_btn = ttk.Button(s_top, text='Choose folder…', command=self.choose_location)
        self.settings_location_btn.pack(side='right')
        path_box = card(s_body, bg=SURFACE_2, border=LINE)
        path_box.pack(fill='x', pady=(12, 0))
        path = label(path_box, textvariable=self.root_location, color=MUTED, size=9, justify='left', anchor='w')
        path.pack(fill='x', padx=12, pady=8)
        path_box.bind('<Configure>', lambda e: path.configure(wraplength=max(200, e.width - 24)))

        privacy = card(inner)
        privacy.pack(fill='x', pady=(0, 12))
        p_body = tk.Frame(privacy, bg=CARD)
        p_body.pack(fill='x', padx=22, pady=18)
        self.hide_capture = tk.BooleanVar(value=self.saved_devices.get('hide_from_capture', True))
        p_top = tk.Frame(p_body, bg=CARD)
        p_top.pack(fill='x')
        label(p_top, 'Hide from screen sharing', size=11, bold=True).pack(side='left')
        self.hide_capture_toggle = ToggleSwitch(p_top, text='', variable=self.hide_capture,
                                                command=self.apply_capture_privacy)
        self.hide_capture_toggle.pack(side='right')
        self.capture_privacy_hint = label(
            p_body,
            'Excludes MeetingScribe from screen shares and screenshots on Windows 10 (version 2004+) and Windows 11. '
            'Teams can keep showing the last visible frame if enabled during a window share — stop sharing, turn hiding on, then share again.',
            color=MUTED, size=9, justify='left', anchor='w', wraplength=640,
        )
        self.capture_privacy_hint.pack(anchor='w', fill='x', pady=(6, 0))
        self.capture_privacy_note = label(p_body, '', color=CORAL, size=9, justify='left', anchor='w', wraplength=640)
        p_body.bind('<Configure>', lambda e: [
            w.configure(wraplength=max(200, e.width - 10))
            for w in (self.capture_privacy_hint, self.capture_privacy_note)
        ])

        tips = card(inner)
        tips.pack(fill='x')
        t_body = tk.Frame(tips, bg=CARD)
        t_body.pack(fill='x', padx=22, pady=18)
        label(t_body, 'Quick audio tips', size=11, bold=True).pack(anchor='w', pady=(0, 10))
        grid = tk.Frame(t_body, bg=CARD)
        grid.pack(fill='x')
        grid.columnconfigure(0, weight=1, uniform='tip')
        grid.columnconfigure(1, weight=1, uniform='tip')
        tip_labels = []
        for idx, (title, detail) in enumerate([
            ('Bluetooth headsets', 'Connect your headset and join Teams first, then click Refresh. Match Meeting audio to the playback device Teams uses.'),
            ('Speaker names & exports', 'Detected voices appear beside the live draft as you record. Each meeting saves audio plus Word, text, and JSON locally.'),
        ]):
            col = tk.Frame(grid, bg=CARD)
            col.grid(row=0, column=idx, sticky='nsew', padx=(0, 14) if idx == 0 else (14, 0))
            label(col, title, size=10, bold=True, color=TEXT).pack(anchor='w', pady=(0, 4))
            dl = label(col, detail, size=9, color=MUTED, justify='left', anchor='w', wraplength=320)
            dl.pack(anchor='w', fill='x')
            tip_labels.append((col, dl))
        grid.bind('<Configure>', lambda e: [
            dl.configure(wraplength=max(160, (e.width // 2) - 24)) for _, dl in tip_labels
        ])

    def set_capture_privacy_note(self, text):
        self.capture_privacy_note.configure(text=text)
        if text:
            self.capture_privacy_note.pack(anchor='w', fill='x', pady=(6, 0), after=self.capture_privacy_hint)
        else:
            self.capture_privacy_note.pack_forget()

    def show_page(self, page):
        if (self.busy or self.recorder) and page != 'capture':
            return
        self.page = page
        self.pages[page].tkraise()
        self.title_entry.pack_forget()
        self.heading.pack_forget()
        titles = {'library': 'Recordings', 'settings': 'Settings', 'transcript': self.title_var.get()}
        if page in ('capture', 'transcript'):
            self.title_entry.pack(side='left', fill='x', expand=True)
        else:
            self.heading.configure(text=titles.get(page, ''))
            self.heading.pack(side='left', fill='x', expand=True)

        subtitles = {
            'capture': '',
            'transcript': '',
            'library': 'Saved locally in your recordings folder.',
            'settings': 'Preferences for your private meeting workspace.',
        }
        subtitle_text = subtitles[page]
        self.subtitle.configure(text=subtitle_text)
        if subtitle_text:
            self.subtitle.pack(anchor='w', pady=(4, 0))
        else:
            self.subtitle.pack_forget()

        if page == 'transcript':
            self.signal_label.pack_forget()
        else:
            self.signal_label.pack(fill='x', pady=(2, 0))

        for button in (self.new_btn, self.current_btn, self.library_btn, self.settings_btn):
            button.configure(style='Nav.TButton')
        active = {
            'capture': self.current_btn if self.folder else self.new_btn,
            'transcript': self.current_btn,
            'library': self.library_btn,
            'settings': self.settings_btn,
        }[page]
        active.configure(style='Selected.Nav.TButton')
        self.sync_location()

    def sync_location(self):
        self.root_location.set(str(self.output_root))
        show_current = self.folder and self.page in ('capture', 'transcript')
        self.location.set(str(self.folder if show_current else self.output_root))
        self.location_caption.configure(text='CURRENT MEETING FOLDER' if show_current else 'SAVE NEW MEETINGS TO')

    def sync_visual_state(self):
        if self.busy:
            text, color, bg = '●  Processing', VIOLET, VIOLET_SOFT
            self.live_status.set('Preparing the final transcript from saved audio…')
        elif self.recorder:
            text, color, bg = '●  Recording', CORAL, CORAL_SOFT
        elif self.transcript:
            text, color, bg = '✓  Transcript ready', TEAL, TEAL_SOFT
        else:
            text, color, bg = '●  Ready', TEAL, TEAL_SOFT
        self.badge.configure(text=text, fg=color, bg=bg)
        self.recording_dot.set_active(bool(self.recorder and not self.busy))
        self.start_btn.pack_forget()
        self.stop_btn.pack_forget()
        button = self.stop_btn if self.recorder or self.busy else self.start_btn
        button.pack()
        if not self.recorder:
            self.waveform.update_level(None)
        self._sync_live_layout()
        self.sync_location()

    def show_current(self):
        self.show_page('transcript' if self.folder and not self.recorder and not self.busy else 'capture')

    def new_meeting(self):
        if self.busy or self.recorder:
            return
        self.folder = self.transcript = None
        self.close_after_audio = self.close_after_processing = False
        self.manifest = {}
        self.tree.delete(*self.tree.get_children())
        self.reset_live_view()
        self.title_var.set('Untitled meeting')
        self.timer.configure(text='00:00:00')
        self.mic_meter['value'] = self.out_meter['value'] = 0
        self.set_busy(False)
        self.show_page('capture')
        self.status.set('Ready for a new meeting.')
        self.signal_status.set('Audio meters activate when recording starts. English transcription.')
        self.title_entry.focus_set()
        self.title_entry.selection_range(0, 'end')

    def show_library(self):
        if self.busy or self.recorder:
            return
        self.library_tree.delete(*self.library_tree.get_children())
        self.library_folders = {}
        skipped = 0
        try:
            paths = sorted(self.output_root.glob('*/meeting.json'), reverse=True)
            for path in paths:
                try:
                    meeting = json.loads(path.read_text(encoding='utf-8'))
                    key = str(len(self.library_folders))
                    created = meeting.get('created', '')
                    try:
                        created = datetime.fromisoformat(created).strftime('%b %d, %Y  %H:%M')
                    except (ValueError, TypeError):
                        pass
                    state = 'Transcript ready' if (path.parent / 'transcript.json').exists() else 'Audio saved'
                    self.library_tree.insert('', 'end', iid=key, values=(meeting.get('title', path.parent.name), created, state))
                    self.library_folders[key] = path.parent
                except (OSError, ValueError, TypeError, AttributeError):
                    skipped += 1
            self.library_note.configure(
                text=(f'{len(self.library_folders)} meetings · Double-click to open.'
                      if self.library_folders else 'No meetings here yet. Start a new meeting or open one from another folder.')
                + (f' {skipped} unreadable folders skipped.' if skipped else '')
            )
        except OSError as exc:
            self.library_note.configure(text=f'Cannot read this location: {exc}')
        self.show_page('library')

    def open_library_selection(self, event=None):
        selected = self.library_tree.selection()
        if selected and not self.busy and not self.recorder:
            self.load_meeting(self.library_folders[selected[0]])
