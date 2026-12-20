#!/usr/bin/env python3
"""The one Techseba Bridge setup form, in tkinter, for Ubuntu/Linux.

Used by install-ubuntu.sh when zenity is not there.  It prints the choices
as ``key=value`` lines on stdout for the installer that launched it -- and
nowhere else.  The password line goes to that installer's memory, straight
into ``sudo -S`` on this machine, and is then cleared.  This program never
writes it to a file, a log or the network.

No assistant is built into this app.  It is open source and runs on other
people's PCs, so the form asks, optionally, what the owner's own assistant
is called; left blank, every window simply says "আপনার AI সহকারী"
(your AI assistant).

    Note: Tk has no complex-text shaping, so Bengali conjuncts look rough
    in this fallback.  Zenity (GTK, Ubuntu's default, and what the
    installer tries first) renders Bengali properly; every label here
    carries English too, so nothing is unusable.

    setup-form.py                              the form
    setup-form.py --final NAME ADDRESS CODE [ASSISTANT]
                                               the big "send this" window

ADDRESS is IP:port, always: a PC that had to move off the usual port is
only reachable if the port travels with the code.
"""

import getpass
import os
import shutil
import socket
import subprocess
import sys
import tkinter as tk
from tkinter import ttk

EMERALD = "#047857"     # Techseba emerald
DARK = "#064e3b"
TINT = "#ecfdf5"
BORDER = "#a7f3d0"
PAPER = "#f7faf8"
CARD = "#ffffff"
INK = "#111827"
MUTED = "#5a6460"
ERROR_BG = "#fef2f2"
ERROR = "#b91c1c"

STEPS = (("১", "ফর্ম / Form"), ("২", "Tailscale"), ("৩", "কোড / Code"))


def assistant_words(name: str):
    """(display, "to them") - the owner's name for theirs, or nobody's."""
    name = (name or "").strip()
    if name:
        return name, f"{name}-কে"
    return "আপনার AI সহকারী", "আপনার AI সহকারীকে"


def header(parent, subtitle: str, active: int) -> None:
    """The emerald Techseba band, with the three steps always in sight."""
    band = tk.Frame(parent, bg=DARK)
    band.pack(fill="x")
    tk.Label(band, text="Techseba Bridge", bg=DARK, fg="white", anchor="w",
             font=("TkDefaultFont", 22, "bold")
             ).pack(fill="x", padx=28, pady=(20, 0))
    tk.Label(band, text=subtitle, bg=DARK, fg="#d1fae5", anchor="w",
             wraplength=620, justify="left", font=("TkDefaultFont", 11)
             ).pack(fill="x", padx=28, pady=(4, 0))

    steps = tk.Frame(band, bg=DARK)
    steps.pack(fill="x", padx=28, pady=(16, 20))
    for number, (digit, label) in enumerate(STEPS, start=1):
        here = number == active
        tk.Label(steps, text=f"  {digit}  {label}  ",
                 bg="white" if here else DARK,
                 fg=DARK if here else "#a7f3d0",
                 font=("TkDefaultFont", 10, "bold" if here else "normal"),
                 relief="flat" if here else "solid", borderwidth=1,
                 highlightbackground="#065f46", padx=6, pady=5,
                 ).pack(side="left", padx=(0, 10))
        if number < len(STEPS):
            tk.Label(steps, text="→", bg=DARK, fg="#6ee7b7",
                     font=("TkDefaultFont", 11)).pack(side="left", padx=(0, 10))


def copy_text(root, text: str) -> bool:
    """Copy so it survives this window closing (Tk's own clipboard may not)."""
    tools = []
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        tools.append(["wl-copy"])
    if shutil.which("xclip"):
        tools.append(["xclip", "-selection", "clipboard"])
    for tool in tools:
        try:
            subprocess.run(tool, input=text.encode(), check=True, timeout=5)
            return True
        except Exception:
            continue
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update()
    return True


