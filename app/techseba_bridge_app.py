#!/usr/bin/env python3
"""Techseba Bridge -- the window.  Everything, without a terminal.

The agent (techseba_bridge_agent.py) is the part your AI assistant talks
to, over your own Tailscale network.  This app is the part *you* talk to:
one ordinary window where the owner of the PC can see whether the bridge
is running, who is connected, what was done last, and can start it, pause
it, make a new pairing code, cancel a pairing, turn each permission on or
off, read the log in plain words, and remove the whole thing.  A terminal
scares most people, and nobody should need one to control their own PC.

Pure Python standard library, Tkinter for the window, Windows and Ubuntu.
Bengali first (the owner this was built for speaks Bengali), English one
click away, and the choice is remembered.

How the window talks to the agent -- deliberately boring, all local:

* ``runtime.json`` in the state folder says where a running agent is;
  ``GET /health`` on that address (directly, never through a proxy)
  proves it really is our bridge answering, not a leftover file.
* Commands go through two small files in the state folder,
  ``control-request.json`` and ``control-result.json``.  No new network
  port, no password, nothing a stranger could reach: whoever can write
  into your own state folder is already you.
* Pause is the ``PAUSED`` file, exactly as it always was, so it works
  even with an older agent.
* When the agent is stopped, permissions and names are written straight
  into ``config.json`` (atomically, other keys untouched) and the window
  says plainly that they take effect at the next start.

Honesty rules, learned from real setups:

* "Running" is only ever said after /health answered as techseba-bridge.
  A start that cannot be proved is reported as not proved, with the
  agent's own reason from its log -- never a cheerful guess.
* An older agent (no runtime.json, but /health answers) is shown as
  running; Pause still works, and the rest says what to do instead of
  pretending.
* The pairing token hash in state.json is never read into the window,
  let alone shown.  The log is translated from a fixed list of known
  fields; unknown fields are not dumped onto the screen.
* Closing this window while the bridge runs always asks first.  Nothing
  keeps running hidden because a window was closed by accident -- and
  nothing stops by accident either.
* Update check only *looks*.  It never downloads or installs anything.

One known limit, said plainly, and routed around: Tk 8.6 on Linux has
no complex-text shaping, so Bengali falls apart in it ("করো" draws as
"করে।", conjunct letters break).  That is not acceptable in a
Bengali-first window, so on Linux this file opens the GTK window in
techseba_bridge_gtk.py instead -- Pango/HarfBuzz shape Bengali
properly -- and only falls back to Tk, with an honest note, if
PyGObject is missing or broken.  Windows keeps Tk, where the system
text stack does the shaping.  Both windows share everything in this
file: one controller, one set of words, one truth.

    techseba_bridge_app.py [--state-dir P] [--install-dir P] [--port N]
                           [--lang bn|en] [--start] [--gtk | --tk]

``--start`` (what autostart uses) opens the window and immediately makes
sure the agent is running, visibly, with the reason on screen if it
cannot.

The logic and the window are kept apart on purpose: everything above the
UI section works with no display at all, which is what tests/test_app.py
exercises.
"""

from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path

try:                                   # logic must import without Tk
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk
except Exception:                      # pragma: no cover - no Tk installed
    tk = None
    tkfont = None
    ttk = None

VERSION = "0.4.2"
NAME = "techseba-bridge"
DEFAULT_PORT = 8765
GITHUB_URL = "https://github.com/idoyoudocan/techseba-bridge"
VERSION_URL = ("https://raw.githubusercontent.com/idoyoudocan/"
               "techseba-bridge/main/VERSION")
TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
# Windows, learned on the first real PC (0.4.0, 2026-12-20): this window
# runs under pythonw.exe, which has no console, so every console program
# it starts (tailscale.exe for the 3-second status check, PowerShell for
# a shortcut) was given a brand-new black console window by Windows --
# opening and closing by itself, over and over.  CREATE_NO_WINDOW is how
# a background helper stays background.  A literal, not
# subprocess.CREATE_NO_WINDOW, so the flag is testable on Linux too.
CREATE_NO_WINDOW = 0x08000000

PERMISSIONS = ("screen", "input", "files", "commands")
CONFIG_PERMISSION_KEYS = {
    "screen": "allow_screen",
    "input": "allow_input",
    "files": "allow_files",
    "commands": "allow_commands",
}
# Screen, mouse/keyboard and files are the bridge itself, so they are on
# unless the owner turned them off.  Commands are the dangerous extra:
# off unless the owner explicitly said yes.  Same defaults as the agent.
PERMISSION_DEFAULTS = {"screen": True, "input": True, "files": True,
                       "commands": False}

CONTROL_ACTIONS = ("status", "open_pairing", "close_pairing", "revoke",
                   "set_permission", "set_settings", "shutdown")

# --------------------------------------------------------------------------
# Words.  Every key exists in both languages (a test pins that down), in
# plain human language.  "Port" and "Tailscale" stay, because the owner
# will meet those words elsewhere -- but they are explained, not assumed.
# No assistant's name is built in anywhere: {assistant} is the owner's own
# name for theirs from config.json, or "আপনার AI সহকারী".
# --------------------------------------------------------------------------

