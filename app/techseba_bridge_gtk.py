#!/usr/bin/env python3
"""Techseba Bridge -- the Ubuntu window, in GTK, so Bengali is Bengali.

Why a second window exists at all: Tk 8.6 has no complex-text shaping.
On Ubuntu it draws Bengali letter by letter, so "করো" comes out looking
like "করে।" and conjunct letters (যুক্তাক্ষর) fall apart -- proved with
a screenshot, not guessed.  The owner this was built for reads Bengali
first and had already said broken Bengali is not acceptable, so on
Linux the window is GTK3, whose text goes through Pango and HarfBuzz
and shapes Bengali properly.  Windows keeps the Tk window, where the
system text stack does the shaping.

What is *not* duplicated here: everything that matters.  The controller,
every word in both languages, the state decisions, the local control
channel, the plain-words log -- all of it lives in
techseba_bridge_app.py and is imported.  This file is only a window:
the same four pages (status, permissions, log, settings), the same
honesty rules, the same three choices when the window closes while the
bridge runs.  One truth, two windows.

techseba_bridge_app.py decides which window opens: Linux tries GTK and
falls back to Tk with an honest note on stderr if PyGObject is missing
or broken; ``--gtk`` and ``--tk`` force one for testing.  This file is
never run directly by an owner, so it has no command line of its own.

The look follows the owner's Ubuntu theme rather than fighting it: the
Techseba emerald (#064e3b / #047857) is the header band, the primary
buttons and the accents, while cards, text and switches stay in the
theme's own colours -- so the window reads properly in light and dark
mode alike.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _load_core():
    """techseba_bridge_app.py, the one truth -- beside this file.

    Installed, the two files sit side by side; in the repo they do too.
    When the app file itself is the running script it is ``__main__``,
    not an importable name yet, so that module is used as-is rather
    than loading a second copy of the same logic.
    """
    here = Path(__file__).resolve().parent
    main = sys.modules.get("__main__")
    main_file = getattr(main, "__file__", None)
    if main_file and Path(main_file).resolve() == \
            here / "techseba_bridge_app.py":
        return main
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    import techseba_bridge_app
    return techseba_bridge_app


core = _load_core()

import gi  # noqa: E402  (after core, so a missing gi names itself clearly)

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

PAGES = ("status", "permissions", "log", "settings")

# Emerald as accent, the theme for everything else.  Translucent tints
# (not fixed pale backgrounds) are what keep cards and banners readable
# when Ubuntu is in dark mode: rgba green over dark is still dark, over
# light is still light, and the text colour is always the theme's own.
CSS = b"""
.bridge-header { background-color: #064e3b; color: #ffffff; }
.bridge-header .bridge-title { font-size: 22px; font-weight: bold;
                               color: #ffffff; }
.bridge-header .bridge-tagline { color: #d1fae5; }
.bridge-header button { background-image: none; background-color: transparent;
                        color: #a7f3d0; border: 1px solid #047857;
                        border-radius: 6px; padding: 6px 14px;
                        font-weight: bold; box-shadow: none; }
.bridge-header button:hover { background-color: #047857; color: #ffffff; }

.bridge-sidebar { background-color: rgba(4, 120, 87, 0.07); }
.bridge-nav { background-image: none; background-color: transparent;
              border: none; border-radius: 0; box-shadow: none;
              padding: 14px 22px; font-size: 14px; }
.bridge-nav:hover { background-color: rgba(4, 120, 87, 0.12); }
.bridge-nav.bridge-here { background-color: rgba(4, 120, 87, 0.18);
                          font-weight: bold;
                          border-left: 4px solid #047857; }
.bridge-footer { font-size: 10px; opacity: 0.65; }

.bridge-card { border: 1px solid rgba(128, 128, 128, 0.30);
               border-radius: 10px; padding: 18px 20px; }
.bridge-card-danger { border: 1px solid rgba(220, 38, 38, 0.65);
                      background-color: rgba(220, 38, 38, 0.07);
                      border-radius: 10px; padding: 18px 20px; }
.bridge-card-code { border: 1px solid #047857;
                    background-color: rgba(4, 120, 87, 0.10);
                    border-radius: 10px; padding: 18px 20px; }

.bridge-state { font-size: 27px; font-weight: bold; }
.bridge-state-running { color: #059669; }
.bridge-state-paused, .bridge-state-unknown { color: #d97706; }
.bridge-state-no_tailscale, .bridge-state-port_busy { color: #dc2626; }
.bridge-state-stopped { opacity: 0.65; }
.bridge-address { font-size: 21px; font-weight: bold; }
.bridge-code { font-size: 38px; font-weight: bold; color: #059669;
               letter-spacing: 2px; }
.bridge-heading { font-size: 16px; font-weight: bold; }
.bridge-danger-text { color: #dc2626; }
.bridge-muted { opacity: 0.72; }
.bridge-small { font-size: 11px; }
.bridge-label { font-size: 11px; opacity: 0.72; }

button.bridge-primary { background-image: none; background-color: #047857;
                        color: #ffffff; border: 1px solid #064e3b;
                        border-radius: 8px; padding: 11px 18px;
                        font-weight: bold; box-shadow: none; }
button.bridge-primary:hover { background-color: #064e3b; }
button.bridge-primary:disabled { background-color: rgba(4,120,87,0.35);
                                 color: rgba(255,255,255,0.75); }
button.bridge-button { border-radius: 8px; padding: 11px 18px; }
button.bridge-danger { color: #dc2626; border-radius: 8px;
                       padding: 11px 18px; }
button.bridge-danger:disabled { color: rgba(220, 38, 38, 0.40); }
button.bridge-danger-solid { background-image: none;
                             background-color: #b91c1c; color: #ffffff;
                             border: 1px solid #7f1d1d; border-radius: 8px;
                             padding: 11px 18px; font-weight: bold;
                             box-shadow: none; }
button.bridge-danger-solid:hover { background-color: #7f1d1d; }

switch:checked { background-color: #047857; border-color: #064e3b; }

.bridge-banner { border-radius: 8px; padding: 12px 16px;
                 font-weight: bold; }
.bridge-banner-ok { background-color: rgba(4, 120, 87, 0.16);
                    border-left: 5px solid #047857; }
.bridge-banner-error { background-color: rgba(220, 38, 38, 0.15);
                       border-left: 5px solid #dc2626; }
.bridge-banner-info { background-color: rgba(217, 119, 6, 0.15);
                      border-left: 5px solid #d97706; }
"""


def install_css() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    screen = Gdk.Screen.get_default()
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


class _GtkClipboard:
    """core.copy_to_clipboard's fallback shape, backed by GTK.

    The core tries wl-copy/xclip first (a copy that survives this
    window closing); only when neither exists does it land here.
    """

    def __init__(self):
        self._clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)

    def clipboard_clear(self):
        self._clipboard.clear()

    def clipboard_append(self, text):
        self._clipboard.set_text(text, -1)

    def update(self):
        self._clipboard.store()


class BridgeGtkApp:
    """The same window as core.BridgeApp, drawn by GTK."""

    def __init__(self, controller, lang: str = "bn",
                 auto_start: bool = False):
        self.controller = controller
        self.lang = lang if lang in core.STRINGS else "bn"
        self.auto_start = auto_start
        self.snap = None
        self.page = "status"
        self.busy = False
        self.pairing = None            # {"code": str, "expires_at": epoch}
        self.banner = None             # (kind, text)
        self.audit_signature = None
        self.update_result = None
        self.names_loaded = False
        self._refreshing = False
        self._painting = False         # switches being told, not asked
        self._quitting = False
        self.w = {}
        self.permission_switches = {}
        self.permission_words = {}
        self._names = ("", "")         # entry text across a language change

        install_css()
        self.window = Gtk.Window(title=core.t(self.lang, "window_title"))
        # Fits a 1024x700 screen with its title bar and dock; every page
        # scrolls, so smaller is fine too.
        self.window.set_default_size(960, 660)
        self.window.set_size_request(760, 520)
        self.window.connect("delete-event", self.on_close)
        self._build()
        GLib.timeout_add(200, self._first_refresh)
        GLib.timeout_add_seconds(3, self._refresh_loop)
        GLib.timeout_add_seconds(1, self._tick)
        if auto_start:
            # The window opens first, then the agent starts in front of
            # the owner -- never a silent wait before anything appears.
            GLib.timeout_add(500, self._auto_start)

    # -- small helpers ----------------------------------------------------

    def s(self, key, **values):
        if "assistant" not in values and "{assistant}" in \
                (core.STRINGS[self.lang].get(key) or ""):
            values["assistant"] = core.assistant_display(
                (self.snap or {}).get("config")
                or self.controller.config, self.lang)
        return core.t(self.lang, key, **values)

    @staticmethod
    def reveal(widget):
        """Show a widget built hidden (no_show_all) -- children and all.

        Gtk's show_all() quietly does nothing to a no_show_all widget,
        and show() alone leaves its children hidden, so a pairing card
        revealed the obvious way would be an empty box.
        """
        widget.set_no_show_all(False)
        widget.show_all()

    @staticmethod
    def _classes(widget, *names):
        context = widget.get_style_context()
        for name in names:
            if name:
                context.add_class(name)
        return widget

    def label(self, text="", *classes, wrap=True, xalign=0.0):
        widget = Gtk.Label(label=text, xalign=xalign)
        widget.set_line_wrap(wrap)
        if wrap:
            widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        return self._classes(widget, *classes)

    def button(self, text, command, style="secondary"):
        widget = Gtk.Button(label=text)
        self._classes(widget, {"primary": "bridge-primary",
                               "danger": "bridge-danger",
                               "danger_solid": "bridge-danger-solid",
                               }.get(style, "bridge-button"))
        widget.connect("clicked", lambda _b: command())
        return widget

    def card(self, kind="bridge-card"):
        outer = self._classes(Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                      spacing=6), kind)
        return outer

    @staticmethod
    def row(spacing=10):
        return Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                       spacing=spacing)

    def switch_with_word(self, on_toggle):
        """A real Gtk.Switch plus the owner's own word for its state.

        The switch only ever *shows* a proved state: a press is put
        back the moment it happens, the work is done (with its confirm
        dialog, if it has one), and the next refresh paints what is
        really true.  A switch that stayed on after a failure would be
        a lie in the owner's own window.
        """
        switch = Gtk.Switch()
        switch.set_valign(Gtk.Align.CENTER)
        word = self.label("", "bridge-muted", wrap=False)

        def pressed(widget, _param):
            if self._painting:
                return
            wanted = widget.get_active()

            def put_back_and_act():
                self._painting = True
                try:
                    widget.set_active(not wanted)
                finally:
                    self._painting = False
                on_toggle(wanted)
                return False
            # All of it after this signal, never inside it: setting a
            # Gtk.Switch back inside its own notify::active wedges GTK
            # solid (proved in Xvfb -- the whole window froze), and a
            # modal dialog opened mid-signal is no better.
            GLib.idle_add(put_back_and_act)

        switch.connect("notify::active", pressed)
        holder = self.row(8)
        holder.pack_end(switch, False, False, 0)
        holder.pack_end(word, False, False, 0)
        return holder, switch, word

    def paint_switch(self, switch, word, enabled: bool):
        self._painting = True
        try:
            switch.set_active(bool(enabled))
        finally:
            self._painting = False
        if word is not None:
            word.set_text(self.s("on") if enabled else self.s("off"))

    # -- building -----------------------------------------------------------

    def _build(self):
        self.w, self.permission_switches, self.permission_words = {}, {}, {}
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.window.add(root)

        band = self._classes(
            Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3),
            "bridge-header")
        band.set_margin_start(0)
        top = self.row()
        top.set_margin_start(28)
        top.set_margin_end(28)
        top.set_margin_top(18)
        top.pack_start(self.label("Techseba Bridge", "bridge-title",
                                  wrap=False), False, False, 0)
        language = Gtk.Button(label=self.s("other_language"))
        language.connect("clicked", lambda _b: self.set_language(
            "en" if self.lang == "bn" else "bn"))
        top.pack_end(language, False, False, 0)
        band.pack_start(top, False, False, 0)
        tagline = self.label(self.s("tagline"), "bridge-tagline")
        tagline.set_margin_start(28)
        tagline.set_margin_end(28)
        tagline.set_margin_bottom(18)
        band.pack_start(tagline, False, False, 0)
        root.pack_start(band, False, False, 0)

        body = self.row(0)
        root.pack_start(body, True, True, 0)

        sidebar = self._classes(
            Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "bridge-sidebar")
        sidebar.set_size_request(190, -1)
        self.nav_buttons = {}
        for page in PAGES:
            button = Gtk.Button(label=self.s(f"nav_{page}"))
            button.get_child().set_xalign(0.0)
            self._classes(button, "bridge-nav")
            button.connect("clicked",
                           lambda _b, p=page: self.show_page(p))
            sidebar.pack_start(button, False, False, 0)
            self.nav_buttons[page] = button
        footer = self.label(self.s("footer", version=core.VERSION),
                            "bridge-footer")
        for setter in (footer.set_margin_start, footer.set_margin_end,
                       footer.set_margin_bottom):
            setter(18)
        sidebar.pack_end(footer, False, False, 0)
        body.pack_start(sidebar, False, False, 0)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.pack_start(content, True, True, 0)
        self.w["banner"] = self._classes(self.label(""), "bridge-banner")
        self.w["banner"].set_margin_start(28)
        self.w["banner"].set_margin_end(28)
        self.w["banner"].set_margin_top(16)
        self.w["banner"].set_no_show_all(True)
        content.pack_start(self.w["banner"], False, False, 0)

        self.stack = Gtk.Stack()
        self.scrollers = {}
        for page, builder in (("status", self._build_status),
                              ("permissions", self._build_permissions),
                              ("log", self._build_log),
                              ("settings", self._build_settings)):
            page_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                               spacing=14)
            page_box.set_margin_start(28)
            page_box.set_margin_end(28)
            page_box.set_margin_top(22)
            page_box.set_margin_bottom(24)
            builder(page_box)
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER,
                                Gtk.PolicyType.AUTOMATIC)
            scroller.add(page_box)
            self.scrollers[page] = scroller
            self.stack.add_named(scroller, page)
        content.pack_start(self.stack, True, True, 0)

        self.show_page(self.page)
        self._paint_banner()
        if self.snap:
            self._apply_snapshot()
        self._paint_pairing()
        self._paint_update()
        self.window.show_all()
        self._paint_banner()           # show_all must not resurrect it
        self._paint_pairing()

    def show_page(self, page):
        self.page = page
        self.stack.set_visible_child_name(page)
        for name, button in self.nav_buttons.items():
            context = button.get_style_context()
            if name == page:
                context.add_class("bridge-here")
            else:
                context.remove_class("bridge-here")
        if page == "log":
            self._refresh_log(force=True)

    def set_language(self, lang):
        if lang == self.lang or lang not in core.STRINGS:
            return
        # What the owner typed is theirs, in whichever language.
        if "device_entry" in self.w:
            self._names = (self.w["device_entry"].get_text(),
                           self.w["assistant_entry"].get_text())
        self.lang = lang
        try:
            core.save_app_prefs(self.controller.state_dir, lang=lang)
        except OSError:
            pass                        # the window still changes language
        # Rebuilt whole rather than relabelled piecemeal: no widget can
        # be left behind in the old language, and the state (snapshot,
        # pairing code, banner, page) is repainted from the same truth.
        for child in list(self.window.get_children()):
            self.window.remove(child)
            child.destroy()
        self.audit_signature = None
        self._build()

    # -- pages --------------------------------------------------------------

    def _build_status(self, box):
        card = self.card()
        row = self.row(12)
        self.w["state_dot"] = self._classes(
            self.label("●", wrap=False), "bridge-state")
        row.pack_start(self.w["state_dot"], False, False, 0)
        self.w["state_title"] = self._classes(
            self.label("…"), "bridge-state")
        row.pack_start(self.w["state_title"], False, False, 0)
        card.pack_start(row, False, False, 0)
        self.w["state_what"] = self.label("", "bridge-muted")
        card.pack_start(self.w["state_what"], False, False, 0)
        self.w["legacy_note"] = self.label("", "bridge-muted")
        self.w["legacy_note"].set_no_show_all(True)
        card.pack_start(self.w["legacy_note"], False, False, 0)
        box.pack_start(card, False, False, 0)

        # The buttons sit right under the state, above the details: the
        # thing the owner came to press is never below the fold.
        actions = Gtk.Grid(column_spacing=10, row_spacing=10,
                           column_homogeneous=True)
        self.w["primary"] = self.button(self.s("start"),
                                        self.action_primary,
                                        style="primary")
        self.w["pause"] = self.button(self.s("pause"), self.action_pause)
        self.w["new_code"] = self.button(self.s("new_code"),
                                         self.action_new_code)
        self.w["revoke"] = self.button(self.s("revoke"), self.action_revoke,
                                       style="danger")
        for index, key in enumerate(("primary", "pause", "new_code",
                                     "revoke")):
            self.w[key].set_hexpand(True)
            actions.attach(self.w[key], index % 2, index // 2, 1, 1)
        box.pack_start(actions, False, False, 0)

        pairing = self.card("bridge-card-code")
        pairing.set_no_show_all(True)
        self.w["pairing_outer"] = pairing
        pairing.pack_start(self.label(self.s("code_title"),
                                      "bridge-heading"),
                           False, False, 0)
        self.w["code_what"] = self.label("", "bridge-muted")
        pairing.pack_start(self.w["code_what"], False, False, 0)
        self.w["code"] = self._classes(
            self.label("", wrap=False, xalign=0.5), "bridge-code")
        self.w["code"].set_selectable(True)
        pairing.pack_start(self.w["code"], False, False, 4)
        self.w["countdown"] = self.label("", "bridge-muted", xalign=0.5)
        pairing.pack_start(self.w["countdown"], False, False, 0)
        row = self.row()
        copy = self.button(self.s("code_copy"), self.action_copy_code,
                           style="primary")
        row.pack_start(copy, True, True, 0)
        row.pack_start(self.button(self.s("code_close"),
                                   self.action_close_code),
                       False, False, 0)
        pairing.pack_start(row, False, False, 6)
        box.pack_start(pairing, False, False, 0)

        info = self.card()
        info.pack_start(self.label(self.s("address"), "bridge-label"),
                        False, False, 0)
        row = self.row()
        self.w["address"] = self._classes(self.label("—", wrap=False),
                                          "bridge-address")
        self.w["address"].set_selectable(True)
        row.pack_start(self.w["address"], False, False, 0)
        self.w["copy_address"] = self.button(self.s("copy"),
                                             self.action_copy_address)
        row.pack_end(self.w["copy_address"], False, False, 0)
        info.pack_start(row, False, False, 0)
        for key, title in (("who", "connected_who"),
                           ("last", "last_activity"),
                           ("version", "version_line")):
            heading = self.label(self.s(title), "bridge-label")
            heading.set_margin_top(10)
            info.pack_start(heading, False, False, 0)
            self.w[key] = self.label("")
            info.pack_start(self.w[key], False, False, 0)
        box.pack_start(info, False, False, 0)
        box.pack_start(self.label(self.s("refresh_note"), "bridge-small",
                                  "bridge-muted"), False, False, 0)

    def _build_permissions(self, box):
        self.w["permissions_intro"] = self.label("")
        box.pack_start(self.w["permissions_intro"], False, False, 0)
        self.w["permissions_note"] = self.label("", "bridge-muted",
                                                "bridge-small")
        box.pack_start(self.w["permissions_note"], False, False, 0)
        for name in core.PERMISSIONS:
            danger = name == "commands"
            card = self.card("bridge-card-danger" if danger
                             else "bridge-card")
            row = self.row()
            row.pack_start(
                self.label(self.s(f"perm_{name}"), "bridge-heading",
                           *(("bridge-danger-text",) if danger else ())),
                True, True, 0)
            holder, switch, word = self.switch_with_word(
                lambda wanted, n=name: self.action_permission(n, wanted))
            row.pack_end(holder, False, False, 0)
            card.pack_start(row, False, False, 0)
            card.pack_start(self.label(self.s(f"perm_{name}_why"),
                                       "bridge-muted"), False, False, 0)
            self.permission_switches[name] = switch
            self.permission_words[name] = word
            box.pack_start(card, False, False, 0)

    def _build_log(self, box):
        box.pack_start(self.label(self.s("log_intro"), "bridge-muted"),
                       False, False, 0)
        row = self.row()
        row.pack_start(self.button(self.s("log_refresh"),
                                   lambda: self._refresh_log(force=True)),
                       False, False, 0)
        row.pack_start(self.button(self.s("open_folder"),
                                   self.action_open_folder),
                       False, False, 0)
        box.pack_start(row, False, False, 0)
        card = self.card()
        text = Gtk.TextView()
        text.set_editable(False)
        text.set_cursor_visible(False)
        text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text.set_pixels_below_lines(8)
        text.get_buffer().create_tag("when", foreground="#8a8a8a",
                                     scale=0.85)
        text.set_size_request(-1, 420)
        card.pack_start(text, True, True, 0)
        self.w["log_text"] = text
        box.pack_start(card, True, True, 0)

    def _build_settings(self, box):
        card = self.card()
        row = self.row()
        row.pack_start(self.label(self.s("settings_autostart"),
                                  "bridge-heading"), True, True, 0)
        holder, switch, word = self.switch_with_word(
            lambda wanted: self.action_autostart(wanted))
        self.w["autostart"], self.w["autostart_word"] = switch, word
        row.pack_end(holder, False, False, 0)
        card.pack_start(row, False, False, 0)
        card.pack_start(self.label(self.s("settings_autostart_why"),
                                   "bridge-muted"), False, False, 0)
        box.pack_start(card, False, False, 0)

        card = self.card()
        card.pack_start(self.label(self.s("settings_names"),
                                   "bridge-heading"), False, False, 0)
        for key, title, hint in (
                ("device_entry", "device_name", None),
                ("assistant_entry", "assistant_name",
                 "assistant_name_hint")):
            heading = self.label(self.s(title))
            heading.set_margin_top(10)
            card.pack_start(heading, False, False, 0)
            entry = Gtk.Entry()
            entry.set_margin_top(4)
            self.w[key] = entry
            card.pack_start(entry, False, False, 0)
            if hint:
                card.pack_start(self.label(self.s(hint), "bridge-small",
                                           "bridge-muted"),
                                False, False, 0)
        if self.names_loaded:
            self.w["device_entry"].set_text(self._names[0])
            self.w["assistant_entry"].set_text(self._names[1])
        row = self.row()
        row.set_margin_top(10)
        row.pack_start(self.button(self.s("save_names"),
                                   self.action_save_names,
                                   style="primary"), False, False, 0)
        card.pack_start(row, False, False, 0)
        box.pack_start(card, False, False, 0)

        card = self.card()
        card.pack_start(self.label(self.s("settings_language"),
                                   "bridge-heading"), False, False, 0)
        row = self.row()
        for lang in ("bn", "en"):
            row.pack_start(
                self.button(self.s(f"language_{lang}"),
                            lambda chosen=lang: self.set_language(chosen),
                            style="primary" if lang == self.lang
                            else "secondary"),
                False, False, 0)
        card.pack_start(row, False, False, 6)
        box.pack_start(card, False, False, 0)

        card = self.card()
        card.pack_start(self.label(self.s("settings_update"),
                                   "bridge-heading"), False, False, 0)
        card.pack_start(self.label(self.s("update_why"), "bridge-muted"),
                        False, False, 0)
        row = self.row()
        row.pack_start(self.button(self.s("update_check"),
                                   self.action_update_check),
                       False, False, 0)
        self.w["update_github"] = self.button(
            self.s("open_github"), lambda: webbrowser.open(core.GITHUB_URL))
        self.w["update_github"].set_no_show_all(True)
        row.pack_start(self.w["update_github"], False, False, 0)
        card.pack_start(row, False, False, 6)
        self.w["update_result"] = self.label("")
        card.pack_start(self.w["update_result"], False, False, 0)
        box.pack_start(card, False, False, 0)

        card = self.card()
        card.pack_start(self.label(self.s("settings_help"),
                                   "bridge-heading"), False, False, 0)
        card.pack_start(self.label(self.s("help_why"), "bridge-muted"),
                        False, False, 0)
        row = self.row()
        row.pack_start(self.button(
            self.s("open_github"), lambda: webbrowser.open(core.GITHUB_URL)),
            False, False, 0)
        card.pack_start(row, False, False, 6)
        box.pack_start(card, False, False, 0)

        card = self.card("bridge-card-danger")
        card.pack_start(self.label(self.s("settings_uninstall"),
                                   "bridge-heading", "bridge-danger-text"),
                        False, False, 0)
        card.pack_start(self.label(self.s("uninstall_why"),
                                   "bridge-muted"), False, False, 0)
        row = self.row()
        row.pack_start(self.button(self.s("uninstall"),
                                   self.action_uninstall, style="danger"),
                       False, False, 0)
        card.pack_start(row, False, False, 6)
        box.pack_start(card, False, False, 0)

    # -- our own dialogs, in the owner's language ---------------------------

    def dialog(self, title, body, buttons, detail=""):
        """A calm modal question.  buttons: [(label, value, style), ...]"""
        window = Gtk.Dialog(title=title, transient_for=self.window,
                            modal=True)
        window.set_default_size(520, -1)
        window.set_resizable(False)
        area = window.get_content_area()
        area.set_spacing(10)
        for setter in (area.set_margin_start, area.set_margin_end,
                       area.set_margin_top, area.set_margin_bottom):
            setter(24)
        # A wrapping label with no width asked of it takes its longest
        # line as its wish, and the dialog becomes as wide as the
        # screen.  A character cap is what really bounds it.
        for widget in (self.label(title, "bridge-heading"),
                       self.label(body)):
            widget.set_max_width_chars(58)
            widget.set_size_request(460, -1)
            area.pack_start(widget, False, False, 0)
        if detail:
            area.pack_start(self.label(self.s("detail_label"),
                                       "bridge-label"), False, False, 0)
            text = Gtk.TextView()
            text.set_editable(False)
            text.set_cursor_visible(False)
            text.set_monospace(True)
            text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            text.get_buffer().set_text(detail)
            scroller = Gtk.ScrolledWindow()
            scroller.set_size_request(-1, min(190, 34 + 18 *
                                              (detail.count("\n") + 1)))
            scroller.add(text)
            area.pack_start(scroller, False, False, 0)
        values = {}
        for index, (text, value, style) in enumerate(buttons):
            response = 100 + index
            values[response] = value
            button = window.add_button(text, response)
            self._classes(button, {"primary": "bridge-primary",
                                   "danger": "bridge-danger",
                                   "danger_solid": "bridge-danger-solid",
                                   }.get(style, "bridge-button"))
        window.show_all()
        answer = values.get(window.run())
        window.destroy()
        return answer

    def confirm(self, title, body, yes=None, danger=False) -> bool:
        return self.dialog(
            title, body,
            [(yes or self.s("yes_do_it"), True,
              "danger_solid" if danger else "primary"),
             (self.s("cancel"), False, "secondary")]) is True

    def tell(self, title, body, detail=""):
        self.dialog(title, body, [(self.s("ok"), True, "primary")],
                    detail=detail)

    # -- banner, refresh, threads -------------------------------------------

    def set_banner(self, kind, text):
        self.banner = (kind, text) if text else None
        self._paint_banner()

    def _paint_banner(self):
        banner = self.w.get("banner")
        if banner is None:
            return
        context = banner.get_style_context()
        for name in ("bridge-banner-ok", "bridge-banner-error",
                     "bridge-banner-info"):
            context.remove_class(name)
        if not self.banner:
            banner.hide()
            return
        kind, text = self.banner
        context.add_class(f"bridge-banner-"
                          f"{kind if kind in ('ok', 'error') else 'info'}")
        banner.set_text(text)
        self.reveal(banner)

    def _in_thread(self, work, done):
        """Network and file work off the UI thread, always.

        GTK is single-threaded: the result comes home through
        GLib.idle_add, so a slow /health or a 15-second start can never
        freeze the owner's window.
        """
        def run():
            try:
                result, error = work(), None
            except Exception as problem:    # shown, never swallowed
                result, error = None, problem
            GLib.idle_add(lambda: done(result, error) or False)
        threading.Thread(target=run, daemon=True).start()

    def _refresh_now(self):
        if not self._refreshing:
            self._refreshing = True

            def done(snap, _error):
                self._refreshing = False
                if snap:
                    self.snap = snap
                    self._apply_snapshot()
            self._in_thread(lambda: self.controller.snapshot(), done)

    def _first_refresh(self):
        self._refresh_now()
        return False

    def _refresh_loop(self):
        self._refresh_now()
        return True                     # every 3 seconds, for good

    def _tick(self):
        if self.pairing:
            self._paint_pairing()
        return True

    def _auto_start(self):
        self.action_start()
        return False

    def _act(self, work, done, waiting=None):
        """One owner action at a time, off the UI thread."""
        if self.busy:
            return
        self.busy = True
        self.set_banner("info", waiting or self.s("working"))

        def finish(result, error):
            self.busy = False
            if error is not None:
                self.set_banner("error",
                                f"{self.s('reason_generic')} ({error})")
            else:
                done(result)
            if not self._quitting:
                self._refresh_now()
        self._in_thread(work, finish)

    def _reason_text(self, result):
        reason = (result or {}).get("reason") or "generic"
        key = f"reason_{reason}"
        if key not in core.STRINGS[self.lang]:
            key = "reason_generic"
        return self.s(key, port=(result or {}).get("port")
                      or (self.snap or {}).get("port") or core.DEFAULT_PORT)

    def _failed(self, result):
        text = self._reason_text(result)
        detail = (result or {}).get("detail") or ""
        self.set_banner("error", text)
        if detail:
            self.tell(self.s("start_failed_title")
                      if (result or {}).get("reason") in
                      ("agent_exited", "start_timeout", "no_tailscale",
                       "port_busy", "agent_missing")
                      else self.s("reason_generic"), text, detail=detail)

    # -- showing the state ----------------------------------------------------

    def _apply_snapshot(self):
        snap = self.snap
        if not snap or "state_title" not in self.w:
            return
        state = snap["state"]
        for widget in (self.w["state_dot"], self.w["state_title"]):
            context = widget.get_style_context()
            for name in core.STATE_COLOURS:
                context.remove_class(f"bridge-state-{name}")
            context.add_class(f"bridge-state-{state}")
        self.w["state_title"].set_text(self.s(f"state_{state}"))
        what = f"state_{state}_what"
        if state == "stopped" and snap["paused"]:
            what = "state_stopped_paused_what"
        self.w["state_what"].set_text(self.s(what, port=snap["port"]))
        if snap["legacy"]:
            self.w["legacy_note"].set_text(self.s("legacy_note"))
            self.reveal(self.w["legacy_note"])
        else:
            self.w["legacy_note"].hide()
        self.w["address"].set_text(snap["address"]
                                   or self.s("address_none"))
        self.w["copy_address"].set_sensitive(bool(snap["address"]))

        if snap["paired"]:
            name = snap["client_name"] or self.s("connected_name_unknown")
            when = core.format_time(snap["paired_at"], self.lang)
            self.w["who"].set_text(
                self.s("connected_since", name=name, when=when)
                if when else name)
        else:
            self.w["who"].set_text(self.s("connected_nobody"))

        if snap["last_activity"]:
            entry = core.humanize_audit(snap["last_activity"], self.lang)
            self.w["last"].set_text(
                entry["text"]
                + (f"  •  {entry['when']}" if entry["when"] else ""))
        else:
            self.w["last"].set_text(self.s("last_activity_none"))

        version = self.s("version_agent_app", agent=snap["agent_version"],
                         app=core.VERSION) if snap["agent_version"] \
            else self.s("version_app_only", app=core.VERSION)
        started = core.format_time(snap["started_at"], self.lang)
        if started:
            version += f"  •  {self.s('started_at', when=started)}"
        self.w["version"].set_text(version)

        self.w["primary"].set_label(
            self.s("stop") if snap["running"] else self.s("start"))
        self.w["pause"].set_label(
            self.s("resume") if snap["paused"] else self.s("pause"))
        self.w["revoke"].set_sensitive(bool(snap["paired"]))
        self.w["permissions_intro"].set_text(self.s("permissions_intro"))
        self.w["permissions_note"].set_text(
            self.s("legacy_note") if snap["legacy"] else
            self.s("permissions_live") if snap["running"]
            else self.s("permissions_offline"))
        for name, switch in self.permission_switches.items():
            self.paint_switch(switch, self.permission_words.get(name),
                              bool(snap["permissions"][name]))
        self.paint_switch(self.w["autostart"], self.w["autostart_word"],
                          self.controller.autostart_enabled())
        if not self.names_loaded:
            self._names = (snap["device_name"], snap["assistant_name"])
            self.w["device_entry"].set_text(snap["device_name"])
            self.w["assistant_entry"].set_text(snap["assistant_name"])
            self.names_loaded = True

        # A code the agent no longer has open is not shown as if it works.
        if self.pairing and snap["running"] and not snap["legacy"] \
                and snap["control_ok"] and not snap["pairing_open"]:
            self.pairing = None
            self.set_banner("info", self.s("code_gone"))
        self._paint_pairing()
        if self.page == "log":
            self._refresh_log()

    def _paint_pairing(self):
        outer = self.w.get("pairing_outer")
        if outer is None:
            return
        if not self.pairing:
            outer.hide()
            return
        expires = self.pairing.get("expires_at")
        if isinstance(expires, (int, float)) and expires <= time.time():
            self.pairing = None
            outer.hide()
            self.set_banner("info", self.s("code_expired"))
            return
        self.w["code_what"].set_text(self.s("code_what"))
        self.w["code"].set_text(self.pairing["code"])
        self.w["countdown"].set_text(
            self.s("code_countdown",
                   time=core.format_countdown(expires - time.time()))
            if isinstance(expires, (int, float)) else "")
        self.reveal(outer)

    def _scroll_to_pairing(self):
        """A code the owner has to copy must not hide below the fold."""
        scroller = self.scrollers.get("status")
        outer = self.w.get("pairing_outer")
        if scroller is None or outer is None or not outer.get_visible():
            return

        def scroll():
            child = scroller.get_child()
            point = outer.translate_coordinates(child, 0, 0)
            if point is not None:
                adjustment = scroller.get_vadjustment()
                adjustment.set_value(max(adjustment.get_lower(),
                                         point[1] - 12))
            return False
        GLib.idle_add(scroll)           # after GTK has laid the card out

    def _paint_update(self):
        label = self.w.get("update_result")
        if label is None:
            return
        result = self.update_result
        if not result:
            label.set_text("")
            self.w["update_github"].hide()
            return
        if not result["ok"]:
            label.set_text(self.s("update_failed"))
            self.w["update_github"].hide()
        elif result["newer"]:
            label.set_text(self.s("update_newer", latest=result["latest"],
                                  current=result["current"]))
            self.reveal(self.w["update_github"])
        else:
            label.set_text(self.s("update_latest",
                                  current=result["current"]))
            self.w["update_github"].hide()

    def _refresh_log(self, force=False):
        text = self.w.get("log_text")
        if text is None:
            return
        entries = core.read_audit(self.controller.state_dir)
        signature = (len(entries), json.dumps(entries[:1], sort_keys=True,
                                              default=str), self.lang)
        if not force and signature == self.audit_signature:
            return
        self.audit_signature = signature
        buffer = text.get_buffer()
        buffer.set_text("")
        if not entries:
            buffer.insert(buffer.get_end_iter(), self.s("log_empty"))
        for entry in entries:
            shown = core.humanize_audit(entry, self.lang)
            if shown["when"]:
                buffer.insert_with_tags_by_name(
                    buffer.get_end_iter(), shown["when"] + "   ", "when")
            buffer.insert(buffer.get_end_iter(), shown["text"] + "\n")

    # -- actions (the Tk window's, decision for decision) --------------------

    def action_primary(self):
        if self.snap and self.snap["running"]:
            self.action_stop()
        else:
            self.action_start()

    def action_start(self):
        def done(result):
            if result.get("ok"):
                self.set_banner(
                    "ok", self.s("already_running") if result.get("already")
                    else self.s("started_ok"))
            else:
                self._failed(result)
        self._act(self.controller.start_agent, done,
                  waiting=self.s("starting"))

    def action_stop(self):
        snap = self.snap or {}

        def done(result):
            if result.get("ok"):
                self.pairing = None
                self.set_banner("ok", self.s("stopped_ok"))
            else:
                self._failed(result)
        self._act(lambda: self.controller.stop_agent(snap), done)

    def action_pause(self):
        paused = not bool((self.snap or {}).get("paused"))

        def done(_result):
            self.set_banner("ok", self.s("paused_ok") if paused
                            else self.s("resumed_ok"))
        self._act(lambda: self.controller.set_paused(paused), done)

    def action_new_code(self):
        snap = self.snap or {}
        if not snap.get("running"):
            self.set_banner("error", self.s("reason_not_running"))
            return
        if snap.get("paired") and not self.confirm(
                self.s("code_warn_title"), self.s("code_warn_body"),
                yes=self.s("new_code")):
            return

        def done(result):
            if result.get("ok"):
                self.pairing = {
                    "code": result["code"],
                    "expires_at": result.get("pairing_expires_at")}
                self.set_banner(None, "")
                self._paint_pairing()
                self._scroll_to_pairing()
            else:
                self._failed(result)
        self._act(lambda: self.controller.open_pairing(snap), done)

    def action_close_code(self):
        snap = self.snap or {}

        def done(result):
            if result.get("ok"):
                self.pairing = None
                self.set_banner("ok", self.s("code_closed_ok"))
                self._paint_pairing()
            else:
                self._failed(result)
        self._act(lambda: self.controller.close_pairing(snap), done)

    def action_revoke(self):
        snap = self.snap or {}
        name = snap.get("client_name") or self.s("connected_name_unknown")
        if not self.confirm(self.s("revoke_title"),
                            self.s("revoke_body", name=name),
                            yes=self.s("revoke"), danger=True):
            return

        def done(result):
            if result.get("ok"):
                self.pairing = None
                self.set_banner("ok", self.s("revoke_ok"))
            else:
                self._failed(result)
        self._act(lambda: self.controller.revoke(snap), done)

    def action_permission(self, name, enabled):
        snap = self.snap or {}
        if name == "commands" and enabled and not self.confirm(
                self.s("commands_warn_title"),
                self.s("commands_warn_body"),
                yes=self.s("perm_commands"), danger=True):
            return                      # the switch never moved; truth kept

        def done(result):
            if result.get("ok"):
                self.set_banner(
                    "ok", self.s("permission_saved_live")
                    if result.get("live")
                    else self.s("permission_saved_offline"))
            else:
                self._failed(result)
        self._act(lambda: self.controller.set_permission(snap, name,
                                                         enabled), done)

    def action_autostart(self, enabled):
        def done(_result):
            self.paint_switch(self.w["autostart"],
                              self.w["autostart_word"], enabled)
            self.set_banner("ok", self.s("autostart_on_ok") if enabled
                            else self.s("autostart_off_ok"))
        self._act(lambda: self.controller.set_autostart(enabled), done)

    def action_save_names(self):
        snap = self.snap or {}
        device = self.w["device_entry"].get_text()
        assistant = self.w["assistant_entry"].get_text()
        self._names = (device, assistant)

        def done(result):
            if result.get("ok"):
                self.set_banner(
                    "ok", self.s("names_saved_live") if result.get("live")
                    else self.s("names_saved_offline"))
            elif result.get("reason") == "device_name_empty":
                self.set_banner("error", self.s("device_name_empty"))
            else:
                self._failed(result)
        self._act(lambda: self.controller.save_settings(snap, device,
                                                        assistant), done)

    def action_update_check(self):
        def done(result):
            self.update_result = result
            self.set_banner(None, "")
            self._paint_update()
        self._act(core.check_update, done)

    def action_copy_address(self):
        if self.snap and self.snap["address"]:
            core.copy_to_clipboard(_GtkClipboard(), self.snap["address"])
            self.set_banner("ok", self.s("copied"))

    def action_copy_code(self):
        if not self.pairing:
            return
        snap = self.snap or {}
        core.copy_to_clipboard(_GtkClipboard(), core.pairing_share_text(
            self.lang, snap.get("device_name") or socket.gethostname(),
            snap.get("address") or "", self.pairing["code"]))
        self.set_banner("ok", self.s("copied"))

    def action_open_folder(self):
        folder = self.controller.state_dir
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(folder))   # noqa: S606 - the owner's folder
        else:
            subprocess.Popen(["xdg-open", str(folder)],
                             start_new_session=True)

    def action_uninstall(self):
        if not self.confirm(self.s("uninstall_title"),
                            self.s("uninstall_body"),
                            yes=self.s("uninstall"), danger=True):
            return
        result = self.controller.launch_uninstaller()
        if result.get("ok"):
            self._quit()
        elif result.get("reason") == "no_terminal":
            self.tell(self.s("settings_uninstall"),
                      self.s("uninstall_no_terminal", path=result["path"]))
        else:
            self.tell(self.s("settings_uninstall"),
                      self.s("uninstall_missing",
                             names=self.controller.uninstaller_names(),
                             install_dir=self.controller.install_dir,
                             state_dir=self.controller.state_dir))

    def _quit(self):
        self._quitting = True
        self.window.destroy()
        Gtk.main_quit()

    def on_close(self, _window, _event):
        snap = self.snap or {}
        if not snap.get("running"):
            self._quit()
            return True
        # Closing a window must never quietly decide this either way.
        answer = self.dialog(
            self.s("close_title"), self.s("close_body"),
            [(self.s("close_keep"), "keep", "primary"),
             (self.s("close_stop"), "stop", "danger"),
             (self.s("cancel"), "cancel", "secondary")])
        if answer == "keep":
            self._quit()
        elif answer == "stop":
            def done(result):
                if result.get("ok"):
                    self._quit()
                else:
                    self._failed(result)    # still open, and says why
            self._act(lambda: self.controller.stop_agent(snap), done)
        return True                     # we close it ourselves, or not

    def run(self):
        Gtk.main()
        return 0