def final_window(name: str, address: str, code: str, assistant: str = "") -> int:
    _display, to_them = assistant_words(assistant)
    root = tk.Tk()
    root.title("Techseba Bridge - হয়ে গেছে / Ready" if code
               else "Techseba Bridge - শেষ হয়নি / Not finished")
    root.configure(bg=PAPER)
    root.geometry("640x620")
    root.minsize(540, 480)
    root.attributes("-topmost", True)
    header(root, "আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।", 3)

    def line(text, size=12, bold=False, colour=INK, pady=(2, 2), parent=root):
        tk.Label(parent, text=text, bg=parent.cget("bg"), fg=colour,
                 wraplength=540, justify="center",
                 font=("TkDefaultFont", size, "bold" if bold else "normal")
                 ).pack(pady=pady, padx=28)

    if not code:
        # Defensive, and the whole lesson of the first real setup: no code
        # means no success window and nothing to copy.
        line("সেটআপ শেষ হয়নি", 20, True, ERROR, (28, 8))
        line("Bridge চালু হয়েছে বলে প্রমাণ পাওয়া যায়নি, তাই কোনো কোডও "
             "দেখানো হচ্ছে না। Bridge-এর জানালায় কারণটা লেখা থাকবে — "
             "port অন্য প্রোগ্রাম দখল করে থাকলে installer আবার চালালে "
             "অন্য ফাঁকা port বাছতে দেবে।", 11, pady=(4, 20))
        tk.Button(root, text="বন্ধ করো / Close", command=root.destroy,
                  bg=EMERALD, fg="white", font=("TkDefaultFont", 13, "bold"),
                  padx=24, pady=12).pack(pady=12)
        root.mainloop()
        return 1

    line("হয়ে গেছে!  /  All set up", 21, True, DARK, (24, 4))
    line(f"{to_them} এই লেখাটা পাঠিয়ে দিন — আর কিছু লাগবে না।", 12)

    card = tk.Frame(root, bg=CARD, highlightbackground=BORDER,
                    highlightthickness=1)
    card.pack(fill="x", padx=28, pady=(20, 8))
    line("Address  (IP আর port, দুটোই লাগবে)", 10, False, MUTED, (18, 0), card)
    line(address, 24, True, INK, (2, 6), card)
    line("Pairing code  (১০ মিনিট, একবারই কাজ করবে)", 10, False, MUTED,
         (12, 0), card)
    line(code, 32, True, EMERALD, (2, 18), card)

    line("Bridge-এর জানালাটা খোলা রাখুন — ওটা বন্ধ করলেই সহকারীর ঢোকা বন্ধ।",
         10, False, MUTED, (14, 6))

    buttons = tk.Frame(root, bg=PAPER)
    buttons.pack(fill="x", padx=28, pady=(10, 24))

    def copy():
        copy_text(root, f"Techseba Bridge\nPC: {name}\nAddress: {address}\n"
                        f"Pairing code: {code}")
        button.configure(text="Copy হয়ে গেছে — পাঠিয়ে দিন / Copied")

    button = tk.Button(buttons, text="Copy করো / Copy", command=copy,
                       bg=EMERALD, fg="white", activebackground=DARK,
                       activeforeground="white", relief="flat",
                       font=("TkDefaultFont", 14, "bold"), padx=22, pady=14)
    button.pack(side="left", fill="x", expand=True, padx=(0, 12))
    tk.Button(buttons, text="বন্ধ করো / Close", command=root.destroy,
              relief="solid", borderwidth=1,
              font=("TkDefaultFont", 11), padx=18, pady=14
              ).pack(side="right")
    root.mainloop()
    return 0