STRINGS = {
    "bn": {
        "window_title": "Techseba Bridge",
        "tagline": "আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।",
        "other_language": "English",
        "nav_status": "অবস্থা",
        "nav_permissions": "অনুমতি",
        "nav_log": "লগ",
        "nav_settings": "সেটিংস",
        "footer": "Techseba  •  খোলা সফটওয়্যার (MIT)  •  সংস্করণ {version}",
        "state_running": "চলছে",
        "state_running_what": "{assistant} আপনার Tailscale নেটওয়ার্ক দিয়ে "
                              "এই PC-তে আসতে পারবে — শুধু যতটুকু অনুমতি "
                              "আপনি দিয়েছেন, ততটুকুই।",
        "state_paused": "থামানো আছে (Paused)",
        "state_paused_what": "Bridge চলছে, কিন্তু সব কাজ থামানো — {assistant} "
                             "এখন কিছুই দেখতে বা করতে পারবে না। যখন চাইবেন, "
                             "আবার চালু করে দিন।",
        "state_stopped": "বন্ধ",
        "state_stopped_what": "Bridge বন্ধ, তাই কেউ এই PC-তে আসতে পারবে না। "
                              "চালু করতে নিচের বোতামে চাপ দিন।",
        "state_stopped_paused_what": "Bridge বন্ধ, আর Pause-ও দেওয়া আছে। "
                                     "চালু করলেও Pause না তোলা পর্যন্ত "
                                     "কেউ কিছু করতে পারবে না।",
        "state_no_tailscale": "Tailscale পাওয়া যাচ্ছে না",
        "state_no_tailscale_what": "Tailscale হলো আপনার নিজের ব্যক্তিগত "
                                   "নেটওয়ার্ক — Bridge শুধু ওই পথেই চলে, "
                                   "সাধারণ ইন্টারনেটে কখনো নয়। এই PC-তে "
                                   "Tailscale চালু/লগইন করা আছে কিনা দেখুন, "
                                   "তারপর আবার চালু করুন।",
        "state_port_busy": "Port অন্য প্রোগ্রামের দখলে",
        "state_port_busy_what": "Port হলো PC-র একটা নম্বর-দেওয়া দরজা। "
                                "{port} নম্বর দরজাটা অন্য একটা প্রোগ্রাম "
                                "ব্যবহার করছে, তাই Bridge ওখানে বসতে পারছে "
                                "না। ওই প্রোগ্রামটা বন্ধ করুন, অথবা "
                                "installer আবার চালিয়ে অন্য ফাঁকা port "
                                "বাছুন।",
        "state_unknown": "ঠিক বোঝা যাচ্ছে না",
        "state_unknown_what": "Bridge-এর সাড়া পাওয়া যাচ্ছে না, আবার পরিষ্কার "
                              "কারণও না। একটু পরে জানালাটা নিজেই আবার "
                              "দেখবে; লগ পাতায় শেষ কাজগুলো দেখতে পারেন।",
        "legacy_note": "এটা Bridge-এর পুরনো সংস্করণ চলছে। Pause এখান থেকে "
                       "কাজ করবে, কিন্তু বাকি কাজগুলো নতুন সংস্করণে জানালা "
                       "থেকেই হবে — একবার পুরনোটা বন্ধ করে এই জানালা থেকে "
                       "চালু করুন।",
        "address": "ঠিকানা (IP আর port — দুটোই লাগবে)",
        "address_none": "এখনো ঠিকানা নেই",
        "copy": "Copy করো",
        "copied": "Copy হয়ে গেছে",
        "connected_who": "কে যুক্ত আছে",
        "connected_nobody": "কেউ যুক্ত নেই। যুক্ত করতে নিচে নতুন pairing "
                            "code বানান।",
        "connected_since": "{name}  •  যুক্ত হয়েছে {when}",
        "connected_name_unknown": "একজন সহকারী যুক্ত আছে",
        "last_activity": "শেষ কাজ",
        "last_activity_none": "এখনো কোনো কাজের লেখা নেই।",
        "version_line": "সংস্করণ",
        "version_agent_app": "Bridge {agent}  •  এই জানালা {app}",
        "version_app_only": "এই জানালা {app}",
        "started_at": "চালু হয়েছে {when}",
        "refresh_note": "জানালাটা কয়েক সেকেন্ড পরপর নিজেই অবস্থা দেখে নেয়।",
        "start": "Bridge চালু করো",
        "stop": "Bridge বন্ধ করো",
        "pause": "Pause করো",
        "resume": "Pause তোলো (Resume)",
        "new_code": "নতুন pairing code",
        "revoke": "যুক্ত হওয়া বাতিল করো",
        "working": "একটু অপেক্ষা করুন…",
        "starting": "Bridge চালু করা হচ্ছে, তারপর সত্যি চলছে কিনা যাচাই "
                    "করা হবে…",
        "started_ok": "Bridge চলছে — যাচাই করে দেখা হয়েছে, সাড়া দিচ্ছে।",
        "already_running": "Bridge আগেই চলছিল।",
        "stopped_ok": "Bridge বন্ধ হয়ে গেছে। এখন কেউ এই PC-তে আসতে পারবে না।",
        "paused_ok": "Pause দেওয়া হয়েছে — সঙ্গে সঙ্গে সব কাজ থেমে গেছে।",
        "resumed_ok": "Pause তোলা হয়েছে।",
        "start_failed_title": "Bridge চালু হলো না",
        "reason_no_tailscale": "Tailscale-এর ঠিকানা পাওয়া যায়নি। Tailscale "
                               "চালু করে লগইন করা আছে কিনা দেখুন — Bridge "
                               "শুধু আপনার নিজের Tailscale নেটওয়ার্কেই "
                               "চলে, সাধারণ ইন্টারনেটে নয়।",
        "reason_port_busy": "{port} নম্বর port-টা অন্য প্রোগ্রাম দখল করে "
                            "আছে। ওটা বন্ধ করুন, অথবা installer আবার "
                            "চালিয়ে অন্য ফাঁকা port বাছুন।",
        "reason_agent_missing": "Bridge-এর মূল ফাইলটা "
                                "(techseba_bridge_agent.py) এই জানালার পাশে "
                                "পাওয়া যাচ্ছে না। Installer আবার চালালে "
                                "সব ফাইল ঠিক জায়গায় বসবে।",
        "reason_start_timeout": "Bridge চালু করা হয়েছে, কিন্তু নির্দিষ্ট "
                                "সময়ে সাড়া পাওয়া যায়নি — তাই চলছে বলা "
                                "যাচ্ছে না। জানালাটা নিজেই আবার দেখবে; না "
                                "হলে লগ ফোল্ডারের agent.log-এ কারণ থাকবে।",
        "reason_agent_exited": "Bridge চালু হয়েই থেমে গেছে। ওর নিজের লেখা "
                               "কারণটা নিচে দেওয়া হলো।",
        "reason_legacy": "পুরনো সংস্করণ চলছে বলে এই কাজটা জানালা থেকে "
                         "হবে না। একবার পুরনোটা বন্ধ করে এই জানালা থেকে "
                         "চালু করুন — তারপর সব এখান থেকেই হবে।",
        "reason_not_running": "Bridge এখন চলছে না। আগে চালু করুন, তারপর "
                              "এই কাজটা হবে।",
        "reason_control_timeout": "Bridge সাড়া দিচ্ছে না। একটু পরে আবার "
                                  "চেষ্টা করুন; না হলে Bridge বন্ধ করে "
                                  "আবার চালু করুন।",
        "reason_generic": "কাজটা হলো না।",
        "detail_label": "Bridge যা লিখেছে:",
        "ok": "ঠিক আছে",
        "cancel": "বাতিল",
        "yes_do_it": "হ্যাঁ, করো",
        "code_title": "Pairing code",
        "code_what": "এই কোডটা {assistant}-কে পাঠান। কোডটা একবারই কাজ "
                     "করবে, আর সময় শেষ হলে নিজেই বাতিল হয়ে যাবে। "
                     "অন্য কাউকে দেবেন না।",
        "code_countdown": "বাকি সময়: {time}",
        "code_expired": "কোডটার সময় শেষ। দরকার হলে নতুন কোড বানান।",
        "code_gone": "কোডটা আর খোলা নেই — হয় যুক্ত হওয়া হয়ে গেছে, নয়তো "
                     "বন্ধ করা হয়েছে।",
        "code_copy": "ঠিকানা আর কোড Copy করো",
        "code_close": "কোডটা বন্ধ করো",
        "code_closed_ok": "কোডটা বন্ধ করা হয়েছে। এখন ওই কোডে কেউ যুক্ত "
                          "হতে পারবে না।",
        "code_warn_title": "আগে থেকেই একজন যুক্ত আছে",
        "code_warn_body": "নতুন কোড বানালে এখনই কিছু বদলাবে না। কিন্তু "
                          "নতুন কেউ ওই কোডে যুক্ত হলেই আগের যুক্ত হওয়াটা "
                          "বাদ হয়ে যাবে — একসঙ্গে একজনই থাকতে পারে। "
                          "তবু নতুন কোড বানাবেন?",
        "revoke_title": "যুক্ত হওয়া বাতিল করবেন?",
        "revoke_body": "বাতিল করলে {name} আর এই PC-তে আসতে পারবে না। আবার "
                       "আসতে হলে নতুন pairing code লাগবে, যেটা শুধু আপনিই "
                       "বানাতে পারেন।",
        "revoke_ok": "যুক্ত হওয়া বাতিল হয়েছে। নতুন কোড ছাড়া কেউ আসতে "
                     "পারবে না।",
        "permissions_intro": "{assistant} এই PC-তে কী কী করতে পারবে, সেটা "
                             "এখানেই ঠিক করা। সুইচ বন্ধ করলেই ওই কাজটা "
                             "আর হবে না।",
        "permissions_offline": "Bridge এখন বন্ধ, তাই এখানকার বদল পরের "
                               "চালুতে কাজ করবে।",
        "permissions_live": "Bridge চলছে — বদল সঙ্গে সঙ্গেই কাজ করবে।",
        "perm_screen": "স্ক্রিন দেখা",
        "perm_screen_why": "সহকারী স্ক্রিনে কী আছে দেখতে পারবে — ছবি আর "
                           "লেখা, দুটোই। এটা বন্ধ করলে সহকারী প্রায় "
                           "অন্ধ হয়ে যাবে।",
        "perm_input": "মাউস আর কিবোর্ড",
        "perm_input_why": "সহকারী মাউস নাড়াতে, ক্লিক করতে আর লিখতে "
                          "পারবে। আপনি নিজে মাউস ধরলেই সবসময় আপনার "
                          "হাতেই নিয়ন্ত্রণ।",
        "perm_files": "ফাইল",
        "perm_files_why": "সহকারী ফাইলের তালিকা দেখতে, ফাইল নিতে আর "
                          "দিতে পারবে।",
        "perm_commands": "Command চালানো",
        "perm_commands_why": "সবচেয়ে ক্ষমতার অনুমতি, তাই শুরুতে বন্ধ "
                             "থাকে — সেটাই নিরাপদ। চালু করলে সহকারী এই "
                             "PC-তে যেকোনো command চালাতে পারবে। স্ক্রিন, "
                             "মাউস, কিবোর্ড, ফাইলের জন্য এটা লাগে না।",
        "on": "চালু",
        "off": "বন্ধ",
        "commands_warn_title": "Command চালানোর অনুমতি দেবেন?",
        "commands_warn_body": "এটা সবচেয়ে বড় অনুমতি। চালু করলে {assistant} "
                              "এই PC-তে যেকোনো command চালাতে পারবে — "
                              "প্রোগ্রাম বসানো, ফাইল বদলানো, সবই। পুরোপুরি "
                              "ভরসা না থাকলে বন্ধই রাখুন। পরে যেকোনো "
                              "সময় বন্ধ করা যাবে, আর প্রতিটা command লগে "
                              "লেখা থাকবে।",
        "permission_saved_live": "অনুমতি বদলে গেছে — এখনই কাজ করছে।",
        "permission_saved_offline": "অনুমতি সেভ হয়েছে — Bridge পরের বার "
                                    "চালু হলে কাজ করবে।",
        "log_intro": "সহকারী এই PC-তে যা যা করেছে, সব এখানে লেখা থাকে — "
                     "আপনার নিজের PC-তেই, বাইরে কোথাও যায় না। যা টাইপ "
                     "করা হয়েছে বা গোপন চাবি, সেগুলো লগে থাকেই না।",
        "log_empty": "এখনো কোনো কাজের লেখা নেই।",
        "log_refresh": "আবার দেখো",
        "open_folder": "লগের ফোল্ডার খোলো",
        "settings_autostart": "লগইন করলে নিজে চালু হবে",
        "settings_autostart_why": "PC-তে লগইন করলেই এই জানালাটা খুলবে আর "
                                  "Bridge চালু হবে — চোখের সামনেই, লুকানো "
                                  "কিছু নয়। সুইচ বন্ধ করলেই সরিয়ে দেওয়া "
                                  "হবে।",
        "autostart_on_ok": "হয়ে গেছে — লগইন করলে Bridge নিজে চালু হবে।",
        "autostart_off_ok": "সরিয়ে দেওয়া হয়েছে — লগইন করলে আর নিজে "
                            "চালু হবে না।",
        "settings_names": "নাম",
        "device_name": "এই PC-র নাম",
        "assistant_name": "সহকারীর নাম (ঐচ্ছিক)",
        "assistant_name_hint": "খালি রাখলে জানালায় শুধু “আপনার AI সহকারী” "
                               "লেখা থাকবে — এই অ্যাপে কারো নাম বসানো নেই।",
        "save_names": "নাম সেভ করো",
        "names_saved_live": "নাম সেভ হয়েছে।",
        "names_saved_offline": "নাম সেভ হয়েছে — Bridge পরের বার চালু "
                               "হলে ওদিকেও নতুন নাম যাবে।",
        "device_name_empty": "PC-র নাম খালি রাখা যাবে না।",
        "settings_language": "ভাষা",
        "language_bn": "বাংলা",
        "language_en": "English",
        "settings_update": "আপডেট",
        "update_check": "নতুন সংস্করণ আছে কিনা দেখো",
        "update_why": "শুধু দেখে জানাবে — নিজে নিজে কিছু নামাবে বা বসাবে "
                      "না। নতুন সংস্করণ নেওয়ার সিদ্ধান্ত আপনার।",
        "update_newer": "নতুন সংস্করণ এসেছে: {latest} (আপনারটা {current})।",
        "update_latest": "আপনারটাই সবশেষ সংস্করণ ({current})।",
        "update_failed": "আপডেট দেখা গেল না — ইন্টারনেট হয়তো নেই, অথবা "
                         "GitHub সাড়া দিচ্ছে না। পরে আবার চেষ্টা করুন।",
        "open_github": "GitHub-এ খোলো",
        "settings_help": "সাহায্য",
        "help_why": "নিয়ম, ব্যাখ্যা আর পুরো কোড GitHub-এ খোলা আছে — "
                    "কী চলছে, নিজেই দেখে নিতে পারেন।",
        "settings_uninstall": "সরিয়ে ফেলা",
        "uninstall_why": "Bridge পুরোপুরি সরিয়ে ফেলবে — প্রোগ্রাম, "
                         "shortcut, autostart, আর যুক্ত হওয়ার চাবিসহ। "
                         "Tailscale আর Python থাকবে, ওগুলো সাধারণ "
                         "প্রোগ্রাম।",
        "uninstall": "Bridge সরিয়ে ফেলো (Uninstall)",
        "uninstall_title": "সত্যিই সরিয়ে ফেলবেন?",
        "uninstall_body": "Uninstaller খুলবে আর এই জানালাটা বন্ধ হয়ে "
                          "যাবে। ওখানে যা যা সরানো হচ্ছে, সব লেখা থাকবে। "
                          "পরে চাইলে আবার বসানো যাবে, তখন নতুন করে "
                          "যুক্ত করতে হবে।",
        "uninstall_missing": "Uninstaller ফাইলটা পাওয়া যাচ্ছে না "
                             "({names})। হাতে সরাতে হলে এই ফোল্ডার দুটো "
                             "মুছুন: {install_dir} আর {state_dir} — আর "
                             "autostart সুইচটা আগে বন্ধ করে নিন।",
        "uninstall_no_terminal": "Uninstaller আছে, কিন্তু খোলার মতো "
                                 "terminal পাওয়া গেল না। ফাইলটা এখানে: "
                                 "{path} — ওটা চালালেই সরানো হবে।",
        "close_title": "জানালা বন্ধ করছেন — Bridge-এর কী হবে?",
        "close_body": "Bridge এখন চলছে। জানালা বন্ধ করলেও ওটা পেছনে "
                      "চলতে থাকতে পারে, অথবা একসঙ্গেই বন্ধ করে দিতে "
                      "পারেন। লুকানো কিছু নয় — সিদ্ধান্তটা আপনার, আর "
                      "এই জানালা আবার খুললেই অবস্থা দেখতে পাবেন।",
        "close_keep": "পেছনে চলতে থাক",
        "close_stop": "Bridge-ও বন্ধ করো",
        "share_pc": "PC",
        "share_address": "ঠিকানা",
        "share_code": "Pairing code",
        "assistant_default": "আপনার AI সহকারী",
        "audit_failed": "হয়নি",
        "audit_timeout": "সময় শেষ হয়ে গিয়েছিল",
        "audit_unknown": "Bridge-এর কাজ ({action})",
    },
    "en": {
        "window_title": "Techseba Bridge",
        "tagline": "Your own PC, your own assistant — the key stays with you.",
        "other_language": "বাংলা",
        "nav_status": "Status",
        "nav_permissions": "Permissions",
        "nav_log": "Log",
        "nav_settings": "Settings",
        "footer": "Techseba  •  Open source (MIT)  •  Version {version}",
        "state_running": "Running",
        "state_running_what": "This PC can be reached by {assistant} "
                              "over your Tailscale network — only as far "
                              "as the permissions you gave.",
        "state_paused": "Paused",
        "state_paused_what": "The bridge is running, but everything is "
                             "paused — {assistant} cannot see or do "
                             "anything right now. Resume whenever you like.",
        "state_stopped": "Off",
        "state_stopped_what": "The bridge is off, so nobody can reach this "
                              "PC. Press the button below to start it.",
        "state_stopped_paused_what": "The bridge is off, and Pause is on "
                                     "too. Even after starting, nobody can "
                                     "do anything until you resume.",
        "state_no_tailscale": "Tailscale not found",
        "state_no_tailscale_what": "Tailscale is your own private network "
                                   "— the bridge only ever runs on it, "
                                   "never on the open internet. Check that "
                                   "Tailscale is running and signed in on "
                                   "this PC, then start again.",
        "state_port_busy": "Port taken by another program",
        "state_port_busy_what": "A port is a numbered door on the PC. "
                                "Another program is using door {port}, so "
                                "the bridge cannot sit there. Close that "
                                "program, or run the installer again and "
                                "pick a free port.",
        "state_unknown": "Not clear right now",
        "state_unknown_what": "The bridge is not answering, and there is "
                              "no clear reason either. This window will "
                              "look again in a few seconds; the Log page "
                              "shows the last things that happened.",
        "legacy_note": "An older version of the bridge is running. Pause "
                       "works from here, but the rest needs the new "
                       "version — stop the old one once, then start it "
                       "from this window.",
        "address": "Address (IP and port — both are needed)",
        "address_none": "No address yet",
        "copy": "Copy",
        "copied": "Copied",
        "connected_who": "Who is connected",
        "connected_nobody": "Nobody is connected. Make a new pairing code "
                            "below to connect your assistant.",
        "connected_since": "{name}  •  connected {when}",
        "connected_name_unknown": "An assistant is connected",
        "last_activity": "Last activity",
        "last_activity_none": "Nothing has happened yet.",
        "version_line": "Version",
        "version_agent_app": "Bridge {agent}  •  this window {app}",
        "version_app_only": "This window {app}",
        "started_at": "Started {when}",
        "refresh_note": "This window checks the state by itself every few "
                        "seconds.",
        "start": "Start the bridge",
        "stop": "Stop the bridge",
        "pause": "Pause",
        "resume": "Resume",
        "new_code": "New pairing code",
        "revoke": "Cancel the pairing",
        "working": "One moment…",
        "starting": "Starting the bridge, then checking that it really "
                    "answers…",
        "started_ok": "The bridge is running — checked, it answers.",
        "already_running": "The bridge was already running.",
        "stopped_ok": "The bridge is off. Nobody can reach this PC now.",
        "paused_ok": "Paused — everything stopped at once.",
        "resumed_ok": "Resumed.",
        "start_failed_title": "The bridge did not start",
        "reason_no_tailscale": "No Tailscale address was found. Check that "
                               "Tailscale is running and signed in — the "
                               "bridge only runs on your own Tailscale "
                               "network, never the open internet.",
        "reason_port_busy": "Port {port} is taken by another program. "
                            "Close it, or run the installer again and pick "
                            "a free port.",
        "reason_agent_missing": "The bridge's main file "
                                "(techseba_bridge_agent.py) is not next to "
                                "this window. Running the installer again "
                                "puts every file back in place.",
        "reason_start_timeout": "The bridge was started, but it did not "
                                "answer in time — so we will not claim it "
                                "is running. This window keeps checking; "
                                "agent.log in the log folder has the reason.",
        "reason_agent_exited": "The bridge started and stopped again. Its "
                               "own words are below.",
        "reason_legacy": "An older version is running, so this cannot be "
                         "done from the window. Stop the old one once, "
                         "then start it from this window — after that, "
                         "everything works from here.",
        "reason_not_running": "The bridge is not running. Start it first, "
                              "then this will work.",
        "reason_control_timeout": "The bridge is not answering. Try again "
                                  "in a moment; if it keeps happening, "
                                  "stop the bridge and start it again.",
        "reason_generic": "That did not work.",
        "detail_label": "What the bridge wrote:",
        "ok": "OK",
        "cancel": "Cancel",
        "yes_do_it": "Yes, do it",
        "code_title": "Pairing code",
        "code_what": "Send this code to {assistant}. It works once, and "
                     "cancels itself when the time runs out. Do not give "
                     "it to anyone else.",
        "code_countdown": "Time left: {time}",
        "code_expired": "That code has expired. Make a new one if you "
                        "still need it.",
        "code_gone": "That code is no longer open — either the pairing "
                     "happened, or it was closed.",
        "code_copy": "Copy address and code",
        "code_close": "Close this code",
        "code_closed_ok": "The code is closed. Nobody can pair with it now.",
        "code_warn_title": "Someone is already connected",
        "code_warn_body": "Making a new code changes nothing yet. But the "
                          "moment someone new pairs with it, the old "
                          "pairing is dropped — only one at a time. Make "
                          "a new code anyway?",
        "revoke_title": "Cancel the pairing?",
        "revoke_body": "{name} will no longer be able to reach this PC. "
                       "Coming back needs a new pairing code, and only "
                       "you can make one.",
        "revoke_ok": "Pairing cancelled. Nobody can come in without a "
                     "new code.",
        "permissions_intro": "What {assistant} may do on this PC is decided "
                             "here. Turn a switch off and that thing stops "
                             "being possible.",
        "permissions_offline": "The bridge is off, so changes here take "
                               "effect at the next start.",
        "permissions_live": "The bridge is running — changes take effect "
                            "at once.",
        "perm_screen": "See the screen",
        "perm_screen_why": "Your assistant can see what is on the screen "
                           "— pictures and text. Turn this off and it is "
                           "nearly blind.",
        "perm_input": "Mouse and keyboard",
        "perm_input_why": "Your assistant can move the mouse, click and "
                          "type. The moment you grab the mouse yourself, "
                          "you are in control.",
        "perm_files": "Files",
        "perm_files_why": "Your assistant can list folders, and take and "
                          "send files.",
        "perm_commands": "Run commands",
        "perm_commands_why": "The most powerful permission, so it starts "
                             "off — that is the safe default. On, your "
                             "assistant can run any command on this PC. "
                             "Screen, mouse, keyboard and files do not "
                             "need it.",
        "on": "On",
        "off": "Off",
        "commands_warn_title": "Allow running commands?",
        "commands_warn_body": "This is the biggest permission. On, "
                              "{assistant} can run any command on this PC "
                              "— installing programs, changing files, "
                              "everything. Leave it off unless you fully "
                              "trust your assistant. You can turn it off "
                              "any time, and every command is written in "
                              "the log.",
        "permission_saved_live": "Permission changed — in effect now.",
        "permission_saved_offline": "Permission saved — it takes effect "
                                    "the next time the bridge starts.",
        "log_intro": "Everything your assistant did on this PC is written "
                     "here — on your own PC only, it goes nowhere else. "
                     "Typed text and secret keys are never in the log.",
        "log_empty": "Nothing has happened yet.",
        "log_refresh": "Refresh",
        "open_folder": "Open the log folder",
        "settings_autostart": "Start when I log in",
        "settings_autostart_why": "When you log in, this window opens and "
                                  "the bridge starts — in plain sight, "
                                  "nothing hidden. Turning the switch off "
                                  "removes it.",
        "autostart_on_ok": "Done — the bridge will start when you log in.",
        "autostart_off_ok": "Removed — it will no longer start by itself.",
        "settings_names": "Names",
        "device_name": "Name of this PC",
        "assistant_name": "Your assistant's name (optional)",
        "assistant_name_hint": "Left empty, the window simply says “your "
                               "AI assistant” — no name is built into "
                               "this app.",
        "save_names": "Save names",
        "names_saved_live": "Names saved.",
        "names_saved_offline": "Names saved — the bridge gets the new "
                               "names the next time it starts.",
        "device_name_empty": "The PC's name cannot be empty.",
        "settings_language": "Language",
        "language_bn": "বাংলা",
        "language_en": "English",
        "settings_update": "Updates",
        "update_check": "Check for a new version",
        "update_why": "It only looks and tells you — it never downloads "
                      "or installs anything by itself. Taking a new "
                      "version is your decision.",
        "update_newer": "A new version is out: {latest} (yours is "
                        "{current}).",
        "update_latest": "Yours is the latest version ({current}).",
        "update_failed": "Could not check — maybe there is no internet, "
                         "or GitHub is not answering. Try again later.",
        "open_github": "Open on GitHub",
        "settings_help": "Help",
        "help_why": "The guides, the explanations and the whole code are "
                    "open on GitHub — you can see for yourself what runs.",
        "settings_uninstall": "Removing it",
        "uninstall_why": "Removes the bridge completely — the program, "
                         "shortcuts, autostart, and the pairing key. "
                         "Tailscale and Python stay; they are ordinary "
                         "programs.",
        "uninstall": "Uninstall the bridge",
        "uninstall_title": "Really remove it?",
        "uninstall_body": "The uninstaller will open and this window will "
                          "close. It lists everything it removes. You can "
                          "install again later; pairing would be done "
                          "fresh.",
        "uninstall_missing": "The uninstaller file was not found "
                             "({names}). To remove it by hand, delete "
                             "these two folders: {install_dir} and "
                             "{state_dir} — and turn the autostart switch "
                             "off first.",
        "uninstall_no_terminal": "The uninstaller is there, but no "
                                 "terminal was found to open it in. The "
                                 "file is here: {path} — running it "
                                 "removes the bridge.",
        "close_title": "Closing the window — what about the bridge?",
        "close_body": "The bridge is running. It can keep running in the "
                      "background after this window closes, or stop "
                      "together with it. Nothing hidden — the choice is "
                      "yours, and reopening this window shows the state.",
        "close_keep": "Keep it running",
        "close_stop": "Stop the bridge too",
        "share_pc": "PC",
        "share_address": "Address",
        "share_code": "Pairing code",
        "assistant_default": "your AI assistant",
        "audit_failed": "did not work",
        "audit_timeout": "ran out of time",
        "audit_unknown": "Bridge action ({action})",
    },
}

