"""GTK 4 controls used by the History window."""
import math
from gi.repository import Gtk

import preview_settings as settings


def build():
    panel = Gtk.Expander()
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    content.set_margin_top(10)
    content.set_margin_bottom(10)
    panel.set_child(content)
    controls = Gtk.Box(spacing=14)
    content.append(controls)
    enabled = Gtk.Switch(valign=Gtk.Align.CENTER)
    controls.append(Gtk.Label(label='Live previews'))
    controls.append(enabled)
    interval = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 2, 60, 1)
    interval.set_round_digits(0)
    interval.set_hexpand(True)
    interval.set_size_request(225, -1)
    interval.set_tooltip_text('Seconds between Groq preview requests')
    controls.append(interval)
    cadence = Gtk.Label(width_chars=13)
    controls.append(cadence)
    controls.append(Gtk.Label(label='Daily preview cap'))
    cap = Gtk.SpinButton.new_with_range(0, 100000, 1)
    cap.set_numeric(True)
    cap.set_tooltip_text('0 means unlimited. Final requests are separate.')
    controls.append(cap)
    controls.append(Gtk.Label(label='0 = unlimited'))
    button = Gtk.Button(label='Save')
    button.add_css_class('suggested-action')
    controls.append(button)
    estimate = Gtk.Label(xalign=0, wrap=True)
    content.append(estimate)
    note = Gtk.Label(xalign=0, wrap=True, label=(
        'Counts preview attempts on this device since local midnight. Final transcriptions and other apps '
        'are separate. Changes apply to the next recording.'))
    note.add_css_class('dim-label')
    content.append(note)
    feedback = Gtk.Label(xalign=0, wrap=True, visible=False)
    content.append(feedback)

    def message(text):
        feedback.set_text(text)
        feedback.set_visible(bool(text))

    def load_usage():
        try:
            return settings.used_today()
        except settings.STORAGE_ERRORS:
            return None

    def selected():
        return settings.Preferences(enabled.get_active(), round(interval.get_value()), cap.get_value_as_int())

    def summary(prefs):
        label = 'Groq previews  ·  '
        if not prefs.enabled:
            label += 'Off — final only'
        else:
            label += f'Every {prefs.seconds} s'
            if prefs.limit:
                label += f'  ·  {prefs.limit} per day'
                if used is not None and used >= prefs.limit:
                    label += '  ·  Limit reached'
        panel.set_label(label)

    def refresh(*_):
        prefs = selected()
        interval.set_sensitive(prefs.enabled)
        cap.set_sensitive(prefs.enabled)
        cadence.set_text(f'Every {prefs.seconds} s' if prefs.enabled else 'Off')
        if used is None:
            text = 'Preview count unavailable. Check the local data directory.'
        elif not prefs.enabled:
            text = 'No previews or recovery drafts. You still get the final transcript when you stop.'
        else:
            available = max(0, prefs.limit - used) if prefs.limit else None
            text = f'Up to {math.ceil(60 / prefs.seconds)} previews/min during continuous speech. {used} used today.'
            if available is not None:
                text += f' {available} remaining.' if available else ' Limit reached. Final only until midnight.'
            if prefs.seconds > 15:
                text += ' Slower updates use longer audio windows to keep words connected.'
        estimate.set_text(text)
        message('')

    def save(*_):
        nonlocal saved
        cap.update()
        prefs = selected()
        try:
            settings.save(prefs)
        except settings.STORAGE_ERRORS as error:
            message(f'Could not save preferences. {error}')
            return
        saved = prefs
        sync()
        message('Saved for your next recording.')

    def sync(*_):
        nonlocal used
        used = load_usage()
        summary(saved)
        refresh()

    used = load_usage()
    error = None
    try:
        saved = settings.load()
    except settings.STORAGE_ERRORS as exc:
        saved = settings.Preferences(enabled=False)
        error = str(exc)
    enabled.set_active(saved.enabled)
    interval.set_value(saved.seconds)
    cap.set_value(saved.limit)
    summary(saved)
    refresh()
    if error:
        message(f'Could not load preview preferences. {error}')
    enabled.connect('notify::active', refresh)
    interval.connect('value-changed', refresh)
    cap.connect('value-changed', refresh)
    button.connect('clicked', save)
    panel.connect('notify::expanded', sync)
    return panel
