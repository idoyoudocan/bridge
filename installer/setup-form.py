#!/usr/bin/env python3
"""The one Techseba Bridge setup form, in tkinter, for Ubuntu/Linux.

Used by install-ubuntu.sh when zenity is not there.  It prints the choices
as ``key=value`` lines on stdout for the installer that launched it -- and
nowhere else.  The password line goes to that installer's memory, straight
into ``sudo -S`` on this machine, and is then cleared.  This program never
writes it to a file, a log or the network.

    Note: Tk has no complex-text shaping, so Bengali conjuncts look rough
    in this fallback.  Zenity (GTK, Ubuntu's default, and what the
    installer tries first) renders Bengali properly; every label here
    carries English too, so nothing is unusable.

    setup-form.py                 the form
    setup-form.py --final NAME IP CODE   the big "give this to Ido" window
"""

import getpass
import os
import socket
import sys
import tkinter as tk
from tkinter import ttk

EMERALD = "#047857"
DARK = "#064e3b"
PAPER = "#f7faf8"
MUTED = "#5a6460"


def final_window(name: str, ip: str, code: str) -> int:
    root = tk.Tk()
    root.title("Techseba Bridge - হয়ে গেছে / Ready")
    root.configure(bg=PAPER)
    root.geometry("620x460")
    root.attributes("-topmost", True)

    def line(text, size=12, bold=False, colour="#111111", pady=(2, 2)):
        tk.Label(root, text=text, bg=PAPER, fg=colour, wraplength=560,
                 font=("TkDefaultFont", size, "bold" if bold else "normal")
                 ).pack(pady=pady)

    line("হয়ে গেছে!  /  All set up", 20, True, DARK, (18, 4))
    line("Ido-কে এই দুটো দিন — আর কিছু লাগবে না।", 12)
    line("Tailscale IP", 10, False, MUTED, (14, 0))
    line(ip, 24, True)
    line("Pairing code  (১০ মিনিট, একবারই কাজ করবে)", 10, False, MUTED, (10, 0))
    line(code or "কোডটা bridge-এর জানালায় বড় করে লেখা আছে।",
         30 if code else 12, True, DARK)
    line("Bridge-এর জানালাটা খোলা রাখুন — ওটা বন্ধ করলেই সহকারীর ঢোকা বন্ধ।",
         10, False, MUTED, (12, 12))

    def copy():
        root.clipboard_clear()
        root.clipboard_append(
            f"Techseba Bridge\nPC: {name}\nTailscale IP: {ip}\n"
            f"Pairing code: {code}")
        root.update()  # let the clipboard take it before we may close
        button.configure(text="Copy হয়ে গেছে / Copied")

    button = tk.Button(root, text="Copy করো / Copy for Ido", command=copy,
                       bg=EMERALD, fg="white", font=("TkDefaultFont", 13, "bold"),
                       padx=18, pady=8)
    button.pack(side="left", expand=True, padx=20, pady=16)
    tk.Button(root, text="বন্ধ করো / Close", command=root.destroy,
              font=("TkDefaultFont", 11), padx=18, pady=8
              ).pack(side="right", expand=True, padx=20, pady=16)
    root.mainloop()
    return 0


