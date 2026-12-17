from __future__ import annotations
import json
import math
import os
import sys
from pathlib import Path
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from datetime import datetime
from core import (ROOT, DATA_ROOT, RESOURCE_ROOT, MODELS, default_meetings_folder, models_ready, save_json, process_meeting, export_transcript, timestamp,
                  count_words, reading_minutes, transcript_markdown, discard_meeting, transcript_paths)
from capture import Recorder, get_devices
from ui_shell import SignalShell
from signal_theme import BG, CARD, FIELD, LINE, TEXT, MUTED, TEAL
from live_transcription import LiveSession
from version import VERSION
from error_report import save_processing_error
from window_privacy import exclude_from_capture, top_level_handle

STOP_WARNING_SECONDS = 300
PARTIAL_RECOVERY_STATUS = 'Partial transcript. One audio track was unavailable. Keep the recordings for recovery.'
CAPTURE_NOT_HIDDEN_NOTE = ('Not hidden: Windows did not allow MeetingScribe to hide from screen sharing on this PC. '
                           'This window can appear in screen shares and screenshots.')
SHORT_CAPTURE_WORDS = 20
STARTUP_WARNING_PREFIXES = (
    'Setup needed:',
    'Audio setup needed:',
    'Connect an audio device,',
)
NON_RENAMABLE_SPEAKERS = frozenset({'Uncertain speaker', 'Overlapping speakers'})


def duration_notice(elapsed, limit):
    remaining = limit - elapsed
    if 0 < remaining <= STOP_WARNING_SECONDS:
        return f'Recording stops automatically in {timestamp(remaining)}. Start a new recording afterwards to keep going.'
    return None