def setup_form() -> int:
    root = tk.Tk()
    root.title("Techseba Bridge - সেটআপ / Set up")
    root.configure(bg=PAPER)
    root.geometry("700x920")
    root.minsize(600, 620)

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

    header(frame, "আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।", 1)

    def text_block(value, size=10, colour=INK, bold=False, pady=(6, 2),
                   parent=frame, padx=28):
        label = tk.Label(parent, text=value, bg=parent.cget("bg"), fg=colour,
                         anchor="w", justify="left", wraplength=600,
                         font=("TkDefaultFont", size, "bold" if bold else "normal"))
        label.pack(fill="x", padx=padx, pady=pady)
        return label

    def section(title):
        text_block(title, 11, EMERALD, bold=True, pady=(26, 2))

    text_block("এই একটা ফর্মই সব। VNC, SSH key, proxy — কিছুই হাতে সাজাতে হবে না। "
               "সেটআপ বোতামে চাপ দিলে দরকারি জিনিস নিজে নিজে বসবে; মাঝে শুধু "
               "Tailscale-এর নিজের পেজে নিজের অ্যাকাউন্টে লগইন করতে হবে "
               "(ওই পাসওয়ার্ড আমরা নিই না, নিতেও পারি না)। শেষে একটা কোড "
               "আসবে, ওটা সহকারীকে পাঠালেই শেষ।", 10, pady=(18, 4))

    def field(label, value="", hint=""):
        text_block(label, 11, bold=True, pady=(16, 4))
        entry = tk.Entry(frame, font=("TkDefaultFont", 12), relief="solid",
                         borderwidth=1, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=EMERALD)
        entry.insert(0, value)
        entry.pack(fill="x", padx=28, ipady=8, ipadx=8)
        if hint:
            text_block(hint, 9, MUTED, pady=(4, 0))
        return entry

    section("এই PC  /  THIS PC")
    device = field("PC-র নাম / Name of this PC", socket.gethostname())
    username = field("Username", (os.environ.get("USER") or getpass.getuser()))
    assistant = field(
        "সহকারীর নাম, ঐচ্ছিক / Your assistant's name (optional)", "",
        "যেমন Ido। না দিলে জানালায় শুধু “আপনার AI সহকারী” লেখা থাকবে — "
        "এই অ্যাপে কারো নাম বসানো নেই।")

    text_block("এই PC-র পাসওয়ার্ড (sudo) / This PC's password", 11,
               bold=True, pady=(16, 4))
    row = tk.Frame(frame, bg=PAPER)
    row.pack(fill="x", padx=28)
    password = tk.Entry(row, font=("TkDefaultFont", 12), show="•",
                        relief="solid", borderwidth=1, highlightthickness=1,
                        highlightbackground=BORDER, highlightcolor=EMERALD)
    password.pack(side="left", fill="x", expand=True, ipady=8, ipadx=8)

    def toggle():
        hidden = password.cget("show") != ""
        password.configure(show="" if hidden else "•")
        eye.configure(text="লুকাও / Hide" if hidden else "দেখাও / Show")

    eye = tk.Button(row, text="দেখাও / Show", command=toggle, padx=12, pady=8)
    eye.pack(side="right", padx=(10, 0))
    text_block("পাসওয়ার্ডটা শুধু এই PC-তেই sudo-তে যাবে — Tailscale আর দরকারি "
               "প্যাকেজ বসানোর জন্য। ফাইলে, লগে, config-এ লেখা হবে না, "
               "সহকারীর কাছে পাঠানোও হবে না। খালি রাখলে দরকার পড়লে পরে "
               "আবার চাইবে।  Local sudo only, never stored or sent.",
               9, MUTED, pady=(6, 0))

    # Ubuntu really has four boxes.  Windows has a fifth ("no password /
    # PIN or Microsoft account") because there the password is only proof
    # the owner is sitting at the PC; here sudo either works or it does not,
    # so inventing that box would be a pretend feature.
    section("আপনার পছন্দ — ৪টা ঘর  /  YOUR CHOICES")
    text_block("প্রথম তিনটা default বন্ধ; না বুঝলে বন্ধই রাখুন, সেটাই নিরাপদ।",
               9, MUTED, pady=(0, 6))
    choices = {}

    def check(key, label, why, consent=False):
        card = tk.Frame(frame, bg=TINT if consent else CARD,
                        highlightbackground=EMERALD if consent else BORDER,
                        highlightthickness=1)
        card.pack(fill="x", padx=28, pady=(6, 6))
        variable = tk.BooleanVar(value=False)
        choices[key] = variable
        tk.Checkbutton(card, text=label, variable=variable, bg=card.cget("bg"),
                       anchor="w", justify="left", wraplength=560,
                       font=("TkDefaultFont", 11, "bold"),
                       activebackground=card.cget("bg"),
                       ).pack(fill="x", padx=14, pady=(12, 0))
        text_block(why, 9, MUTED, pady=(2, 12), parent=card, padx=38)

    check("allow_commands",
          "১। সহকারীকে command চালাতে দেওয়া / Allow commands",
          "বন্ধ থাকাই নিরাপদ, আর সেটাই স্বাভাবিক। চালু করলে সহকারী এই PC-তে "
          "যেকোনো command চালাতে পারবে — স্ক্রিন, মাউস, কিবোর্ড, ফাইলের জন্য "
          "এটা লাগে না। Off is the safe default.")
    check("auto_start",
          "২। লগইন করলে নিজে শুরু হবে / Start when I log in",
          "সাধারণ একটা autostart shortcut বসবে, জানালাটা চোখের সামনেই খুলবে, "
          "লুকানো কিছু নয়। যেকোনো সময় মুছে ফেলা যায়। "
          "A visible autostart entry, nothing hidden.")
    check("keep_awake",
          "৩। PC-কে ঘুমাতে না দেওয়া / Keep this PC awake",
          "PC ঘুমিয়ে গেলে বা স্ক্রিন লক হলে সহকারী কিছুই দেখতে পায় না। "
          "চালু করলে চার্জে থাকা অবস্থায় ঘুম আর স্ক্রিন-বন্ধ বন্ধ হবে "
          "(বিদ্যুৎ একটু বেশি খরচ হবে)।")
    check("consent",
          "৪। আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি",
          "আমার সহকারী আমার Tailscale নেটওয়ার্ক দিয়ে এই PC-র স্ক্রিন দেখতে, "
          "মাউস-কিবোর্ড চালাতে আর ফাইল নিতে-দিতে পারবে। জানালা বন্ধ করলেই "
          "বা Pause করলেই সঙ্গে সঙ্গে বন্ধ। "
          "I own this PC and I am turning this on myself.",
          consent=True)

    error = tk.Label(frame, text="", bg=PAPER, fg=ERROR, anchor="w",
                     justify="left", wraplength=600,
                     font=("TkDefaultFont", 11, "bold"))
    error.pack(fill="x", padx=28, pady=(12, 0))
    result = {}

    def complain(message):
        error.configure(text=message, bg=ERROR_BG, padx=14, pady=10)
        canvas.yview_moveto(1.0)

    def submit():
        if not choices["consent"].get():
            complain("আর একটা ঘর বাকি: ৪ নম্বরে টিক দিন — "
                     "“আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি”। "
                     "ওটা ছাড়া সেটআপ এগোবে না, আর এখনো কিছুই বদলানো হয়নি।")
            return
        result.update({
            "device_name": device.get().strip() or socket.gethostname(),
            "username": username.get().strip() or (os.environ.get("USER") or getpass.getuser()),
            "assistant_name": assistant.get().strip()[:80],
            "password": password.get(),
            "allow_commands": "yes" if choices["allow_commands"].get() else "no",
            "auto_start": "yes" if choices["auto_start"].get() else "no",
            "keep_awake": "yes" if choices["keep_awake"].get() else "no",
            "consent": "yes",
        })
        password.delete(0, "end")
        root.destroy()

    buttons = tk.Frame(frame, bg=PAPER)
    buttons.pack(fill="x", padx=28, pady=(18, 8))
    tk.Button(buttons, text="সেটআপ করো  /  Set up", command=submit,
              bg=EMERALD, fg="white", activebackground=DARK,
              activeforeground="white", relief="flat",
              font=("TkDefaultFont", 15, "bold"), padx=24, pady=15
              ).pack(side="left", fill="x", expand=True, padx=(0, 12))
    tk.Button(buttons, text="বাতিল / Cancel", command=root.destroy,
              relief="solid", borderwidth=1,
              font=("TkDefaultFont", 11), padx=18, pady=15).pack(side="right")
    text_block("Techseba  •  নিজের PC, নিজের সহকারী, চাবি আপনার হাতেই।",
               9, MUTED, pady=(8, 24))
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
        args = (sys.argv[2:] + ["", "", "", ""])[:4]
        raise SystemExit(final_window(*args))
    raise SystemExit(setup_form())