# What each audit action means, in the owner's words.  {detail} is filled
# only from the whitelist in humanize_audit() -- never from raw fields.
AUDIT_WORDS = {
    "bn": {
        "agent.start": "Bridge চালু হয়েছে",
        "agent.stop": "Bridge বন্ধ হয়েছে",
        "pair": "সহকারী যুক্ত হয়েছে{detail}",
        "screenshot": "স্ক্রিনের ছবি নেওয়া হয়েছে",
        "observe": "স্ক্রিনে কী আছে দেখা হয়েছে",
        "ui": "জানালার বোতাম-লেখার তালিকা পড়া হয়েছে",
        "text": "স্ক্রিনের লেখা পড়া হয়েছে",
        "screen.changes": "স্ক্রিন বদলেছে কিনা দেখা হয়েছে",
        "wait": "কিছুর জন্য অপেক্ষা করা হয়েছে",
        "mouse.move": "মাউস নাড়ানো হয়েছে",
        "mouse.click": "ক্লিক করা হয়েছে",
        "mouse.scroll": "স্ক্রল করা হয়েছে",
        "mouse.drag": "মাউস টেনে নেওয়া হয়েছে",
        "ui.click": "নাম ধরে বোতামে ক্লিক করা হয়েছে",
        "keyboard.type": "লেখা টাইপ করা হয়েছে{detail}",
        "keyboard.key": "কিবোর্ডের বোতাম চাপা হয়েছে{detail}",
        "open": "খোলা হয়েছে{detail}",
        "files": "ফোল্ডারের তালিকা দেখা হয়েছে{detail}",
        "files.download": "এই PC থেকে ফাইল নেওয়া হয়েছে{detail}",
        "files.upload": "এই PC-তে ফাইল দেওয়া হয়েছে{detail}",
        "command": "Command চালানো হয়েছে{detail}",
        "batch": "একসঙ্গে কয়েকটা কাজ করা হয়েছে",
        "health": "Bridge চলছে কিনা দেখা হয়েছে",
        "info": "PC-র তথ্য দেখা হয়েছে",
        "log": "লগ দেখা হয়েছে",
        "control.open_pairing": "আপনি নতুন pairing code খুলেছেন",
        "control.close_pairing": "আপনি pairing code বন্ধ করেছেন",
        "control.revoke": "আপনি যুক্ত হওয়া বাতিল করেছেন",
        "control.set_permission": "আপনি অনুমতি বদলেছেন{detail}",
        "control.set_settings": "আপনি নাম বদলেছেন",
        "control.shutdown": "আপনি জানালা থেকে Bridge বন্ধ করেছেন",
        "control": "জানালার একটা কাজ",
    },
    "en": {
        "agent.start": "The bridge started",
        "agent.stop": "The bridge stopped",
        "pair": "An assistant paired{detail}",
        "screenshot": "Took a picture of the screen",
        "observe": "Looked at what is on the screen",
        "ui": "Read the window's buttons and text",
        "text": "Read the text on the screen",
        "screen.changes": "Checked whether the screen changed",
        "wait": "Waited for something",
        "mouse.move": "Moved the mouse",
        "mouse.click": "Clicked",
        "mouse.scroll": "Scrolled",
        "mouse.drag": "Dragged with the mouse",
        "ui.click": "Clicked a button by name",
        "keyboard.type": "Typed text{detail}",
        "keyboard.key": "Pressed a key{detail}",
        "open": "Opened{detail}",
        "files": "Listed a folder{detail}",
        "files.download": "Took a file from this PC{detail}",
        "files.upload": "Put a file on this PC{detail}",
        "command": "Ran a command{detail}",
        "batch": "Did several things at once",
        "health": "Checked the bridge is running",
        "info": "Looked at this PC's details",
        "log": "Read the log",
        "control.open_pairing": "You opened a new pairing code",
        "control.close_pairing": "You closed the pairing code",
        "control.revoke": "You cancelled the pairing",
        "control.set_permission": "You changed a permission{detail}",
        "control.set_settings": "You changed the names",
        "control.shutdown": "You stopped the bridge from the window",
        "control": "A window action",
    },
}


def t(lang: str, key: str, **values) -> str:
    """One string, in one language.  Unknown language means Bengali."""
    table = STRINGS.get(lang) or STRINGS["bn"]
    text = table.get(key) or STRINGS["bn"].get(key) or key
    if values:
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return text
    return text


# --------------------------------------------------------------------------
# Small, display-free logic
# --------------------------------------------------------------------------

def default_state_dir(platform: str | None = None) -> Path:
    """Windows %APPDATA%\\TechsebaBridge, Linux ~/.techseba-bridge.

    The same one folder the agent uses, worked out here rather than
    imported: installed files can be replaced one at a time, and this
    window must keep working next to an agent of another version.
    """
    if (platform or sys.platform) == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "TechsebaBridge"
    return Path.home() / ".techseba-bridge"


def read_json(path: Path) -> dict:
    """A JSON object from *path*, or {} -- a window must not die on a file.

    utf-8-sig (0.4.2): the Windows installer used to write config.json
    and install.json with a BOM (PowerShell 5.1 Set-Content -Encoding
    UTF8), which json.loads refuses -- the window then saw no settings
    at all.  A plain file reads exactly as before.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON so a reader only ever sees the old file or the new one.

    The agent polls control-request.json; a half-written request would be
    a mystery bug.  Temporary file in the same folder, then os.replace.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        temporary.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def update_config(state_dir: Path, changes: dict, remove=()) -> dict:
    """Change some config.json keys, keep every other key exactly.

    A config that exists but cannot be parsed is *not* quietly replaced:
    that would throw away the owner's settings to save one switch.
    """
    path = Path(state_dir) / "config.json"
    config = {}
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as error:
            raise ValueError(
                f"config.json cannot be read as JSON, so it was left "
                f"untouched: {error}") from error
        if not isinstance(config, dict):
            raise ValueError("config.json is not a JSON object, so it "
                             "was left untouched")
    config.update(changes)
    for key in remove:
        config.pop(key, None)
    atomic_write_json(path, config)
    return config


def _valid_port(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    return port if 1 <= port <= 65535 else None


def resolve_port(override=None, install: dict | None = None,
                 config: dict | None = None) -> int:
    """--port, then install.json, then config.json, then 8765."""
    for value in (override, (install or {}).get("port"),
                  (config or {}).get("port")):
        port = _valid_port(value)
        if port:
            return port
    return DEFAULT_PORT


def permissions_from_config(config: dict | None) -> dict:
    """The four switches as config.json has them, agent defaults applied.

    Only a real JSON true/false counts: a stray string must never turn
    commands on, and must never silently blind the assistant either.
    """
    config = config or {}
    result = {}
    for name in PERMISSIONS:
        value = config.get(CONFIG_PERMISSION_KEYS[name])
        result[name] = value if isinstance(value, bool) \
            else PERMISSION_DEFAULTS[name]
    return result


def clean_name(value, limit: int = 80) -> str:
    """A display name: one line, trimmed, never absurdly long."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit].strip()


def assistant_display(config: dict | None, lang: str) -> str:
    """The owner's name for their assistant, or nobody's name at all."""
    return clean_name((config or {}).get("assistant_name")) \
        or t(lang, "assistant_default")