class App(SignalShell, tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'MeetingScribe • Signal {VERSION}')
        icon = RESOURCE_ROOT / 'assets' / 'MeetingScribe.ico'
        if sys.platform == 'win32' and icon.exists():
            try:
                self.iconbitmap(str(icon))
            except tk.TclError:
                pass
        self.geometry('1320x900')
        self.minsize(1060, 790)
        self.configure(bg=BG)
        self.events = queue.Queue()
        self.recorder = None
        self.live_session = None
        self.live_rows = []
        self.live_name_vars = {}
        self.name_save_after = None
        self.manifest = {}
        self.busy = False
        self.folder = None
        self.transcript = None
        self.title_save_after = None
        self.pending_writers = []
        self.pending_writers_folder = None
        self.pending_writer_folders = {}
        self.close_after_audio = False
        self.close_after_processing = False
        self.capture_hidden = False
        self.mics, self.outputs = [], []
        self.output_root = default_meetings_folder()
        self.saved_devices = {}
        try:
            settings = json.loads((DATA_ROOT / 'settings.json').read_text(encoding='utf-8'))
            if isinstance(settings, dict):
                cleaned = {}
                output = settings.get('output')
                if isinstance(output, str) and output.strip():
                    self.output_root = Path(output)
                    cleaned['output'] = output
                for key in ('mic', 'output_device'):
                    if isinstance(settings.get(key), str):
                        cleaned[key] = settings[key]
                for key in ('live_preview', 'hide_from_capture'):
                    if isinstance(settings.get(key), bool):
                        cleaned[key] = settings[key]
                self.saved_devices = cleaned
        except (OSError, ValueError, TypeError):
            pass
        self.build_interface()
        self.title_var.trace_add('write', self.queue_title_save)
        self.title_entry.bind('<FocusOut>', lambda event: self.persist_meeting_title())
        self.title_entry.bind('<Return>', lambda event: self.persist_meeting_title())
        self.set_busy(False)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.after(100, self.refresh)
        self.after(150, self.poll)
        self.after(200, self.style_titlebar)
        if self.hide_capture.get():
            self.after(200, lambda: self.apply_capture_privacy(save=False))

    def style_titlebar(self):
        # Standard Windows chrome, with the same dark palette as the workspace.
        if sys.platform != 'win32':
            return
        import ctypes
        try:
            handle = top_level_handle(self.winfo_id())
            if not handle:
                return
            dark = ctypes.c_int(1)
            fn = ctypes.windll.dwmapi.DwmSetWindowAttribute
            try:
                fn.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
                fn.restype = ctypes.c_long
            except (AttributeError, TypeError):
                pass
            fn(handle, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        except (AttributeError, OSError, ValueError, OverflowError, ctypes.ArgumentError):
            pass

    def _has_startup_warning(self):
        return self.status.get().startswith(STARTUP_WARNING_PREFIXES)

    def apply_capture_privacy(self, save=True):
        hidden = self.hide_capture.get()
        applied = exclude_from_capture(top_level_handle(self.winfo_id()), hidden)
        save_error = None
        if save:
            self.saved_devices['hide_from_capture'] = hidden
            try:
                self.persist_settings()
            except OSError as exc:
                save_error = exc
        if hidden and not applied:
            self.set_capture_privacy_note(CAPTURE_NOT_HIDDEN_NOTE)
            if 'hide_from_capture' in self.saved_devices:
                if save or not self._has_startup_warning():
                    msg = 'Hiding from screen sharing is not available on this PC.'
                    if save_error:
                        msg += f' Settings could not be saved: {save_error}'
                    self.status.set(msg)
            else:
                self.hide_capture.set(False)
        elif not hidden and not applied and self.capture_hidden:
            msg = 'MeetingScribe could not be made visible in screen sharing. Restart the app to restore it.'
            if save_error:
                msg += f' Settings could not be saved: {save_error}'
            self.status.set(msg)
        else:
            self.set_capture_privacy_note('')
            self.capture_hidden = hidden
            if save_error:
                state_msg = ('MeetingScribe is hidden from screen sharing' if hidden
                             else 'MeetingScribe is visible in screen sharing')
                self.status.set(f'{state_msg}, but settings could not be saved: {save_error}')
            elif save or (hidden and not self._has_startup_warning()):
                self.status.set('MeetingScribe is hidden from screen sharing.' if hidden
                                else 'MeetingScribe is visible in screen sharing.')

    def set_busy(self, busy):
        if busy and not self.busy:
            self.persist_meeting_title()
        self.busy = busy
        recording = self.recorder is not None
        locked = busy or recording
        for control in [self.start_btn, self.refresh_btn, self.open_btn, self.choose_btn,
                        self.new_btn, self.library_btn, self.settings_btn,
                        self.settings_location_btn, self.live_toggle]:
            control.configure(state='disabled' if locked else 'normal')
        self.count.configure(state='disabled' if locked else 'readonly')
        self.title_entry.configure(state='disabled' if busy else 'normal')
        for entry in self.live_name_entries.values():
            entry.configure(state='normal' if recording and not busy else 'disabled')
        for control in [self.mic, self.output]:
            control.configure(state='disabled' if locked else 'readonly')
        self.stop_btn.configure(state='normal' if recording and not busy else 'disabled')
        self.retry_btn.configure(state='normal' if self.folder and not locked else 'disabled')
        for control in [self.rename_btn, self.save_btn, self.edit_btn, self.copy_btn]:
            control.configure(state='normal' if self.transcript and not locked else 'disabled')
        if busy:
            self.progress.pack(fill='x', pady=(0, 8), before=self.status_label)
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.pack_forget()
        self.sync_visual_state()

    def queue_title_save(self, *_):
        if self.title_save_after:
            self.after_cancel(self.title_save_after)
        self.title_save_after = self.after(600, self.persist_meeting_title)

    def _remove_superseded_exports(self, old_paths, new_paths):
        """Remove immediately superseded {old_title} TRANSCRIPT.* files; never touch audio or JSON."""
        for old_path in dict.fromkeys(old_paths):
            if old_path in new_paths:
                continue
            if old_path.parent != self.folder or not old_path.name.endswith((' TRANSCRIPT.txt', ' TRANSCRIPT.docx')):
                continue
            try:
                if not old_path.is_file():
                    continue
                if any(new_path.is_file() and old_path.samefile(new_path) for new_path in new_paths):
                    continue
                old_path.unlink(missing_ok=True)
            except OSError:
                pass

    def persist_meeting_title(self):
        if self.title_save_after:
            self.after_cancel(self.title_save_after)
            self.title_save_after = None
        if not self.folder or self.busy:
            return
        title = self.title_var.get().strip()
        if not title or title == self.manifest.get('title'):
            return
        try:
            # Keep the directory stable while its audio files are open.
            updated_manifest = dict(self.manifest, title=title)
            if self.transcript:
                old_candidates = []
                for old_title in dict.fromkeys((self.manifest.get('title'), self.transcript.get('title'))):
                    if old_title:
                        try:
                            old_candidates.extend(transcript_paths(self.folder, old_title))
                        except OSError:
                            pass
                updated_transcript = dict(self.transcript, title=title)
                new_paths = export_transcript(self.folder, updated_transcript)
                save_json(self.folder / 'meeting.json', updated_manifest)
                self.manifest = updated_manifest
                self.transcript = updated_transcript
                self._remove_superseded_exports(old_candidates, new_paths)
            else:
                save_json(self.folder / 'meeting.json', updated_manifest)
                self.manifest = updated_manifest
            self.status.set('Meeting name saved. The recording folder stays the same.')
        except Exception as exc:
            messagebox.showerror('Could not save meeting name', str(exc), parent=self)

    def refresh(self):
        if self.busy or self.recorder:
            return
        try:
            self.mics, self.outputs = get_devices()
            for widget, devices, key in [(self.mic, self.mics, 'mic'), (self.output, self.outputs, 'output_device')]:
                previous = widget.get() or self.saved_devices.get(key, '')
                names = [d['name'] for d in devices]
                widget.configure(values=names)
                widget.set(previous if previous in names else names[0] if names else '')
            self.status.set('Ready to record.' if models_ready() else 'Setup needed: run Setup.cmd to install local speech models.')
            if not self.mics or not self.outputs:
                self.status.set('Connect an audio device, then click Refresh devices.')
        except Exception as exc:
            self.status.set(f'Audio setup needed: {exc}. Run Setup.cmd, then reopen the app.')

    def persist_settings(self):
        settings = {'output': str(self.output_root), 'mic': self.mic.get(),
                    'output_device': self.output.get(), 'live_preview': self.live_enabled.get()}
        if 'hide_from_capture' in self.saved_devices:
            settings['hide_from_capture'] = self.hide_capture.get()
        save_json(DATA_ROOT / 'settings.json', settings)

    def speaker_count(self):
        try:
            value = self.count_var.get()
            n = 0 if value == 'Automatic' else int(value)
            if not 0 <= n <= 30:
                raise ValueError
            return n
        except ValueError:
            raise ValueError('Other speakers must be a number between 0 and 30.')

    def _alive_writers(self):
        alive = [thread for thread in getattr(self, 'pending_writers', []) if thread.is_alive()]
        self.pending_writers = alive
        alive_ids = {id(thread) for thread in alive}
        folders = getattr(self, 'pending_writer_folders', {})
        self.pending_writer_folders = {tid: folder for tid, folder in folders.items() if tid in alive_ids}
        if not alive:
            self.pending_writers_folder = None
        return alive

    def _bind_unbound_writers(self, owner_folder):
        alive = self._alive_writers()
        if not alive:
            return
        fallback = self.pending_writers_folder if self.pending_writers_folder is not None else owner_folder
        for thread in alive:
            if id(thread) not in self.pending_writer_folders:
                self.pending_writer_folders[id(thread)] = fallback
        if self.pending_writers_folder is None:
            self.pending_writers_folder = fallback

    def _register_pending_writers(self, threads, folder):
        existing = self._alive_writers()
        added = [thread for thread in threads if thread.is_alive()]
        for thread in added:
            if thread not in existing:
                existing.append(thread)
            self.pending_writer_folders[id(thread)] = folder
        self.pending_writers = existing
        if added:
            self.pending_writers_folder = folder

    def _has_writer_for_folder(self, folder):
        for thread in self._alive_writers():
            if id(thread) in self.pending_writer_folders:
                owner = self.pending_writer_folders[id(thread)]
            else:
                owner = self.pending_writers_folder
            if owner in (None, folder):
                return True
        return False

    def new_meeting(self):
        if self.busy or self.recorder:
            return
        if self.folder is not None:
            self._bind_unbound_writers(self.folder)
        else:
            self._alive_writers()
        super().new_meeting()

    def _cleanup_failed_start_folder(self, folder):
        """Remove a newly created meeting folder after a failed start if no real audio was recorded."""
        try:
            entries = list(folder.iterdir())
            for entry in entries:
                if entry.is_dir():
                    return
                if entry.suffix.lower() == '.wav' and entry.stat().st_size > 44:
                    return
                if entry.name not in ('meeting.json', 'microphone.wav', 'meeting.wav') and not entry.name.startswith('meeting.json.'):
                    return
            for entry in entries:
                entry.unlink(missing_ok=True)
            folder.rmdir()
        except OSError:
            pass

    def start(self):
        if self.recorder or self.busy:
            return
        created_folder = None
        try:
            self.speaker_count()
            if not models_ready():
                raise RuntimeError('Run Setup.cmd first to install the offline models.')
            if self.mic.current() < 0 or self.output.current() < 0:
                raise RuntimeError('Select both your microphone and Teams playback device.')
            title = self.title_var.get().strip() or 'Teams meeting'
            slug = re.sub(r'[^\w -]', '', title)[:60].strip() or 'Meeting'
            folder = self.output_root / (datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f') + '_' + slug)
            transcript_paths(folder, title)
            folder.mkdir(parents=True)
            created_folder = folder
            manifest = {'title': title, 'created': datetime.now().astimezone().isoformat(timespec='seconds'),
                        'state': 'recording', 'warnings': [], 'app_version': VERSION,
                        'live_preview_enabled': self.live_enabled.get(),
                        'microphone': self.mic.get(), 'meeting_output': self.output.get()}
            save_json(folder / 'meeting.json', manifest)
            self.persist_settings()
            recorder = Recorder(folder, self.mics[self.mic.current()], self.outputs[self.output.current()])
            recorder.start()
            self._bind_unbound_writers(self.folder or object())
            self.recorder = recorder
            self.close_after_audio = self.close_after_processing = False
            self.folder, self.manifest = folder, manifest
            self.transcript = None
            self.timer.configure(text='00:00:00')
            self.show_page('capture')
            self.tree.delete(*self.tree.get_children())
            self.set_busy(False)
            self.status.set('Recording locally • click Finish & transcribe when your meeting ends.')
            self.sync_location()
            self.reset_live_view()
            if self.live_enabled.get():
                try:
                    self.live_session = LiveSession(folder, MODELS)
                    self.live_session.start()
                    self.live_status.set('Loading local model — recording has started.')
                except Exception:
                    self.live_session = None
                    self.live_status.set('Live preview could not start. Recording continues normally.')
        except Exception as exc:
            if created_folder is not None and created_folder.exists():
                self._cleanup_failed_start_folder(created_folder)
            self.status.set('Recording did not start.')
            messagebox.showerror('Cannot start recording', str(exc), parent=self)

    def stop(self, error=None):
        if not self.recorder or self.busy:
            return
        names_saved = self.persist_live_names()
        recorder = self.recorder
        live_session = self.live_session
        self.set_busy(True)
        folder = self.folder
        manifest_snapshot = dict(self.manifest)
        if names_saved:
            self.status.set('Saving recorded audio…')
        else:
            self.status.set('Saving recorded audio… Speaker names could not be saved; keep this window open to recover names.')

        def job():
            try:
                duration = recorder.stop()
                warnings = sorted(recorder.warnings)
                if not names_saved:
                    warnings.append('Speaker names could not be saved before stopping; review speaker names.')
                if error:
                    warnings.append(error)
                last_signal = getattr(recorder, 'last_signal', {})
                for source in ('microphone', 'meeting'):
                    if not last_signal.get(source):
                        warnings.append(f'No audible signal detected on {source}. Check the selected device.')
                incomplete = getattr(recorder, 'incomplete', False)
                pending_writers = (
                    [thread for thread in getattr(recorder, 'threads', {}).values() if thread.is_alive()]
                    if incomplete else []
                )
                updated_manifest = dict(
                    manifest_snapshot,
                    state='interrupted' if incomplete else 'recorded',
                    duration=duration,
                    warnings=warnings,
                )
                save_json(folder / 'meeting.json', updated_manifest)
                if incomplete:
                    result_event = ('stop_failed', {
                        'message': ('Audio saving was incomplete. Keep the saved audio for recovery; '
                                    'do not retry transcription while a disk writer is still finishing.'),
                        'manifest': updated_manifest,
                        'pending_writers': pending_writers,
                        'folder': folder,
                    })
                else:
                    result_event = ('stopped', {
                        'error': error,
                        'manifest': updated_manifest,
                        'folder': folder,
                    })
            except Exception as exc:
                pending_writers = [thread for thread in getattr(recorder, 'threads', {}).values() if thread.is_alive()]
                result_event = ('stop_failed', {
                    'message': str(exc),
                    'pending_writers': pending_writers,
                    'folder': folder,
                })
            finally:
                if live_session is not None:
                    try:
                        live_session.stop()
                    except Exception:
                        self.events.put(('live_notice', 'Live preview cleanup failed. Saved audio is retained.'))
            self.events.put(result_event)
        threading.Thread(target=job, daemon=True).start()

    def transcribe(self):
        if self.busy or self.recorder or not self.folder:
            return
        if self._has_writer_for_folder(self.folder):
            self.close_after_processing = False
            messagebox.showwarning('Audio still saving', 'A disk writer is still finishing. Keep the app open and retry after it stops.', parent=self)
            return
        try:
            count = self.speaker_count()
        except ValueError as exc:
            self.close_after_processing = False
            messagebox.showerror('Speaker count', str(exc), parent=self)
            return
        if self.transcript and not messagebox.askyesno('Replace transcript?', 'Reprocessing replaces the existing transcript and your speaker/text edits. Continue?', parent=self):
            self.close_after_processing = False
            return
        folder = self.folder
        self.show_page('capture')
        self.set_busy(True)
        self.status.set('Starting local transcription…')

        def job():
            try:
                result = process_meeting(folder, count, lambda s: self.events.put(('progress', s)))
                self.events.put(('done', result))
            except Exception as exc:
                report = save_processing_error(folder, exc)
                note = '\n\nAudio is still saved. Close and reopen MeetingScribe, then open this meeting from Recordings and choose Transcribe / retry.'
                if report:
                    note += '\nTechnical details are saved in processing-error.json in the meeting folder.'
                self.events.put(('error', str(exc) + note))
        threading.Thread(target=job, daemon=True).start()

    def queue_name_save(self, *_):
        if self.name_save_after:
            self.after_cancel(self.name_save_after)
        self.name_save_after = self.after(400, self.persist_live_names)
        self.render_live_rows()

    def persist_live_names(self):
        if self.name_save_after:
            self.after_cancel(self.name_save_after)
            self.name_save_after = None
        if not self.folder or self.busy:
            return True
        from speaker_notes import clean_name
        try:
            names = {key: clean_name(var.get()) for key, var in self.live_name_vars.items() if var.get().strip()}
            updated = dict(self.manifest, live_names=names)
            save_json(self.folder / 'meeting.json', updated)
            self.manifest = updated
            self.name_save_status.set('Names saved on this PC.')
            return True
        except (OSError, ValueError):
            self.name_save_status.set('Names not saved. Check name length and save location; retry by editing a name.')
            return False

    def display(self):
        self.tree.delete(*self.tree.get_children())
        if self.transcript:
            names = self.transcript.get('names', {})
            for index, row in enumerate(self.transcript['rows']):
                self.tree.insert('', 'end', iid=str(index), values=(timestamp(row['start']), names.get(row['speaker'], row['speaker']), row['text']))
        self.set_busy(False)
        if self.transcript:
            speakers = {row['speaker'] for row in self.transcript['rows']} - {
                'Uncertain speaker', 'Overlapping speakers',
            }
            self.transcript_meta.configure(text=f"CONVERSATION  ·  {len(speakers)} SPEAKERS  ·  {len(self.transcript['rows'])} TURNS"
                                                f"  ·  {timestamp(self.manifest.get('duration', 0))}"
                                                f"  ·  {reading_minutes(self.transcript)} MIN READ")

    def save(self):
        if self.busy or self.recorder or not self.transcript:
            return
        try:
            text_path, word_path = export_transcript(self.folder, self.transcript)
            self.status.set(f'Saved {word_path.name} and {text_path.name}. Ready to add to Copilot.')
        except Exception as exc:
            messagebox.showerror('Could not save all files', f'{exc}\n\nKeep this window open; your edits remain here. '
                                 'Check the save folder and close the transcript in Word, then try Save again.', parent=self)

    def offer_discard(self):
        if not messagebox.askyesno('Discard this recording?', 'Only a few words were captured. Move this meeting to the '
                                   'Discarded folder? You can move it back later.', parent=self):
            return
        try:
            discard_meeting(self.folder, self.output_root)
        except OSError as exc:
            messagebox.showerror('Could not discard meeting', f'{exc}\n\nThe meeting stays where it is.', parent=self)
            return
        self.new_meeting()
        self.status.set('Meeting moved to Discarded.')

    def copy_markdown(self):
        if self.busy or self.recorder or not self.transcript:
            return
        self.clipboard_clear()
        self.clipboard_append(transcript_markdown(self.transcript))
        self.status.set('Markdown copied. Paste it into Copilot or any notes app.')

    def rename(self):
        if self.busy or self.recorder:
            return
        selected = self.tree.selection()
        if not selected or not self.transcript:
            messagebox.showinfo('Select a speaker', 'Select a transcript row, then click Rename selected speaker.', parent=self)
            return
        key = self.transcript['rows'][int(selected[0])]['speaker']
        if key in NON_RENAMABLE_SPEAKERS:
            messagebox.showinfo(
                'Cannot rename speaker',
                f'"{key}" represents multiple or unidentified voices and cannot be renamed globally.',
                parent=self,
            )
            return
        name = simpledialog.askstring('Speaker name', f'Display name for {key}:',
                                      initialvalue=self.transcript.get('names', {}).get(key, key), parent=self)
        if name is None:
            return
        from speaker_notes import clean_name
        try:
            cleaned = clean_name(name)
            if any(ord(ch) < 32 for ch in cleaned):
                raise ValueError('Speaker name cannot contain control characters.')
        except ValueError as exc:
            messagebox.showerror('Invalid speaker name', str(exc), parent=self)
            return
        self.transcript.setdefault('names', {})[key] = cleaned
        self.display()
        self.save()

    def edit(self, event=None):
        selected = self.tree.selection()
        if not selected or not self.transcript or self.busy or self.recorder:
            return
        row = self.transcript['rows'][int(selected[0])]
        dialog = tk.Toplevel(self)
        dialog.title('Correct transcript')
        dialog.geometry('740x350')
        dialog.configure(bg=CARD)
        dialog.transient(self)
        if self.hide_capture.get():
            dialog.update_idletasks()
            exclude_from_capture(top_level_handle(dialog.winfo_id()), True)
        try:
            dialog.grab_set()
        except tk.TclError:
            pass
        text = tk.Text(dialog, wrap='word', font=('Segoe UI', 12), padx=16, pady=16,
                       bg=FIELD, fg=TEXT, insertbackground=TEXT, selectbackground='#33465b',
                       relief='flat', highlightthickness=1, highlightbackground=LINE)
        text.pack(fill='both', expand=True, padx=12, pady=12)
        text.insert('1.0', row['text'])
        text.focus_set()

        def apply():
            raw = text.get('1.0', 'end-1c')
            cleaned = ' '.join(part.strip() for part in raw.splitlines() if part.strip())
            if not cleaned:
                messagebox.showerror('Empty transcript turn', 'Transcript text cannot be empty.', parent=dialog)
                return
            row['text'] = cleaned
            dialog.destroy()
            self.display()
            self.save()

        actions = tk.Frame(dialog, bg=CARD)
        actions.pack(fill='x', padx=12, pady=(0, 12))
        ttk.Button(actions, text='Save correction', style='Accent.TButton', command=apply).pack(side='right')
        ttk.Button(actions, text='Cancel', command=dialog.destroy).pack(side='right', padx=8)
        dialog.bind('<Escape>', lambda event: dialog.destroy())

    def open_meeting(self):
        if self.busy or self.recorder:
            return
        filename = filedialog.askopenfilename(title='Open a meeting or transcript', initialdir=self.output_root,
                                              filetypes=[('Meeting / transcript JSON', '*.json')])
        if not filename:
            return
        self.load_meeting(Path(filename).parent)

    @staticmethod
    def _validate_manifest(manifest):
        if not isinstance(manifest, dict):
            raise ValueError('meeting.json must contain a JSON object.')
        if not isinstance(manifest.get('title'), str) or not manifest['title'].strip():
            raise ValueError('meeting.json is missing a valid title.')
        duration = manifest.get('duration', 0)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration):
            raise ValueError('meeting.json has an invalid duration.')
        live_names = manifest.get('live_names', {})
        if not isinstance(live_names, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in live_names.items()):
            raise ValueError('meeting.json has invalid live_names.')
        warnings = manifest.get('warnings', [])
        if not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
            raise ValueError('meeting.json has invalid warnings.')

    @staticmethod
    def _validate_transcript(transcript):
        if not isinstance(transcript, dict):
            raise ValueError('transcript.json must contain a JSON object.')
        if not isinstance(transcript.get('title', ''), str):
            raise ValueError('transcript.json has an invalid title.')
        if not isinstance(transcript.get('created', ''), str):
            raise ValueError('transcript.json has an invalid created timestamp.')
        rows = transcript.get('rows')
        if not isinstance(rows, list):
            raise ValueError('transcript.json is missing a valid rows list.')
        for row in rows:
            if (not isinstance(row, dict)
                    or isinstance(row.get('start'), bool)
                    or not isinstance(row.get('start'), (int, float))
                    or not math.isfinite(row.get('start'))
                    or not isinstance(row.get('speaker'), str)
                    or not isinstance(row.get('text'), str)):
                raise ValueError('transcript.json contains an invalid transcript row.')
        names = transcript.get('names', {})
        if not isinstance(names, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in names.items()):
            raise ValueError('transcript.json has invalid speaker names.')
        warnings = transcript.get('warnings', [])
        if not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
            raise ValueError('transcript.json has invalid warnings.')

    def load_meeting(self, folder):
        if self.busy or self.recorder:
            return
        try:
            folder = Path(folder)
            manifest = json.loads((folder / 'meeting.json').read_text(encoding='utf-8'))
            self._validate_manifest(manifest)
            transcript = None
            if (folder / 'transcript.json').exists():
                transcript = json.loads((folder / 'transcript.json').read_text(encoding='utf-8'))
                self._validate_transcript(transcript)
            if self.title_save_after:
                self.after_cancel(self.title_save_after)
                self.title_save_after = None
            if self.folder != folder:
                self._bind_unbound_writers(self.folder or object())
            else:
                self._alive_writers()
            self.folder, self.manifest, self.transcript = folder, manifest, transcript
            self.reset_live_view()
            self.sync_live_speakers(list(manifest.get('live_names', {})), manifest.get('live_names', {}))
            self.title_var.set(manifest['title'])
            self.timer.configure(text=timestamp(manifest.get('duration', 0)))
            self.display()
            self.show_page('transcript')
            if transcript:
                self.signal_status.set(' '.join(str(w) for w in transcript.get('warnings', [])))
            else:
                manifest_warnings = ' '.join(str(w) for w in manifest.get('warnings', []))
                ready_msg = 'Saved audio is ready. Choose Transcribe / retry to create the transcript.'
                self.signal_status.set(f'{manifest_warnings} {ready_msg}'.strip())
            self.status.set(PARTIAL_RECOVERY_STATUS if transcript and transcript.get('partial_recovery')
                            else 'Saved meeting opened. You can edit or transcribe the audio again.')
        except Exception as exc:
            messagebox.showerror('Cannot open meeting', str(exc), parent=self)

    def choose_location(self):
        if self.busy or self.recorder:
            return
        folder = filedialog.askdirectory(initialdir=self.output_root if self.output_root.exists() else ROOT)
        if folder:
            self.output_root = Path(folder)
            self.sync_location()
            try:
                self.persist_settings()
            except OSError as exc:
                self.status.set(f'Save location updated for this session, but settings could not be saved: {exc}')

    def show_files(self):
        folder = self.folder if self.folder and self.page in ('capture', 'transcript') else self.output_root
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if sys.platform == 'win32' and hasattr(os, 'startfile'):
                os.startfile(str(folder))
            else:
                self.status.set(f'Files are saved in {folder}.')
        except OSError as exc:
            messagebox.showerror('Cannot open folder', str(exc), parent=self)

    def poll(self):
        try:
            for _ in range(100):
                try:
                    kind, payload = self.events.get_nowait()
                except queue.Empty:
                    break
                if kind == 'progress':
                    self.status.set(payload)
                elif kind == 'stopped':
                    if isinstance(payload, dict):
                        stop_error = payload.get('error')
                        if payload.get('manifest') is not None and payload.get('folder') in (None, self.folder):
                            self.manifest = payload['manifest']
                    else:
                        stop_error = payload
                    self._alive_writers()
                    self.recorder = None
                    self.live_session = None
                    self.live_status.set('Live draft saved. The final pass uses the full recording.')
                    self.set_busy(False)
                    self.mic_meter['value'] = self.out_meter['value'] = 0
                    if self.close_after_audio:
                        if self._alive_writers():
                            self.close_after_processing = False
                            self.status.set('Waiting for audio saving to finish. This window will close when it completes.')
                        else:
                            self.destroy()
                            return
                    elif stop_error:
                        self.close_after_audio = self.close_after_processing = False
                        self.status.set('Recording stopped after an audio problem. Saved audio is available to transcribe.')
                        self.show_page('transcript')
                        messagebox.showwarning('Audio stopped', stop_error, parent=self)
                    else:
                        self.transcribe()
                elif kind == 'done':
                    self.transcript = payload
                    self.display()
                    self.show_page('transcript')
                    partial = payload.get('partial_recovery', False)
                    self.status.set(PARTIAL_RECOVERY_STATUS if partial else
                                    'Transcript saved. Rename speakers or correct text, then add the Word or text file to Copilot.')
                    self.signal_status.set(' '.join(payload['warnings']) or 'Speaker labels are estimates. Review names and overlapping speech.')
                    if not partial and not self.close_after_processing and count_words(payload) < SHORT_CAPTURE_WORDS:
                        self.offer_discard()
                    if self.close_after_processing:
                        if self._alive_writers():
                            self.close_after_processing = False
                            self.close_after_audio = True
                            self.status.set('Waiting for audio saving to finish. This window will close when it completes.')
                        else:
                            self.destroy()
                            return
                elif kind in ('error', 'stop_failed'):
                    if isinstance(payload, dict):
                        message = payload.get('message', '')
                        if payload.get('manifest') is not None and payload.get('folder') in (None, self.folder):
                            self.manifest = payload['manifest']
                        if 'pending_writers' in payload:
                            self._register_pending_writers(payload['pending_writers'], payload.get('folder'))
                    else:
                        message = payload
                    if kind == 'stop_failed':
                        self.recorder = None
                        self.live_session = None
                        self.mic_meter['value'] = self.out_meter['value'] = 0
                    self.set_busy(False)
                    self.close_after_audio = self.close_after_processing = False
                    self.show_page('transcript')
                    self.status.set('Processing could not finish. Recorded files remain in the meeting folder.')
                    messagebox.showerror('MeetingScribe', message, parent=self)
                elif kind == 'live_notice':
                    self.live_status.set(payload)
            if self.close_after_audio and not self.busy and not self.recorder and not self._alive_writers():
                self.persist_meeting_title()
                self.destroy()
                return
            if self.recorder and not self.busy:
                if self.live_session is not None:
                    try:
                        preview = self.live_session.poll()
                        if preview:
                            self.update_live_view(preview)
                    except Exception:
                        self.live_status.set('Live preview unavailable. Recording continues normally.')
                elapsed = time.monotonic() - self.recorder.epoch
                self.timer.configure(text=timestamp(elapsed))
                for source, meter in [('microphone', self.mic_meter), ('meeting', self.out_meter)]:
                    meter['value'] = (self.recorder.levels[source]
                                      if time.monotonic() - self.recorder.last_callback[source] < 1 else 0)
                silent = [source for source, last in self.recorder.last_signal.items()
                          if time.monotonic() - (last or self.recorder.epoch) > 20]
                self.signal_status.set(duration_notice(elapsed, self.recorder.max_duration)
                                       or (('No recent signal on ' + ', '.join(silent) + '. If someone is speaking, check your audio selection.')
                                           if silent else 'Both audio sources are being monitored. Files are saved continuously.'))
                self.waveform.update_level(max(self.mic_meter.level, self.out_meter.level))
                self.recording_dot.tick()
                error = self.recorder.health()
                if error:
                    self.stop(error)
                elif elapsed >= self.recorder.max_duration:
                    self.stop('Recording duration or WAV size limit reached. Start a new recording to continue.')
        finally:
            try:
                if self.winfo_exists():
                    self.after(150, self.poll)
            except tk.TclError:
                pass

    def close(self):
        if self.busy:
            if messagebox.askyesno('Close when finished?',
                    'Your meeting is still being processed locally.\n\nClose automatically when processing finishes? Your audio is already saved.', parent=self):
                self.close_after_processing = True
                self.status.set('Working locally. This window will close when processing finishes.')
        elif self.recorder:
            answer = messagebox.askyesnocancel('Finish this meeting?',
                    'Stop recording before closing?\n\nYes — save, transcribe, then close.\nNo — save audio and close; transcribe it later from Recordings.\nCancel — keep recording.', parent=self)
            if answer is not None:
                self.close_after_processing = bool(answer)
                self.close_after_audio = not answer
                self.stop()
        elif self._alive_writers():
            if messagebox.askyesno('Audio still saving',
                    'A disk writer is still finishing recorded audio.\n\n'
                    'Keep MeetingScribe open until saving finishes, then close automatically?', parent=self):
                self.close_after_audio = True
                self.status.set('Waiting for audio saving to finish. This window will close when it completes.')
                if not self._alive_writers():
                    self.persist_meeting_title()
                    self.destroy()
            else:
                self.status.set('Audio is still finishing on disk. Keep this window open until it completes.')
        else:
            self.persist_meeting_title()
            self.destroy()


def report_startup_error(details):
    log = None
    try:
        DATA_ROOT.mkdir(parents=True, exist_ok=True)
        log = DATA_ROOT / 'app-error.log'
        log.write_text(details, encoding='utf-8')
    except OSError:
        log = None
    location = str(log) if log else 'unavailable'
    message = f'MeetingScribe could not open.\nDetails: {location}\nReinstall MeetingScribe if files are missing.'
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, 'MeetingScribe', 16)
        except (AttributeError, OSError):
            print(message, file=sys.stderr)
    else:
        print(message, file=sys.stderr)
    return log


if __name__ == '__main__':
    if '--live-worker' in sys.argv:
        from live_transcription import run_worker
        args = sys.argv[sys.argv.index('--live-worker') + 1:]
        raise SystemExit(run_worker(*args))
    if '--verify-install' in sys.argv:
        from diagnostics import verify_install
        raise SystemExit(verify_install(sys.argv[sys.argv.index('--verify-install') + 1:]))
    try:
        App().mainloop()
    except Exception:
        import traceback
        report_startup_error(traceback.format_exc())