def setup_form() -> int:
    root = tk.Tk()
    root.title("Techseba Bridge - সেটআপ / Set up")
    root.configure(bg=PAPER)
    root.geometry("680x900")
    root.minsize(600, 600)

    canvas = tk.Canvas(root, bg=PAPER, highlightthickness=0)
    scrollbar = ttk.Scrollbar(root, orient="vertical", command=canvas.yview)
    frame = tk.Frame(canvas, bg=PAPER)
    frame.bind("<Configure>",
               lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    window = canvas.create_window((0, 0), window=frame, anchor="nw")
    canvas.bind("<Configure>",
                lambda e: canvas.itemconfigure(window, width=e.width))
    canvas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)

    band = tk.Frame(frame, bg=DARK)
    band.pack(fill="x")
    tk.Label(band, text="Techseba Bridge", bg=DARK, fg="white", anchor="w",
             font=("TkDefaultFont", 20, "bold")).pack(fill="x", padx=24, pady=(14, 0))
    tk.Label(band, bg=DARK, fg="#d1fae5", anchor="w", wraplength=600,
             justify="left", font=("TkDefaultFont", 11),
             text="আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।"
             ).pack(fill="x", padx=24, pady=(2, 14))

    def text_block(value, size=10, colour="#111111", bold=False, pady=(6, 2)):
        label = tk.Label(frame, text=value, bg=PAPER, fg=colour, anchor="w",
                         justify="left", wraplength=610,
                         font=("TkDefaultFont", size, "bold" if bold else "normal"))
        label.pack(fill="x", padx=24, pady=pady)
        return label

    text_block("এই একটা ফর্মই সব। VNC, SSH key, proxy — কিছুই হাতে সাজাতে হবে না। "
               "সেটআপ বোতামে চাপ দিলে Tailscale আর দরকারি জিনিস নিজে নিজে বসবে; "
               "শুধু Tailscale-এর নিজের পেজে নিজের অ্যাকাউন্টে লগইন করতে হবে "
               "(ওই পাসওয়ার্ড আমরা নিই না, নিতেও পারি না)।", 10, pady=(14, 6))

    def field(label, value=""):
        text_block(label, 11, bold=True, pady=(10, 2))
        entry = tk.Entry(frame, font=("TkDefaultFont", 12))
        entry.insert(0, value)
        entry.pack(fill="x", padx=24, ipady=5)
        return entry

    device = field("PC-র নাম / Name of this PC", socket.gethostname())
    username = field("Username", (os.environ.get("USER") or getpass.getuser()))

    text_block("এই PC-র পাসওয়ার্ড (sudo) / This PC's password", 11,
               bold=True, pady=(10, 2))
    row = tk.Frame(frame, bg=PAPER)
    row.pack(fill="x", padx=24)
    password = tk.Entry(row, font=("TkDefaultFont", 12), show="•")
    password.pack(side="left", fill="x", expand=True, ipady=5)

    def toggle():
        hidden = password.cget("show") != ""
        password.configure(show="" if hidden else "•")
        eye.configure(text="লুকাও / Hide" if hidden else "দেখাও / Show")

    eye = tk.Button(row, text="দেখাও / Show", command=toggle)
    eye.pack(side="right", padx=(8, 0))
    text_block("পাসওয়ার্ডটা শুধু এই PC-তেই sudo-তে যাবে — Tailscale আর দরকারি "
               "প্যাকেজ বসানোর জন্য। ফাইলে, লগে, config-এ লেখা হবে না, "
               "সহকারীর কাছে পাঠানোও হবে না।  Local sudo only, never stored "
               "or sent.", 9, MUTED)

    choices = {}

    def check(key, label, why):
        variable = tk.BooleanVar(value=False)
        choices[key] = variable
        tk.Checkbutton(frame, text=label, variable=variable, bg=PAPER,
                       anchor="w", justify="left", wraplength=600,
                       font=("TkDefaultFont", 11, "bold"),
                       activebackground=PAPER).pack(fill="x", padx=20, pady=(8, 0))
        text_block(why, 9, MUTED, pady=(0, 2))

    check("allow_commands", "সহকারীকে command চালাতে দেওয়া / Allow commands",
          "বন্ধ থাকাই নিরাপদ, আর সেটাই স্বাভাবিক। স্ক্রিন, মাউস, কিবোর্ড, "
          "ফাইলের জন্য এটা লাগে না। Off is the safe default.")
    check("auto_start", "PC চালু হলে নিজে শুরু হবে / Start when I log in",
          "সাধারণ একটা autostart shortcut বসবে, জানালাটা চোখের সামনেই খুলবে, "
          "লুকানো কিছু নয়। A visible autostart entry, nothing hidden.")
    check("keep_awake", "PC-কে ঘুমাতে না দেওয়া / Keep this PC awake",
          "PC ঘুমিয়ে গেলে বা স্ক্রিন লক হলে সহকারী কিছুই দেখতে পায় না। "
          "চালু করলে চার্জে থাকা অবস্থায় ঘুম আর স্ক্রিন-বন্ধ বন্ধ হবে।")
    check("consent", "আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি",
          "আমার সহকারী আমার Tailscale নেটওয়ার্ক দিয়ে এই PC-র স্ক্রিন দেখতে, "
          "মাউস-কিবোর্ড চালাতে আর ফাইল নিতে-দিতে পারবে। জানালা বন্ধ করলেই "
          "বা Pause করলেই সঙ্গে সঙ্গে বন্ধ।")

    error = text_block("", 10, "#b91c1c", bold=True, pady=(10, 2))
    result = {}

    def submit():
        if not choices["consent"].get():
            error.configure(text="আগে সম্মতির ঘরে টিক দিন — "
                                 "“আমি এই PC-র মালিক...”।")
            return
        result.update({
            "device_name": device.get().strip() or socket.gethostname(),
            "username": username.get().strip() or (os.environ.get("USER") or getpass.getuser()),
            "password": password.get(),
            "allow_commands": "yes" if choices["allow_commands"].get() else "no",
            "auto_start": "yes" if choices["auto_start"].get() else "no",
            "keep_awake": "yes" if choices["keep_awake"].get() else "no",
            "consent": "yes",
        })
        password.delete(0, "end")
        root.destroy()

    buttons = tk.Frame(frame, bg=PAPER)
    buttons.pack(fill="x", padx=24, pady=(12, 24))
    tk.Button(buttons, text="সেটআপ করো  /  Set up", command=submit,
              bg=EMERALD, fg="white", font=("TkDefaultFont", 14, "bold"),
              padx=22, pady=10).pack(side="left")
    tk.Button(buttons, text="বাতিল / Cancel", command=root.destroy,
              font=("TkDefaultFont", 11), padx=18, pady=10
              ).pack(side="right")
    root.bind("<Return>", lambda _e: submit())
    root.mainloop()

    if not result:
        return 1  # cancelled; the installer changes nothing
    for key, value in result.items():
        # One line each: a GUI entry cannot contain a newline, and the
        # installer splits on the first '=' only.
        print(f"{key}={str(value).splitlines()[0] if value else ''}")
    result.clear()
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--final":
        args = (sys.argv[2:] + ["", "", ""])[:3]
        raise SystemExit(final_window(*args))
    raise SystemExit(setup_form())