def is_tailscale_ip(value) -> bool:
    try:
        ip = ipaddress.ip_address(str(value))
    except ValueError:
        return False
    return isinstance(ip, ipaddress.IPv4Address) and ip in TAILSCALE_NET


def find_tailscale_ip(run=subprocess.run, which=shutil.which,
                      platform: str | None = None) -> str | None:
    """This machine's Tailscale IPv4 address, or None.

    The agent's own method, kept small and copied rather than imported
    (installed files change separately): ``tailscale ip -4`` first,
    then what this hostname resolves to.  Either way the answer must be
    inside 100.64.0.0/10 or it is not used.
    """
    platform = platform or sys.platform
    candidates = []
    exe = which("tailscale")
    if exe:
        candidates.append(exe)
    if platform == "win32":
        for folder in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                       os.environ.get("ProgramFiles(x86)",
                                      r"C:\Program Files (x86)")):
            path = Path(folder) / "Tailscale" / "tailscale.exe"
            if path.exists():
                candidates.append(str(path))
    for exe in dict.fromkeys(candidates):
        try:
            result = run([exe, "ip", "-4"], capture_output=True, text=True,
                         timeout=5,
                         creationflags=CREATE_NO_WINDOW
                         if platform == "win32" else 0)
        except (OSError, subprocess.TimeoutExpired):
            continue
        for line in (result.stdout or "").splitlines():
            if is_tailscale_ip(line.strip()):
                return line.strip()
    addresses = []
    try:
        addresses += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    try:
        addresses += [info[4][0] for info in socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    for address in addresses:
        if is_tailscale_ip(address):
            return address
    return None


def fetch_health(host: str, port: int, timeout: float = 1.5):
    """Ask /health directly.  Returns (kind, data-or-None).

    kind is "ok" (our bridge answered), "other" (something answered, but
    it is not Techseba Bridge -- the port is somebody else's), "refused"
    (nothing is listening), "timeout" or "error".  http.client on
    purpose: no proxy from the environment can get between this window
    and its own PC.
    """
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        connection.request("GET", "/health",
                           headers={"Accept": "application/json"})
        response = connection.getresponse()
        body = response.read(65536)
    except ConnectionRefusedError:
        return "refused", None
    except (TimeoutError, socket.timeout):
        return "timeout", None
    except (OSError, http.client.HTTPException):
        # A reset or a non-HTTP answer still means *something* is there.
        return "other", None
    finally:
        connection.close()
    if response.status != 200:
        return "other", None
    try:
        data = json.loads(body.decode("utf-8-sig", "replace"))
    except ValueError:
        return "other", None
    if not isinstance(data, dict) or data.get("name") != NAME:
        return "other", None
    return "ok", data


def parse_version(text) -> tuple | None:
    """'v0.4.0', '0.4', '0.4.0-beta' -> comparable tuples, or None."""
    if not isinstance(text, str):
        return None
    match = re.fullmatch(r"\s*v?(\d+(?:\.\d+)*)(?:[-+].*)?\s*", text)
    if not match:
        return None
    parts = tuple(int(part) for part in match.group(1).split("."))
    return parts + (0,) * (3 - len(parts)) if len(parts) < 3 else parts


def is_newer(latest, current=VERSION) -> bool:
    newer, mine = parse_version(latest), parse_version(current)
    return bool(newer and mine and newer > mine)


def check_update(fetch=None, current=VERSION) -> dict:
    """Look at the VERSION file on GitHub.  Only look -- never install."""
    if fetch is None:
        def fetch():
            request = urllib.request.Request(
                VERSION_URL,
                headers={"User-Agent": f"techseba-bridge-app/{VERSION}"})
            with urllib.request.urlopen(request, timeout=8) as answer:
                return answer.read(1024).decode("utf-8", "replace")
    try:
        latest = (fetch() or "").strip().splitlines()[0].strip()
    except Exception as error:      # no internet, 404, DNS, timeout...
        return {"ok": False, "latest": None, "newer": False,
                "current": current, "error": str(error)}
    if parse_version(latest) is None:
        return {"ok": False, "latest": None, "newer": False,
                "current": current, "error": "unreadable VERSION file"}
    return {"ok": True, "latest": latest.lstrip("vV"),
            "newer": is_newer(latest, current), "current": current,
            "error": None}


def format_time(value, lang: str = "bn") -> str:
    """An ISO time or epoch as '20 Dec 2026, 8:15 PM'; '' if unreadable.

    Latin digits and a short month on purpose: these sit next to IP
    addresses and codes that people copy, and they read the same in both
    languages.
    """
    moment = None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            moment = datetime.fromtimestamp(value)
        except (OverflowError, OSError, ValueError):
            return ""
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            return ""
        if moment.tzinfo is not None:
            moment = moment.astimezone().replace(tzinfo=None)
    if moment is None:
        return ""
    return moment.strftime("%d %b %Y, %I:%M %p").lstrip("0")


def format_countdown(seconds) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def pairing_share_text(lang: str, device: str, address: str,
                       code: str) -> str:
    """The one block of text the owner sends their assistant."""
    return (f"Techseba Bridge\n"
            f"{t(lang, 'share_pc')}: {device}\n"
            f"{t(lang, 'share_address')}: {address}\n"
            f"{t(lang, 'share_code')}: {code}")


def read_audit(state_dir: Path, limit: int = 120) -> list:
    """The newest audit entries first; broken lines are skipped, not fatal."""
    path = Path(state_dir) / "audit.jsonl"
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return []
    entries = []
    for line in reversed(lines):
        if len(entries) >= limit:
            break
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


# The only audit fields the window will ever put on screen, per action.
# Typed text and tokens are not in the log in the first place; this list
# is the second lock, so a future field cannot leak by being new.
_AUDIT_DETAIL_FIELDS = {
    "pair": ("client_name",),
    "keyboard.type": ("characters",),
    "keyboard.key": ("key",),
    "open": ("target",),
    "files": ("path",),
    "files.download": ("path",),
    "files.upload": ("path",),
    "command": ("command",),
}


def humanize_audit(entry: dict, lang: str = "bn") -> dict:
    """One audit line as {'when': ..., 'text': ...} in the owner's words."""
    entry = entry if isinstance(entry, dict) else {}
    action = entry.get("action")
    action = action if isinstance(action, str) else ""
    words = AUDIT_WORDS.get(lang) or AUDIT_WORDS["bn"]

    detail = ""
    for field in _AUDIT_DETAIL_FIELDS.get(action, ()):
        value = entry.get(field)
        if field == "characters" and isinstance(value, int):
            detail = (f" ({value} অক্ষর)" if lang == "bn"
                      else f" ({value} characters)")
        elif isinstance(value, str) and value.strip():
            shown = " ".join(value.split())
            if len(shown) > 120:
                shown = shown[:117] + "…"
            detail = f": {shown}"
        if detail:
            break

    if action == "control.set_permission":
        # The switch name comes from our own fixed list, or not at all.
        name = entry.get("permission")
        if name in PERMISSIONS and isinstance(entry.get("enabled"), bool):
            detail = (f": {t(lang, f'perm_{name}')} — "
                      f"{t(lang, 'on' if entry['enabled'] else 'off')}")
    if action in words:
        text = words[action].format(detail=detail)
    else:
        # A control action from a newer agent, say.  The action *name*
        # is safe to show (letters, dots, dashes); its fields are not.
        safe = re.sub(r"[^A-Za-z0-9._-]", "", action)[:60] or "?"
        text = t(lang, "audit_unknown", action=safe)

    outcome = entry.get("outcome")
    if isinstance(outcome, str) and outcome not in ("ok", ""):
        if outcome == "timeout":
            text += f" — {t(lang, 'audit_timeout')}"
        else:
            # "error 403: ..." -> the number only.  The message can carry
            # a window title or a path; the owner needs "it did not work".
            match = re.search(r"\b(\d{3})\b", outcome)
            text += f" — {t(lang, 'audit_failed')}" \
                    + (f" ({match.group(1)})" if match else "")
    return {"when": format_time(entry.get("time"), lang), "text": text}


def load_app_prefs(state_dir: Path) -> dict:
    return read_json(Path(state_dir) / "app.json")


def save_app_prefs(state_dir: Path, **changes) -> dict:
    prefs = load_app_prefs(state_dir)
    prefs.update(changes)
    atomic_write_json(Path(state_dir) / "app.json", prefs)
    return prefs


def preferred_language(state_dir: Path, override=None) -> str:
    if override in STRINGS:
        return override
    saved = load_app_prefs(state_dir).get("lang")
    return saved if saved in STRINGS else "bn"


# --------------------------------------------------------------------------
# Autostart: a real, visible entry the owner can find and delete
# --------------------------------------------------------------------------

def linux_autostart_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".config" / "autostart" / \
        "techseba-bridge.desktop"


def windows_startup_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / \
        "Startup"


def _desktop_quote(value: str) -> str:
    """Quote one Exec argument the freedesktop way."""
    if re.fullmatch(r"[A-Za-z0-9_@%+=:,./-]+", value):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"') \
                   .replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def desktop_file_content(command: list) -> str:
    exec_line = " ".join(_desktop_quote(str(part)) for part in command)
    return ("[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Techseba Bridge\n"
            "Comment=লগইন করলে নিজে শুরু হয়, কারণ মালিক চেয়েছেন / "
            "Starts at login because the owner asked for it\n"
            f"Exec={exec_line}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
            "Categories=Utility;\n")


def windows_cmd_content(command: list) -> str:
    """Fallback when a shortcut cannot be made: pythonw, so no black box
    stays open (the .cmd itself may flash for a moment at login)."""
    quoted = " ".join(f'"{part}"' if re.search(r'[\s&()^%]', str(part))
                      else str(part) for part in command)
    return ("@echo off\r\n"
            "rem Techseba Bridge - starts at login because the owner "
            "asked for it.\r\n"
            "rem Delete this file, or use the switch in the Bridge "
            "window, to stop that.\r\n"
            f'start "" {quoted}\r\n')


def windows_shortcut_script(shortcut: Path, command: list,
                            working_dir: Path) -> str:
    """PowerShell that makes one ordinary .lnk -- stdlib has no COM, and a
    shortcut is what a Windows owner expects to find in Startup."""
    def quote(value):
        return "'" + str(value).replace("'", "''") + "'"

    arguments = " ".join(f'"{part}"' if re.search(r"\s", str(part))
                         else str(part) for part in command[1:])
    return (
        "$shell = New-Object -ComObject WScript.Shell\n"
        f"$link = $shell.CreateShortcut({quote(shortcut)})\n"
        f"$link.TargetPath = {quote(command[0])}\n"
        f"$link.Arguments = {quote(arguments)}\n"
        f"$link.WorkingDirectory = {quote(working_dir)}\n"
        "$link.Description = 'Techseba Bridge, started with Windows "
        "because the owner asked for it'\n"
        "$link.Save()\n")


def pythonw_executable(executable: str | None = None) -> str:
    """pythonw.exe next to this Python, so Windows shows no console."""
    executable = executable or sys.executable
    candidate = Path(executable).with_name("pythonw.exe")
    return str(candidate) if candidate.exists() else executable


# --------------------------------------------------------------------------
# The controller: state, the local control channel, starting and stopping
# --------------------------------------------------------------------------

class ControlError(Exception):
    """The agent answered, and the answer was no."""


class ControlTimeout(ControlError):
    """The agent did not answer the control file in time."""


def agent_supports_quiet_banner(script) -> bool:
    """Does this agent file know ``--quiet-banner``?

    The window starts the agent with its output in agent.log, and an
    unpaired agent's banner carries a live pairing code -- a code in a
    log file is a key left lying around, so the flag matters.  But an
    older agent that never heard of it would die on the unknown flag
    before listening at all, which is worse.  So the file itself is
    asked, by reading it: no version guessing, no running it to see.
    Unreadable means no -- the safe answer for starting, if not for
    the log.
    """
    try:
        return "--quiet-banner" in Path(script).read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return False


class BridgeController:
    """Everything the window does, with no window in it.

    The outside world (health checks, Tailscale, subprocesses, sleeping)
    arrives as arguments so tests can hand in fakes and still exercise
    the real decisions.
    """

    def __init__(self, state_dir: Path, install_dir: Path,
                 port_override=None, script_path: Path | None = None,
                 health_fn=fetch_health, tailscale_fn=find_tailscale_ip,
                 popen_fn=subprocess.Popen, run_fn=subprocess.run,
                 platform: str | None = None, sleep=time.sleep,
                 now=time.time):
        self.state_dir = Path(state_dir)
        self.install_dir = Path(install_dir)
        self.port_override = port_override
        self.script_path = Path(script_path or __file__).resolve()
        self.health_fn = health_fn
        self.tailscale_fn = tailscale_fn
        self.popen_fn = popen_fn
        self.run_fn = run_fn
        self.platform = platform or sys.platform
        self.sleep = sleep
        self.now = now
        # One request file, so one request at a time -- a background
        # status check must never overwrite the owner's pairing request.
        self._control_lock = threading.Lock()

    # -- files -----------------------------------------------------------

    @property
    def config(self) -> dict:
        return read_json(self.state_dir / "config.json")

    @property
    def paused(self) -> bool:
        return (self.state_dir / "PAUSED").exists()

    def chosen_port(self) -> int:
        return resolve_port(self.port_override,
                            read_json(self.install_dir / "install.json"),
                            self.config)

    def agent_script(self) -> Path | None:
        """Installed: next to this window.  In the repo: ../agent/."""
        for candidate in (self.install_dir / "techseba_bridge_agent.py",
                          self.install_dir / "agent" /
                          "techseba_bridge_agent.py",
                          self.install_dir.parent / "agent" /
                          "techseba_bridge_agent.py"):
            if candidate.is_file():
                return candidate
        return None

    # -- state -----------------------------------------------------------

    def snapshot(self, with_control: bool = True) -> dict:
        """The honest state of the bridge, proved rather than assumed.

        runtime.json says where an agent *was*; /health says whether our
        bridge is there now.  A stale runtime file therefore reads as
        "off", another program on the port reads as exactly that, and an
        older agent with no runtime file still reads as running.
        """
        config = self.config
        install = read_json(self.install_dir / "install.json")
        runtime = read_json(self.state_dir / "runtime.json")
        state = read_json(self.state_dir / "state.json")
        port = resolve_port(self.port_override, install, config)
        tailscale_ip = self.tailscale_fn()

        endpoints = []
        runtime_host = runtime.get("host")
        runtime_port = _valid_port(runtime.get("port"))
        if isinstance(runtime_host, str) and runtime_host and runtime_port:
            endpoints.append((runtime_host, runtime_port))
        if tailscale_ip and (tailscale_ip, port) not in endpoints:
            endpoints.append((tailscale_ip, port))

        health, health_kind, host, live_port = None, None, None, port
        other = None
        for candidate_host, candidate_port in endpoints:
            kind, data = self.health_fn(candidate_host, candidate_port)
            if kind == "ok":
                health, health_kind = data, kind
                host, live_port = candidate_host, candidate_port
                break
            if kind == "other" and other is None:
                other = (candidate_host, candidate_port)
            health_kind = health_kind or kind
        running = health is not None
        legacy = running and not (runtime_host and runtime_port)

        if running:
            state_name = "paused" if self.paused else "running"
        elif other is not None:
            state_name = "port_busy"
            host, live_port = other
        elif not endpoints:
            state_name = "no_tailscale"
        elif health_kind in ("timeout", "error"):
            state_name = "unknown"
        elif not tailscale_ip and not running:
            # A runtime file we could not reach, and no Tailscale now:
            # the useful truth is that Tailscale is gone.
            state_name = "no_tailscale"
        else:
            state_name = "stopped"
        if host is None:
            host = tailscale_ip

        # state.json holds the token hash.  Only its *presence* and the
        # two display fields ever leave this function.
        snap = {
            "state": state_name,
            "running": running,
            "legacy": legacy,
            "paused": self.paused,
            "host": host,
            "port": live_port,
            "address": f"{host}:{live_port}" if host else None,
            "tailscale_ip": tailscale_ip,
            "agent_version": (health or {}).get("version")
                             or (runtime.get("version") if running else None),
            "app_version": VERSION,
            "paired": bool(state.get("token_sha256")),
            "client_name": clean_name(state.get("client_name"), 100),
            "paired_at": state.get("paired_at"),
            "pairing_open": bool((health or {}).get("pairing_open")),
            "pairing_expires_at": None,
            "permissions": permissions_from_config(config),
            "commands_enabled": permissions_from_config(config)["commands"],
            "config": config,
            "device_name": clean_name(config.get("device_name"))
                           or socket.gethostname(),
            "assistant_name": clean_name(config.get("assistant_name")),
            "started_at": runtime.get("started_at") if running else None,
            "pid": runtime.get("pid") if running else None,
            "control_ok": False,
            "health_kind": health_kind,
            "runtime_stale": bool(runtime) and not running,
        }
        if health is not None and isinstance(health.get("paired"), bool):
            snap["paired"] = health["paired"]

        if running and not legacy and with_control:
            try:
                data = self.control("status", timeout=2.0)
            except ControlError:
                data = None
            if isinstance(data, dict):
                snap["control_ok"] = True
                self._merge_status(snap, data)
        audit = read_audit(self.state_dir, limit=1)
        snap["last_activity"] = audit[0] if audit else None
        return snap

    @staticmethod
    def _merge_status(snap: dict, data: dict) -> None:
        """The running agent knows itself best; take its word, carefully."""
        for key in ("pid", "paired_at", "pairing_expires_at", "started_at"):
            if data.get(key) is not None:
                snap[key] = data[key]
        if isinstance(data.get("version"), str):
            snap["agent_version"] = data["version"]
        for key in ("paired", "pairing_open", "paused", "commands_enabled"):
            if isinstance(data.get(key), bool):
                snap[key] = data[key]
        if isinstance(data.get("client_name"), str):
            snap["client_name"] = clean_name(data["client_name"], 100)
        if isinstance(data.get("device_name"), str) and data["device_name"]:
            snap["device_name"] = clean_name(data["device_name"])
        if "assistant_name" in data:
            snap["assistant_name"] = clean_name(data.get("assistant_name"))
        permissions = data.get("permissions")
        if isinstance(permissions, dict):
            for name in PERMISSIONS:
                if isinstance(permissions.get(name), bool):
                    snap["permissions"][name] = permissions[name]
        host, port = data.get("host"), _valid_port(data.get("port"))
        if isinstance(host, str) and host and port:
            snap["host"], snap["port"] = host, port
            snap["address"] = f"{host}:{port}"
        if snap["running"]:
            snap["state"] = "paused" if snap["paused"] else "running"

    # -- the local control channel ---------------------------------------

    def control(self, action: str, args: dict | None = None,
                timeout: float = 6.0) -> dict:
        """One request file, one result file, matched by id.

        On timeout our own request is removed again: a leftover
        "shutdown" must never be waiting for the next agent that starts.
        """
        if action not in CONTROL_ACTIONS:
            raise ValueError(f"unknown control action {action!r}")
        request_id = uuid.uuid4().hex
        request_path = self.state_dir / "control-request.json"
        result_path = self.state_dir / "control-result.json"
        with self._control_lock:
            atomic_write_json(request_path, {"id": request_id,
                                             "action": action,
                                             "args": args or {}})
            deadline = self.now() + timeout
            while True:
                result = read_json(result_path)
                if result.get("id") == request_id:
                    if result.get("ok"):
                        data = result.get("data")
                        return data if isinstance(data, dict) else {}
                    raise ControlError(str(result.get("error") or action))
                if self.now() >= deadline:
                    if read_json(request_path).get("id") == request_id:
                        request_path.unlink(missing_ok=True)
                    raise ControlTimeout(action)
                self.sleep(0.05)

    def clear_stale_control(self) -> None:
        for name in ("control-request.json", "control-result.json"):
            try:
                (self.state_dir / name).unlink(missing_ok=True)
            except OSError:
                pass

    # -- starting and stopping -------------------------------------------

    def agent_command(self, script: Path, port: int) -> list:
        python = pythonw_executable() if self.platform == "win32" \
            else sys.executable
        command = [python, str(script), "--port", str(port)]
        if agent_supports_quiet_banner(script):
            # This run's output is agent.log, and the banner of an
            # unpaired agent carries a live pairing code.  Codes reach
            # the owner through the window, never through a log file.
            command.append("--quiet-banner")
        if self.platform == "win32":
            # The legacy Windows console mangles Bengali; the log file
            # keeps the real text either way.
            command.append("--plain-console")
        if self.state_dir != default_state_dir(self.platform):
            command += ["--state-dir", str(self.state_dir)]
        return command

    def start_agent(self, timeout: float = 15.0) -> dict:
        """Start the agent with no terminal, then *prove* it is running.

        Success means /health answered as techseba-bridge.  Failure
        carries the reason in a form the window can say in plain words,
        plus the agent's own last log lines.
        """
        before = self.snapshot(with_control=False)
        if before["running"]:
            return {"ok": True, "already": True, "legacy": before["legacy"],
                    "address": before["address"]}
        if before["state"] == "port_busy":
            return {"ok": False, "reason": "port_busy",
                    "port": before["port"], "detail": ""}
        script = self.agent_script()
        if script is None:
            return {"ok": False, "reason": "agent_missing",
                    "port": before["port"], "detail": ""}
        port = self.chosen_port()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.clear_stale_control()      # nothing stale greets a new agent
        log_path = self.state_dir / "agent.log"
        log_before = log_path.stat().st_size if log_path.exists() else 0
        options = {"stdin": subprocess.DEVNULL,
                   "cwd": str(script.parent), "close_fds": True}
        if self.platform == "win32":
            options["creationflags"] = CREATE_NO_WINDOW
        else:
            options["start_new_session"] = True
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(f"\n--- Techseba Bridge window starting the agent, "
                      f"{datetime.now().isoformat(timespec='seconds')} ---\n")
            log.flush()
            process = self.popen_fn(self.agent_command(script, port),
                                    stdout=log, stderr=subprocess.STDOUT,
                                    **options)

        deadline = self.now() + timeout
        while True:
            snap = self.snapshot(with_control=False)
            if snap["running"]:
                # A new agent writes runtime.json; give it a breath
                # before calling this an older agent.
                for _ in range(10):
                    if not snap["legacy"]:
                        break
                    self.sleep(0.1)
                    snap = self.snapshot(with_control=False)
                    if not snap["running"]:
                        break
                if snap["running"]:
                    return {"ok": True, "already": False,
                            "legacy": snap["legacy"],
                            "address": snap["address"]}
            exit_code = process.poll()
            if exit_code is not None:
                self.sleep(0.2)         # let the last log lines land
                detail = self._log_tail(log_path, since=log_before)
                return {"ok": False, "port": port, "detail": detail,
                        "exit_code": exit_code,
                        "reason": classify_start_failure(exit_code, detail)}
            if self.now() >= deadline:
                # Still not answering.  We do not kill it and we do not
                # claim it: the window keeps checking, the log has words.
                return {"ok": False, "reason": "start_timeout", "port": port,
                        "detail": self._log_tail(log_path, since=log_before)}
            self.sleep(0.25)

    @staticmethod
    def _log_tail(path: Path, since: int = 0, lines: int = 8) -> str:
        try:
            with open(path, "rb") as handle:
                handle.seek(min(since, path.stat().st_size))
                text = handle.read(65536).decode("utf-8", "replace")
        except OSError:
            return ""
        useful = [line.rstrip() for line in text.splitlines()
                  if line.strip() and not line.startswith("--- Techseba")]
        return "\n".join(useful[-lines:])

    def stop_agent(self, snap: dict, timeout: float = 8.0) -> dict:
        if not snap.get("running"):
            return {"ok": True, "already": True}
        if snap.get("legacy"):
            return {"ok": False, "reason": "legacy"}
        try:
            self.control("shutdown", timeout=6.0)
        except ControlTimeout:
            return {"ok": False, "reason": "control_timeout"}
        except ControlError as error:
            return {"ok": False, "reason": "generic", "detail": str(error)}
        deadline = self.now() + timeout
        while self.now() < deadline:
            if not self.snapshot(with_control=False)["running"]:
                return {"ok": True}
            self.sleep(0.25)
        return {"ok": False, "reason": "control_timeout"}

    def set_paused(self, paused: bool) -> None:
        """The PAUSED file itself -- works with every agent version."""
        path = self.state_dir / "PAUSED"
        if paused:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            path.write_text("Paused from the Techseba Bridge window. "
                            "Delete this file, or press Resume, to "
                            "continue.\n", encoding="utf-8")
        else:
            path.unlink(missing_ok=True)

    # -- pairing, permissions, names -------------------------------------

    def _live_control(self, snap: dict, action: str, args=None) -> dict:
        if not snap.get("running"):
            return {"ok": False, "reason": "not_running"}
        if snap.get("legacy"):
            return {"ok": False, "reason": "legacy"}
        try:
            return {"ok": True, "data": self.control(action, args)}
        except ControlTimeout:
            return {"ok": False, "reason": "control_timeout"}
        except ControlError as error:
            return {"ok": False, "reason": "generic", "detail": str(error)}

    def open_pairing(self, snap: dict) -> dict:
        result = self._live_control(snap, "open_pairing")
        if result["ok"]:
            data = result["data"]
            code = data.get("code")
            if not isinstance(code, str) or not code.strip():
                # No code, no success story.  Ever.
                return {"ok": False, "reason": "generic",
                        "detail": "the agent opened pairing but sent no code"}
            result.update(code=code.strip(),
                          pairing_expires_at=data.get("pairing_expires_at"))
        return result

    def close_pairing(self, snap: dict) -> dict:
        return self._live_control(snap, "close_pairing")

    def revoke(self, snap: dict) -> dict:
        if snap.get("running"):
            return self._live_control(snap, "revoke")
        # Stopped: removing the token hash from state.json *is* the
        # revocation -- there is no agent to ask, and the owner should
        # not have to start the bridge just to lock it.
        path = self.state_dir / "state.json"
        state = read_json(path)
        for key in ("token_sha256", "client_name", "paired_at"):
            state.pop(key, None)
        if path.exists() or state:
            atomic_write_json(path, state)
        return {"ok": True, "offline": True}

    def set_permission(self, snap: dict, name: str, enabled: bool) -> dict:
        if name not in PERMISSIONS:
            raise ValueError(f"unknown permission {name!r}")
        if snap.get("running"):
            result = self._live_control(
                snap, "set_permission",
                {"name": name, "enabled": bool(enabled)})
            result["live"] = bool(result["ok"])
            return result
        update_config(self.state_dir,
                      {CONFIG_PERMISSION_KEYS[name]: bool(enabled)})
        return {"ok": True, "live": False}

    def save_settings(self, snap: dict, device_name: str,
                      assistant_name: str) -> dict:
        device = clean_name(device_name)
        assistant = clean_name(assistant_name)
        if not device:
            return {"ok": False, "reason": "device_name_empty"}
        if snap.get("running") and not snap.get("legacy"):
            result = self._live_control(
                snap, "set_settings",
                {"device_name": device, "assistant_name": assistant})
            result["live"] = bool(result["ok"])
            return result
        if snap.get("running"):         # older agent: say so, change nothing
            return {"ok": False, "reason": "legacy"}
        changes = {"device_name": device}
        remove = ()
        if assistant:
            changes["assistant_name"] = assistant
        else:
            remove = ("assistant_name",)
        update_config(self.state_dir, changes, remove=remove)
        return {"ok": True, "live": False}

    # -- autostart ---------------------------------------------------------

    def autostart_command(self) -> list:
        if self.platform == "win32":
            python = pythonw_executable()
        else:
            python = shutil.which("python3") or sys.executable
        command = [python, str(self.script_path), "--start"]
        if self.state_dir != default_state_dir(self.platform):
            command += ["--state-dir", str(self.state_dir)]
        if self.install_dir != self.script_path.parent:
            command += ["--install-dir", str(self.install_dir)]
        if self.port_override:
            command += ["--port", str(self.port_override)]
        return command

    def autostart_paths(self) -> list:
        if self.platform == "win32":
            folder = windows_startup_dir()
            return [folder / "Techseba Bridge.lnk",
                    folder / "Techseba Bridge.cmd"]
        return [linux_autostart_path()]

    def autostart_enabled(self) -> bool:
        return any(path.exists() for path in self.autostart_paths())

    def set_autostart(self, enabled: bool) -> dict:
        paths = self.autostart_paths()
        if not enabled:
            for path in paths:
                path.unlink(missing_ok=True)
            return {"ok": True}
        command = self.autostart_command()
        paths[0].parent.mkdir(parents=True, exist_ok=True)
        if self.platform != "win32":
            paths[0].write_text(desktop_file_content(command),
                                encoding="utf-8")
            paths[0].chmod(0o644)
            return {"ok": True, "path": str(paths[0])}
        # Windows: an ordinary Startup shortcut if PowerShell will make
        # one (no console flash at login), else a plain .cmd with pythonw.
        script = windows_shortcut_script(paths[0], command,
                                         self.script_path.parent)
        try:
            result = self.run_fn(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-Command", script],
                capture_output=True, text=True, timeout=30,
                creationflags=CREATE_NO_WINDOW)
            made = result.returncode == 0 and paths[0].exists()
        except (OSError, subprocess.TimeoutExpired):
            made = False
        if made:
            paths[1].unlink(missing_ok=True)
            return {"ok": True, "path": str(paths[0])}
        paths[1].write_text(windows_cmd_content(command), encoding="utf-8",
                            newline="")
        return {"ok": True, "path": str(paths[1])}

    # -- uninstall ---------------------------------------------------------

    def uninstaller(self) -> Path | None:
        names = ("Uninstall.ps1", "Uninstall.bat") \
            if self.platform == "win32" else ("uninstall-ubuntu.sh",)
        for folder in (self.install_dir, self.install_dir / "installer"):
            for name in names:
                if (folder / name).is_file():
                    return folder / name
        return None

    def uninstaller_names(self) -> str:
        return "Uninstall.ps1 / Uninstall.bat" if self.platform == "win32" \
            else "uninstall-ubuntu.sh"

    def uninstall_command(self, path: Path, which=shutil.which):
        """A *visible* way to run the uninstaller, or None if there is none.

        Removing software is exactly the moment the owner should see
        every line of what happens.
        """
        if self.platform == "win32":
            if path.suffix.lower() == ".ps1":
                return ["powershell", "-NoExit", "-ExecutionPolicy",
                        "Bypass", "-File", str(path)]
            return ["cmd", "/c", "start", "", str(path)]
        for terminal, flag in (("x-terminal-emulator", "-e"),
                               ("gnome-terminal", "--"),
                               ("konsole", "-e"),
                               ("xfce4-terminal", "-e"),
                               ("xterm", "-e")):
            found = which(terminal)
            if found:
                return [found, flag, "bash", str(path)]
        return None

    def launch_uninstaller(self) -> dict:
        path = self.uninstaller()
        if path is None:
            return {"ok": False, "reason": "missing"}
        command = self.uninstall_command(path)
        if command is None:
            return {"ok": False, "reason": "no_terminal", "path": str(path)}
        options = {} if self.platform == "win32" \
            else {"start_new_session": True}
        self.popen_fn(command, cwd=str(path.parent), **options)
        return {"ok": True, "path": str(path)}


def classify_start_failure(exit_code, log_text: str) -> str:
    """The agent's exit and its own words, as one plain reason."""
    if exit_code == 3:
        return "port_busy"
    text = (log_text or "").lower()
    if "tailscale" in text and ("could not find" in text
                                or "no tailscale" in text
                                or "not found" in text
                                or "stopping" in text):
        return "no_tailscale"
    if "address already in use" in text or "port" in text and "taken" in text:
        return "port_busy"
    return "agent_exited"


# --------------------------------------------------------------------------
# The window.  Tkinter, one window, the installer's emerald, big buttons.
# --------------------------------------------------------------------------

EMERALD = "#047857"     # Techseba emerald, same as installer/setup-form.py
DARK = "#064e3b"
TINT = "#ecfdf5"
BORDER = "#a7f3d0"
PAPER = "#f7faf8"
CARD = "#ffffff"
INK = "#111827"
MUTED = "#5a6460"
ERROR = "#b91c1c"
ERROR_BG = "#fef2f2"
AMBER = "#b45309"
AMBER_BG = "#fffbeb"
GREY = "#6b7280"
GREY_BG = "#f3f4f6"
LINE = "#e2e8e4"

STATE_COLOURS = {
    "running": (EMERALD, TINT),
    "paused": (AMBER, AMBER_BG),
    "stopped": (GREY, GREY_BG),
    "no_tailscale": (ERROR, ERROR_BG),
    "port_busy": (ERROR, ERROR_BG),
    "unknown": (AMBER, AMBER_BG),
}

BENGALI_FONTS = ("Noto Sans Bengali", "Hind Siliguri", "Noto Serif Bengali",
                 "Nirmala UI", "SolaimanLipi", "Kalpurush")


def choose_font_family(lang: str, families=None) -> str:
    """A real Bengali font when the PC has one; the default otherwise."""
    if lang != "bn":
        return "TkDefaultFont"
    available = set(families or ())
    for family in BENGALI_FONTS:
        if family in available:
            return family
    return "TkDefaultFont"


def copy_to_clipboard(root, text: str) -> None:
    """Copy so it survives this window closing (Tk's own may not)."""
    tools = []
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        tools.append(["wl-copy"])
    if shutil.which("xclip"):
        tools.append(["xclip", "-selection", "clipboard"])
    for tool in tools:
        try:
            subprocess.run(tool, input=text.encode(), check=True, timeout=5)
            return
        except Exception:
            continue
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update()


class BridgeApp:
    def __init__(self, controller: BridgeController, lang: str = "bn",
                 auto_start: bool = False):
        self.controller = controller
        self.lang = lang if lang in STRINGS else "bn"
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
        self._queue = queue.Queue()
        self.w = {}
        self.canvases = {}

        self.root = tk.Tk()
        self.root.title(t(self.lang, "window_title"))
        self.root.configure(bg=PAPER)
        # Fits a 1024x700 screen with its title bar and taskbar; every
        # page scrolls, so smaller is fine too.
        self.root.geometry("960x640")
        self.root.minsize(820, 540)
        self.device_var = tk.StringVar()
        self.assistant_var = tk.StringVar()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._build()
        self.root.after(150, self._drain_queue)
        self.root.after(200, self._refresh_loop)
        self.root.after(1000, self._tick)
        if auto_start:
            # The window opens first, then the agent starts in front of
            # the owner -- never a silent wait before anything appears.
            self.root.after(500, self.action_start)

    # -- small helpers -----------------------------------------------------

    def s(self, key, **values):
        if "assistant" not in values and "{assistant}" in \
                (STRINGS[self.lang].get(key) or ""):
            values["assistant"] = assistant_display(
                (self.snap or {}).get("config")
                or self.controller.config, self.lang)
        return t(self.lang, key, **values)

    def font(self, size, bold=False):
        return (self.family, size, "bold" if bold else "normal")

    def label(self, parent, text="", size=11, bold=False, colour=INK,
              wrap=640, justify="left", **pack):
        widget = tk.Label(parent, text=text, bg=parent.cget("bg"),
                          fg=colour, font=self.font(size, bold),
                          wraplength=wrap, justify=justify, anchor="w")
        widget.pack(fill="x", **pack)
        return widget

    def button(self, parent, text, command, style="secondary", size=12,
               **pack):
        styles = {
            "primary": dict(bg=EMERALD, fg="white", activebackground=DARK,
                            activeforeground="white", relief="flat",
                            borderwidth=0),
            "secondary": dict(bg=CARD, fg=INK, activebackground=TINT,
                              relief="solid", borderwidth=1),
            "danger": dict(bg=CARD, fg=ERROR, activebackground=ERROR_BG,
                           relief="solid", borderwidth=1),
            "danger_solid": dict(bg=ERROR, fg="white",
                                 activebackground="#7f1d1d",
                                 activeforeground="white", relief="flat",
                                 borderwidth=0),
        }
        widget = tk.Button(parent, text=text, command=command,
                           font=self.font(size, bold=style in
                                          ("primary", "danger_solid")),
                           padx=18, pady=11, cursor="hand2",
                           **styles[style])
        if pack.pop("pack", True):
            widget.pack(**pack)
        return widget

    def card(self, parent, bg=CARD, border=LINE, **pack):
        frame = tk.Frame(parent, bg=bg, highlightbackground=border,
                         highlightthickness=1)
        frame.pack(fill="x", padx=28, pady=(8, 8), **pack)
        inner = tk.Frame(frame, bg=bg)
        inner.pack(fill="both", expand=True, padx=20, pady=16)
        return frame, inner

    def switch(self, parent, command):
        widget = tk.Button(parent, text="", command=command,
                           font=self.font(11, bold=True), width=12,
                           padx=10, pady=8, relief="flat", borderwidth=0,
                           cursor="hand2")
        return widget

    def paint_switch(self, widget, enabled: bool):
        if enabled:
            widget.configure(text=f"●  {self.s('on')}", bg=EMERALD,
                             fg="white", activebackground=DARK,
                             activeforeground="white")
        else:
            widget.configure(text=f"○  {self.s('off')}", bg="#e5e7eb",
                             fg=GREY, activebackground="#d1d5db",
                             activeforeground=INK)

    # -- building ------------------------------------------------------------

    def _build(self):
        self.family = choose_font_family(
            self.lang, tkfont.families(self.root) if tkfont else ())
        self.w, self.canvases = {}, {}

        band = tk.Frame(self.root, bg=DARK)
        band.pack(fill="x")
        top = tk.Frame(band, bg=DARK)
        top.pack(fill="x", padx=28, pady=(18, 0))
        tk.Label(top, text="Techseba Bridge", bg=DARK, fg="white",
                 font=self.font(22, bold=True)).pack(side="left")
        tk.Button(top, text=self.s("other_language"),
                  command=lambda: self.set_language(
                      "en" if self.lang == "bn" else "bn"),
                  bg=DARK, fg="#a7f3d0", activebackground=EMERALD,
                  activeforeground="white", relief="solid", borderwidth=1,
                  font=self.font(11, bold=True), padx=14, pady=6,
                  cursor="hand2").pack(side="right")
        tk.Label(band, text=self.s("tagline"), bg=DARK, fg="#d1fae5",
                 font=self.font(11), anchor="w"
                 ).pack(fill="x", padx=28, pady=(3, 18))

        body = tk.Frame(self.root, bg=PAPER)
        body.pack(fill="both", expand=True)

        sidebar = tk.Frame(body, bg=TINT, width=190)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        self.nav_buttons = {}
        for page in ("status", "permissions", "log", "settings"):
            button = tk.Button(
                sidebar, text=self.s(f"nav_{page}"),
                command=lambda p=page: self.show_page(p),
                font=self.font(13), anchor="w", padx=22, pady=14,
                relief="flat", borderwidth=0, cursor="hand2",
                bg=TINT, fg=DARK, activebackground=BORDER)
            button.pack(fill="x", pady=(6 if page == "status" else 0, 0))
            self.nav_buttons[page] = button
        tk.Label(sidebar, text=self.s("footer", version=VERSION), bg=TINT,
                 fg=MUTED, font=self.font(8), wraplength=160,
                 justify="left").pack(side="bottom", padx=18, pady=16,
                                      anchor="w")

        content = tk.Frame(body, bg=PAPER)
        content.pack(side="left", fill="both", expand=True)
        self.w["banner"] = tk.Label(content, text="", font=self.font(11, True),
                                    wraplength=660, justify="left",
                                    anchor="w", padx=16, pady=12)
        self.pages = {}
        for page, builder in (("status", self._build_status),
                              ("permissions", self._build_permissions),
                              ("log", self._build_log),
                              ("settings", self._build_settings)):
            holder = tk.Frame(content, bg=PAPER)
            self.pages[page] = holder
            builder(self._scrollable(holder, page))

        self.root.bind_all("<MouseWheel>", self._on_wheel)
        self.root.bind_all("<Button-4>", self._on_wheel)
        self.root.bind_all("<Button-5>", self._on_wheel)
        self.show_page(self.page)
        self._paint_banner()
        if self.snap:
            self._apply_snapshot()
        self._paint_pairing()
        self._paint_update()

    def _scrollable(self, holder, page):
        canvas = tk.Canvas(holder, bg=PAPER, highlightthickness=0)
        scrollbar = ttk.Scrollbar(holder, orient="vertical",
                                  command=canvas.yview)
        frame = tk.Frame(canvas, bg=PAPER)
        frame.bind("<Configure>", lambda _e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        window = canvas.create_window((0, 0), window=frame, anchor="nw")
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(window, width=e.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.canvases[page] = canvas
        return frame

    def _on_wheel(self, event):
        if isinstance(event.widget, tk.Text):
            return                      # the log scrolls itself
        canvas = self.canvases.get(self.page)
        if canvas is None:
            return
        steps = -1 if getattr(event, "num", 0) == 4 else \
            1 if getattr(event, "num", 0) == 5 else \
            -1 if event.delta > 0 else 1
        canvas.yview_scroll(steps * 3, "units")

    def show_page(self, page):
        self.page = page
        for name, holder in self.pages.items():
            if name == page:
                holder.pack(fill="both", expand=True)
            else:
                holder.pack_forget()
        for name, button in self.nav_buttons.items():
            here = name == page
            button.configure(bg="white" if here else TINT,
                             fg=DARK if here else MUTED,
                             font=self.font(13, bold=here))
        if page == "log":
            self._refresh_log(force=True)

    def set_language(self, lang):
        if lang == self.lang or lang not in STRINGS:
            return
        self.lang = lang
        try:
            save_app_prefs(self.controller.state_dir, lang=lang)
        except OSError:
            pass                        # the window still changes language
        for child in self.root.winfo_children():
            child.destroy()
        self.audit_signature = None
        self._build()

    # -- pages ---------------------------------------------------------------

    def _build_status(self, frame):
        _outer, card = self.card(frame)
        card.master.pack_configure(pady=(22, 8))
        self.w["state_card"] = card
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x")
        self.w["state_row"] = row
        self.w["state_dot"] = tk.Label(row, text="●", bg=CARD, fg=GREY,
                                       font=self.font(26))
        self.w["state_dot"].pack(side="left", padx=(0, 12))
        self.w["state_title"] = tk.Label(row, text="…", bg=CARD, fg=INK,
                                         font=self.font(24, bold=True))
        self.w["state_title"].pack(side="left")
        self.w["state_what"] = self.label(card, size=11, colour=MUTED,
                                          pady=(8, 0))
        self.w["legacy_note"] = self.label(card, size=10, colour=AMBER,
                                           pady=(8, 0))
        self.w["legacy_note"].pack_forget()   # only there when it is true

        self.w["info_outer"], info = self.card(frame)
        self.label(info, self.s("address"), size=10, colour=MUTED)
        row = tk.Frame(info, bg=CARD)
        row.pack(fill="x", pady=(2, 10))
        self.w["address"] = tk.Label(row, text="—", bg=CARD, fg=INK,
                                     font=self.font(19, bold=True))
        self.w["address"].pack(side="left")
        self.w["copy_address"] = self.button(
            row, self.s("copy"), self.action_copy_address, size=11,
            side="right")
        for key, title in (("who", "connected_who"),
                           ("last", "last_activity"),
                           ("version", "version_line")):
            self.label(info, self.s(title), size=10, colour=MUTED,
                       pady=(8, 0))
            self.w[key] = self.label(info, size=12)

        self.w["pairing_outer"], pairing = self.card(frame, bg=TINT,
                                                     border=EMERALD)
        self.w["pairing_outer"].pack_forget()
        self.label(pairing, self.s("code_title"), size=13, bold=True,
                   colour=DARK)
        self.w["code_what"] = self.label(pairing, size=10, colour=MUTED,
                                         pady=(4, 6))
        self.w["code"] = tk.Label(pairing, text="", bg=TINT, fg=EMERALD,
                                  font=self.font(34, bold=True))
        self.w["code"].pack(pady=(4, 0))
        self.w["countdown"] = tk.Label(pairing, text="", bg=TINT, fg=MUTED,
                                       font=self.font(11, bold=True))
        self.w["countdown"].pack(pady=(2, 12))
        row = tk.Frame(pairing, bg=TINT)
        row.pack(fill="x")
        self.button(row, self.s("code_copy"), self.action_copy_code,
                    style="primary", side="left", fill="x", expand=True,
                    padx=(0, 10))
        self.button(row, self.s("code_close"), self.action_close_code,
                    side="right")

        actions = tk.Frame(frame, bg=PAPER)
        self.w["actions"] = actions
        # The buttons sit right under the state, above the details: the
        # thing the owner came to press is never below the fold.
        actions.pack(fill="x", padx=28, pady=(10, 6),
                     before=self.w["info_outer"])
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        self.w["primary"] = self.button(actions, self.s("start"),
                                        self.action_primary,
                                        style="primary", pack=False)
        self.w["pause"] = self.button(actions, self.s("pause"),
                                      self.action_pause, pack=False)
        self.w["new_code"] = self.button(actions, self.s("new_code"),
                                         self.action_new_code, pack=False)
        self.w["revoke"] = self.button(actions, self.s("revoke"),
                                       self.action_revoke, style="danger",
                                       pack=False)
        for index, key in enumerate(("primary", "pause", "new_code",
                                     "revoke")):
            self.w[key].grid(row=index // 2, column=index % 2, sticky="ew",
                             padx=(0, 10) if index % 2 == 0 else (0, 0),
                             pady=6, ipady=4)
        self.label(frame, self.s("refresh_note"), size=9, colour=MUTED,
                   padx=28, pady=(10, 24))

    def _build_permissions(self, frame):
        self.w["permissions_intro"] = self.label(
            frame, size=12, padx=28, pady=(22, 2))
        self.w["permissions_note"] = self.label(
            frame, size=10, colour=MUTED, padx=28, pady=(0, 8))
        self.permission_switches = {}
        for name in PERMISSIONS:
            danger = name == "commands"
            _outer, card = self.card(frame, bg=ERROR_BG if danger else CARD,
                                     border=ERROR if danger else LINE)
            row = tk.Frame(card, bg=card.cget("bg"))
            row.pack(fill="x")
            tk.Label(row, text=self.s(f"perm_{name}"), bg=card.cget("bg"),
                     fg=ERROR if danger else INK,
                     font=self.font(14, bold=True)).pack(side="left")
            switch = self.switch(
                row, lambda n=name: self.action_permission(n))
            switch.pack(side="right")
            self.permission_switches[name] = switch
            self.label(card, self.s(f"perm_{name}_why"), size=10,
                       colour=MUTED, wrap=600, pady=(8, 0))
        tk.Frame(frame, bg=PAPER, height=18).pack()

    def _build_log(self, frame):
        self.label(frame, self.s("log_intro"), size=11, colour=MUTED,
                   padx=28, pady=(22, 10))
        row = tk.Frame(frame, bg=PAPER)
        row.pack(fill="x", padx=28, pady=(0, 10))
        self.button(row, self.s("log_refresh"),
                    lambda: self._refresh_log(force=True), size=11,
                    side="left", padx=(0, 10))
        self.button(row, self.s("open_folder"), self.action_open_folder,
                    size=11, side="left")
        _outer, card = self.card(frame)
        text = tk.Text(card, font=self.font(11), bg=CARD, fg=INK,
                       relief="flat", borderwidth=0, wrap="word",
                       height=26, padx=6, pady=4, spacing3=8)
        scrollbar = ttk.Scrollbar(card, orient="vertical",
                                  command=text.yview)
        text.configure(yscrollcommand=scrollbar.set, state="disabled")
        text.tag_configure("when", foreground=MUTED, font=self.font(9))
        scrollbar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        self.w["log_text"] = text
        tk.Frame(frame, bg=PAPER, height=18).pack()

    def _build_settings(self, frame):
        _outer, card = self.card(frame)
        card.master.pack_configure(pady=(22, 8))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x")
        tk.Label(row, text=self.s("settings_autostart"), bg=CARD, fg=INK,
                 font=self.font(14, bold=True)).pack(side="left")
        self.w["autostart"] = self.switch(row, self.action_autostart)
        self.w["autostart"].pack(side="right")
        self.label(card, self.s("settings_autostart_why"), size=10,
                   colour=MUTED, pady=(8, 0))

        _outer, card = self.card(frame)
        self.label(card, self.s("settings_names"), size=14, bold=True)
        for title, variable, hint in (
                ("device_name", self.device_var, None),
                ("assistant_name", self.assistant_var,
                 "assistant_name_hint")):
            self.label(card, self.s(title), size=11, bold=True, pady=(14, 4))
            entry = tk.Entry(card, textvariable=variable,
                             font=self.font(12), relief="solid",
                             borderwidth=1, highlightthickness=1,
                             highlightbackground=BORDER,
                             highlightcolor=EMERALD)
            entry.pack(fill="x", ipady=8, ipadx=8)
            if hint:
                self.label(card, self.s(hint), size=9, colour=MUTED,
                           pady=(4, 0))
        self.button(card, self.s("save_names"), self.action_save_names,
                    style="primary", pady=(16, 0), anchor="w")

        _outer, card = self.card(frame)
        self.label(card, self.s("settings_language"), size=14, bold=True,
                   pady=(0, 10))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x")
        for lang in ("bn", "en"):
            self.button(row, self.s(f"language_{lang}"),
                        lambda chosen=lang: self.set_language(chosen),
                        style="primary" if lang == self.lang else "secondary",
                        size=12, side="left", padx=(0, 10))

        _outer, card = self.card(frame)
        self.label(card, self.s("settings_update"), size=14, bold=True)
        self.label(card, self.s("update_why"), size=10, colour=MUTED,
                   pady=(6, 10))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x")
        self.button(row, self.s("update_check"), self.action_update_check,
                    size=11, side="left", padx=(0, 10))
        self.w["update_github"] = self.button(
            row, self.s("open_github"),
            lambda: webbrowser.open(GITHUB_URL), size=11, side="left")
        self.w["update_result"] = self.label(card, size=11, bold=True,
                                             pady=(10, 0))

        _outer, card = self.card(frame)
        self.label(card, self.s("settings_help"), size=14, bold=True)
        self.label(card, self.s("help_why"), size=10, colour=MUTED,
                   pady=(6, 10))
        self.button(card, self.s("open_github"),
                    lambda: webbrowser.open(GITHUB_URL), size=11,
                    anchor="w")

        _outer, card = self.card(frame, bg=ERROR_BG, border=ERROR)
        self.label(card, self.s("settings_uninstall"), size=14, bold=True,
                   colour=ERROR)
        self.label(card, self.s("uninstall_why"), size=10, colour=MUTED,
                   pady=(6, 12))
        self.button(card, self.s("uninstall"), self.action_uninstall,
                    style="danger", anchor="w")
        tk.Frame(frame, bg=PAPER, height=22).pack()

    # -- our own dialogs, in the owner's language ---------------------------

    def dialog(self, title, body, buttons, detail=""):
        """A calm modal question.  buttons: [(label, value, style), ...]"""
        window = tk.Toplevel(self.root)
        window.title(title)
        window.configure(bg=PAPER)
        window.transient(self.root)
        window.resizable(False, False)
        band = tk.Frame(window, bg=DARK)
        band.pack(fill="x")
        tk.Label(band, text=title, bg=DARK, fg="white",
                 font=self.font(15, bold=True), wraplength=460,
                 justify="left", anchor="w"
                 ).pack(fill="x", padx=24, pady=16)
        tk.Label(window, text=body, bg=PAPER, fg=INK, font=self.font(11),
                 wraplength=460, justify="left", anchor="w"
                 ).pack(fill="x", padx=24, pady=(18, 4))
        if detail:
            tk.Label(window, text=self.s("detail_label"), bg=PAPER,
                     fg=MUTED, font=self.font(9), anchor="w"
                     ).pack(fill="x", padx=24, pady=(12, 2))
            box = tk.Text(window, font=("TkFixedFont", 9), bg=CARD, fg=INK,
                          relief="solid", borderwidth=1, wrap="word",
                          height=min(9, detail.count("\n") + 2),
                          width=64, padx=10, pady=8)
            box.insert("1.0", detail)
            box.configure(state="disabled")
            box.pack(fill="x", padx=24, pady=(0, 6))
        answer = {"value": None}
        row = tk.Frame(window, bg=PAPER)
        row.pack(fill="x", padx=24, pady=(16, 22))

        def choose(value):
            answer["value"] = value
            window.destroy()

        for label, value, style in buttons:
            self.button(row, label, lambda v=value: choose(v), style=style,
                        size=11, side="left", fill="x", expand=True,
                        padx=(0, 8))
        window.protocol("WM_DELETE_WINDOW", window.destroy)
        window.update_idletasks()
        x = self.root.winfo_x() + max(
            0, (self.root.winfo_width() - window.winfo_width()) // 2)
        y = self.root.winfo_y() + max(
            0, (self.root.winfo_height() - window.winfo_height()) // 3)
        window.geometry(f"+{x}+{y}")
        window.grab_set()
        window.focus_set()
        self.root.wait_window(window)
        return answer["value"]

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
        if not self.banner:
            banner.pack_forget()
            return
        kind, text = self.banner
        colours = {"ok": (DARK, TINT), "error": (ERROR, ERROR_BG),
                   "info": (AMBER, AMBER_BG)}
        fg, bg = colours.get(kind, colours["info"])
        banner.configure(text=text, fg=fg, bg=bg)
        holder = self.pages.get(self.page)
        banner.pack(fill="x", padx=28, pady=(16, 0),
                    **({"before": holder} if holder is not None
                       and holder.winfo_ismapped() else {}))

    def _drain_queue(self):
        try:
            while True:
                callback = self._queue.get_nowait()
                callback()
        except queue.Empty:
            pass
        self.root.after(150, self._drain_queue)

    def _in_thread(self, work, done):
        def run():
            try:
                result, error = work(), None
            except Exception as problem:    # shown, never swallowed
                result, error = None, problem
            self._queue.put(lambda: done(result, error))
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

    def _refresh_loop(self):
        self._refresh_now()
        self.root.after(3000, self._refresh_loop)

    def _tick(self):
        if self.pairing:
            self._paint_pairing()
        self.root.after(1000, self._tick)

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
            self._refresh_now()
        self._in_thread(work, finish)

    def _reason_text(self, result):
        reason = (result or {}).get("reason") or "generic"
        key = f"reason_{reason}"
        if key not in STRINGS[self.lang]:
            key = "reason_generic"
        return self.s(key, port=(result or {}).get("port")
                      or (self.snap or {}).get("port") or DEFAULT_PORT)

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
        colour, _bg = STATE_COLOURS.get(state, (GREY, GREY_BG))
        self.w["state_dot"].configure(fg=colour)
        self.w["state_title"].configure(text=self.s(f"state_{state}"),
                                        fg=colour)
        what = f"state_{state}_what"
        if state == "stopped" and snap["paused"]:
            what = "state_stopped_paused_what"
        self.w["state_what"].configure(
            text=self.s(what, port=snap["port"]))
        if snap["legacy"]:
            self.w["legacy_note"].configure(text=self.s("legacy_note"))
            self.w["legacy_note"].pack(fill="x", pady=(8, 0))
        else:
            self.w["legacy_note"].pack_forget()
        self.w["address"].configure(
            text=snap["address"] or self.s("address_none"))
        self.w["copy_address"].configure(
            state="normal" if snap["address"] else "disabled")

        if snap["paired"]:
            name = snap["client_name"] or self.s("connected_name_unknown")
            when = format_time(snap["paired_at"], self.lang)
            self.w["who"].configure(
                text=self.s("connected_since", name=name, when=when)
                if when else name)
        else:
            self.w["who"].configure(text=self.s("connected_nobody"))

        if snap["last_activity"]:
            entry = humanize_audit(snap["last_activity"], self.lang)
            self.w["last"].configure(
                text=f"{entry['text']}"
                     + (f"  •  {entry['when']}" if entry["when"] else ""))
        else:
            self.w["last"].configure(text=self.s("last_activity_none"))

        version = self.s("version_agent_app", agent=snap["agent_version"],
                         app=VERSION) if snap["agent_version"] \
            else self.s("version_app_only", app=VERSION)
        started = format_time(snap["started_at"], self.lang)
        if started:
            version += f"  •  {self.s('started_at', when=started)}"
        self.w["version"].configure(text=version)

        self.w["primary"].configure(
            text=self.s("stop") if snap["running"] else self.s("start"))
        self.w["pause"].configure(
            text=self.s("resume") if snap["paused"] else self.s("pause"))
        self.w["revoke"].configure(
            state="normal" if snap["paired"] else "disabled")
        self.w["permissions_intro"].configure(
            text=self.s("permissions_intro"))
        self.w["permissions_note"].configure(
            text=self.s("legacy_note") if snap["legacy"] else
            self.s("permissions_live") if snap["running"]
            else self.s("permissions_offline"))
        for name, switch in self.permission_switches.items():
            self.paint_switch(switch, bool(snap["permissions"][name]))
        self.paint_switch(self.w["autostart"],
                          self.controller.autostart_enabled())
        if not self.names_loaded:
            self.device_var.set(snap["device_name"])
            self.assistant_var.set(snap["assistant_name"])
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
            outer.pack_forget()
            return
        expires = self.pairing.get("expires_at")
        if isinstance(expires, (int, float)) and expires <= time.time():
            self.pairing = None
            outer.pack_forget()
            self.set_banner("info", self.s("code_expired"))
            return
        self.w["code_what"].configure(text=self.s("code_what"))
        self.w["code"].configure(text=self.pairing["code"])
        self.w["countdown"].configure(
            text=self.s("code_countdown",
                        time=format_countdown(expires - time.time()))
            if isinstance(expires, (int, float)) else "")
        if not outer.winfo_ismapped():
            outer.pack(fill="x", padx=28, pady=(8, 8),
                       before=self.w["info_outer"])

    def _scroll_to_pairing(self):
        """A code the owner has to copy must not hide below the fold."""
        canvas = self.canvases.get("status")
        outer = self.w.get("pairing_outer")
        if canvas is None or outer is None or not outer.winfo_ismapped():
            return
        self.root.update_idletasks()
        total = outer.master.winfo_height()
        if total > 0:
            canvas.yview_moveto(max(0.0, (outer.winfo_y() - 12) / total))

    def _paint_update(self):
        label = self.w.get("update_result")
        if label is None:
            return
        result = self.update_result
        if not result:
            label.configure(text="")
            self.w["update_github"].pack_forget()
            return
        if not result["ok"]:
            label.configure(text=self.s("update_failed"), fg=AMBER)
            self.w["update_github"].pack_forget()
        elif result["newer"]:
            label.configure(
                text=self.s("update_newer", latest=result["latest"],
                            current=result["current"]), fg=EMERALD)
            self.w["update_github"].pack(side="left")
        else:
            label.configure(
                text=self.s("update_latest", current=result["current"]),
                fg=DARK)
            self.w["update_github"].pack_forget()

    def _refresh_log(self, force=False):
        text = self.w.get("log_text")
        if text is None:
            return
        entries = read_audit(self.controller.state_dir)
        signature = (len(entries), json.dumps(entries[:1], sort_keys=True,
                                              default=str), self.lang)
        if not force and signature == self.audit_signature:
            return
        self.audit_signature = signature
        text.configure(state="normal")
        text.delete("1.0", "end")
        if not entries:
            text.insert("end", self.s("log_empty"))
        for entry in entries:
            shown = humanize_audit(entry, self.lang)
            if shown["when"]:
                text.insert("end", shown["when"] + "   ", "when")
            text.insert("end", shown["text"] + "\n")
        text.configure(state="disabled")

    # -- actions ----------------------------------------------------------------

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

    def action_permission(self, name):
        snap = self.snap or {}
        enabled = not bool((snap.get("permissions") or {}).get(name))
        if name == "commands" and enabled and not self.confirm(
                self.s("commands_warn_title"),
                self.s("commands_warn_body"),
                yes=self.s("perm_commands"), danger=True):
            return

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

    def action_autostart(self):
        enabled = not self.controller.autostart_enabled()

        def done(_result):
            self.paint_switch(self.w["autostart"], enabled)
            self.set_banner("ok", self.s("autostart_on_ok") if enabled
                            else self.s("autostart_off_ok"))
        self._act(lambda: self.controller.set_autostart(enabled), done)

    def action_save_names(self):
        snap = self.snap or {}
        device, assistant = self.device_var.get(), self.assistant_var.get()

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
        self._act(check_update, done)

    def action_copy_address(self):
        if self.snap and self.snap["address"]:
            copy_to_clipboard(self.root, self.snap["address"])
            self.set_banner("ok", self.s("copied"))

    def action_copy_code(self):
        if not self.pairing:
            return
        snap = self.snap or {}
        copy_to_clipboard(self.root, pairing_share_text(
            self.lang, snap.get("device_name") or socket.gethostname(),
            snap.get("address") or "", self.pairing["code"]))
        self.set_banner("ok", self.s("copied"))

    def action_open_folder(self):
        folder = self.controller.state_dir
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(folder))       # noqa: S606 - the owner's folder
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
            self.root.destroy()
        elif result.get("reason") == "no_terminal":
            self.tell(self.s("settings_uninstall"),
                      self.s("uninstall_no_terminal", path=result["path"]))
        else:
            self.tell(self.s("settings_uninstall"),
                      self.s("uninstall_missing",
                             names=self.controller.uninstaller_names(),
                             install_dir=self.controller.install_dir,
                             state_dir=self.controller.state_dir))

    def on_close(self):
        snap = self.snap or {}
        if not snap.get("running"):
            self.root.destroy()
            return
        # Closing a window must never quietly decide this either way.
        answer = self.dialog(
            self.s("close_title"), self.s("close_body"),
            [(self.s("close_keep"), "keep", "primary"),
             (self.s("close_stop"), "stop", "danger"),
             (self.s("cancel"), "cancel", "secondary")])
        if answer == "keep":
            self.root.destroy()
        elif answer == "stop":
            def done(result):
                if result.get("ok"):
                    self.root.destroy()
                else:
                    self._failed(result)    # still open, and says why
            self._act(lambda: self.controller.stop_agent(snap), done)

    def run(self):
        self.root.mainloop()
        return 0


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="techseba_bridge_app.py",
        description="Techseba Bridge window: start, pause, pair, "
                    "permissions, log and settings -- no terminal.")
    parser.add_argument("--state-dir", type=Path, default=None,
                        help="state folder (default: %%APPDATA%%\\"
                             "TechsebaBridge on Windows, "
                             "~/.techseba-bridge on Linux)")
    parser.add_argument("--install-dir", type=Path, default=None,
                        help="where the bridge files are "
                             "(default: this file's folder)")
    parser.add_argument("--port", type=int, default=None,
                        help="port to use (default: install.json, then "
                             "config.json, then 8765)")
    parser.add_argument("--lang", choices=("bn", "en"), default=None,
                        help="window language (default: remembered, "
                             "else Bengali)")
    parser.add_argument("--start", action="store_true",
                        help="make sure the agent is running, then show "
                             "the window (what autostart uses)")
    window = parser.add_mutually_exclusive_group()
    window.add_argument("--gtk", action="store_true",
                        help="force the GTK window (the Linux default: "
                             "it shapes Bengali properly)")
    window.add_argument("--tk", action="store_true",
                        help="force the Tk window (the Windows window; "
                             "on Linux its Bengali is broken, so this "
                             "is for testing)")
    return parser


def choose_window(platform: str | None = None, forced=None) -> str:
    """Which window opens: "gtk" or "tk".

    Linux gets GTK because Tk 8.6 there cannot shape Bengali -- the
    owner's first language would arrive broken in his own window.
    Windows keeps Tk, where shaping is the system's job and GTK is
    not installed anyway.  A forced choice is obeyed as given, so
    both windows can be tested on one PC.
    """
    if forced in ("gtk", "tk"):
        return forced
    return "tk" if (platform or sys.platform) == "win32" else "gtk"


def open_gtk_window(controller, lang: str, auto_start: bool):
    """Build (but do not yet run) the GTK window from beside this file.

    Importing and building are kept apart from the main loop on
    purpose: a missing or broken PyGObject fails here, where main()
    can still fall back to Tk, instead of halfway through a session.
    """
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import techseba_bridge_gtk
    return techseba_bridge_gtk.BridgeGtkApp(controller, lang=lang,
                                            auto_start=auto_start)


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.port is not None and not 1 <= args.port <= 65535:
        print("Port must be between 1 and 65535.", file=sys.stderr)
        return 2
    state_dir = (args.state_dir or default_state_dir()).expanduser()
    install_dir = (args.install_dir
                   or Path(__file__).resolve().parent).expanduser()
    controller = BridgeController(state_dir, install_dir,
                                  port_override=args.port)
    lang = preferred_language(state_dir, args.lang)
    if args.lang:
        try:
            save_app_prefs(state_dir, lang=lang)
        except OSError:
            pass
    forced = "gtk" if args.gtk else "tk" if args.tk else None
    if choose_window(forced=forced) == "gtk":
        try:
            window = open_gtk_window(controller, lang, args.start)
        except Exception as problem:
            # Said plainly, never silently: the Tk fallback works, but
            # its Bengali on Linux is broken, and the owner deserves to
            # know which window he got and how to get the right one.
            print(f"The GTK window could not open ({problem}).\n"
                  "On Ubuntu:  sudo apt install python3-gi "
                  "gir1.2-gtk-3.0\n"
                  "GTK জানালা খুলল না — বাংলা ঠিকমতো দেখাতে ওটাই লাগে।",
                  file=sys.stderr)
            if forced == "gtk":
                return 1            # asked for by name; no quiet swap
            print("Falling back to the Tk window; its Bengali letters "
                  "may look broken on Linux.\n"
                  "আপাতত Tk জানালা খুলছি; ওতে বাংলা ভাঙা দেখাতে পারে।",
                  file=sys.stderr)
        else:
            return window.run()
    if tk is None:
        print("No window can open: Tkinter is not installed either.\n"
              "On Ubuntu:  sudo apt install python3-gi "
              "gir1.2-gtk-3.0 python3-tk\n"
              "জানালা খুলতে GTK অথবা Tkinter লাগবে।", file=sys.stderr)
        return 1
    return BridgeApp(controller, lang=lang, auto_start=args.start).run()


if __name__ == "__main__":
    raise SystemExit(main())
