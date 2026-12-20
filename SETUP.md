# Techseba Bridge — সেটআপ / Setup 🌉

# 🇧🇩 বাংলায়, সহজ করে

Techseba Bridge দিয়ে আপনার বিশ্বস্ত AI সহকারী (যেমন Ido) আপনার নিজের PC-তে
কাজ করতে পারে: স্ক্রিন দেখা, ক্লিক, টাইপ (বাংলাসহ), ব্রাউজার খোলা, ফাইল
আনা-পাঠানো। VNC, SSH চাবি, proxy — কিছুই হাতে সাজাতে হবে না।
**একটা ফাইলে ডাবল-ক্লিক, একটা ফর্ম, একটা কোড। ব্যস।**

## আগে যা লাগবে

১. PC-তে internet।
২. একটা **Tailscale** অ্যাকাউন্ট (ফ্রি) — সহকারী যে অ্যাকাউন্টে আছে,
   ঠিক সেই অ্যাকাউন্টটাই। Tailscale হলো আপনার নিজের গোপন নেটওয়ার্ক;
   এর বাইরে থেকে কেউ এই PC দেখতেই পাবে না।
৩. PC-টা আপনার নিজের হতে হবে, আর আপনাকেই বসে সেটআপ করতে হবে।

## ধাপ ১ — নামিয়ে নিন

১. যান [github.com/idoyoudocan/techseba-bridge](https://github.com/idoyoudocan/techseba-bridge)
২. সবুজ **Code** বোতাম → **Download ZIP**
৩. ZIP-টা খুলে (unzip করে) ফোল্ডারটা রাখুন, যেমন Desktop-এ।
   পুরো ফোল্ডারটাই লাগবে, একটা ফাইল আলাদা করে নয়।

## ধাপ ২ — Windows হলে

১. ফোল্ডারের ভেতরে `installer` ফোল্ডার খুলুন।
২. **`Install.bat`**-এ ডাবল-ক্লিক করুন। Administrator হিসেবে চালানোর
   দরকার নেই।
৩. Windows যদি মাঝে অনুমতি চায় (firewall-এর একটা নিয়মের জন্য, বা
   Tailscale বসানোর সময়), **Yes** চাপুন। Python-এর firewall প্রশ্ন
   এলে **Allow access**।
৪. বাকি সব নিজে নিজে হবে: Tailscale আর Python না থাকলে অফিসিয়াল
   জায়গা থেকে বসবে, Desktop-এ shortcut আসবে।

## ধাপ ২ — Ubuntu হলে

১. ফোল্ডারের ভেতরে `installer` ফোল্ডার খুলুন।
২. **`Techseba-Bridge-Setup.desktop`**-এ ডাবল-ক্লিক করুন।
   (ডাবল-ক্লিকে না খুললে terminal-এ: `bash installer/install-ubuntu.sh`)
৩. বাকি সব নিজে নিজে হবে: Tailscale অফিসিয়াল পথে বসবে, দরকারি
   প্যাকেজ আসবে, Desktop-এ shortcut আসবে।

> **Wayland নিয়ে সৎ কথা:** Ubuntu-র নতুন Wayland পর্দায় একটা প্রোগ্রাম
> আরেকটাতে ক্লিক-টাইপ পাঠাতে পারে না, ওটা নিরাপত্তার জন্যই এমন। তখন
> সহকারী স্ক্রিন দেখতে আর ফাইল নিতে পারবে, ক্লিক-টাইপ নয়। পুরোটা
> চাইলে লগআউট করে লগইনের পর্দায় গিয়ার আইকনে চেপে **"Ubuntu on Xorg"**
> বেছে ঢুকুন। সেটআপ আবার লাগবে না।

## ধাপ ৩ — একটাই ফর্ম

সেটআপ শুরু হলেই একটা ফর্ম আসবে, বাংলা আর English দুটোতেই:

১. **PC-র নাম** — বসানোই থাকবে, চাইলে বদলান (যেমন "আমার দ্বিতীয় PC")।
২. **Username** — বসানো থাকবে।
৩. **এই PC-র পাসওয়ার্ড** — চোখের আইকনে দেখা-লুকানো যায়।
   এই পাসওয়ার্ড শুধু এই PC-তেই যাচাই হয় (Ubuntu-তে প্যাকেজ বসানোর
   sudo-তে লাগে), তারপর মুছে যায়। **কোথাও লেখা হয় না, সহকারীর কাছে
   পাঠানো হয় না।**
৪. তিনটা পছন্দ, সব default বন্ধ:
   - **Command চালাতে দেওয়া** — বন্ধই রাখুন, স্ক্রিন-মাউস-ফাইলের জন্য লাগে না।
   - **PC চালু হলে নিজে শুরু** — চাইলে টিক দিন, জানালাটা চোখের সামনেই খুলবে।
   - **PC-কে ঘুমাতে না দেওয়া** — PC ঘুমিয়ে গেলে সহকারী কিছুই দেখে না;
     চার্জে থাকলে এটা কাজের।
৫. **"আমি এই PC-র মালিক..."** ঘরে টিক দিন, এটা ছাড়া এগোবে না।
৬. **সেটআপ করো** বোতামে চাপুন।

## ধাপ ৪ — Tailscale-এ লগইন

মাঝপথে Tailscale-এর নিজের জানালা বা ব্রাউজারের পেজ খুলবে।
**সহকারী যে অ্যাকাউন্টে আছে, ঠিক সেই অ্যাকাউন্টেই লগইন করুন।**
অন্য অ্যাকাউন্ট হলে সহকারী এই PC দেখতেই পাবে না।
এই পাসওয়ার্ড আমরা নিই না, দেখিও না — লগইনটা Tailscale-এর নিজের পেজেই হয়।
লগইন শেষে সেটআপের জানালায় **OK** চাপুন।

## ধাপ ৫ — কোডটা সহকারীকে দিন

শেষে বড় করে দুটো জিনিস দেখাবে:

- **Tailscale IP** (যেমন 100.x.x.x)
- **Pairing code** — ১০ মিনিটের মধ্যে, একবারই কাজ করবে

**Copy** বোতামে চেপে লেখাটা সহকারীকে (Ido-কে) পাঠিয়ে দিন।
সে যুক্ত হয়ে গেলেই কাজ শেষ। কোডের সময় পেরিয়ে গেলে ভয় নেই,
Desktop-এর **Pair** shortcut-এ নতুন কোড আসবে।

## রোজের ব্যবহার

- কালো জানালাটা খোলা থাকলেই সহকারী কাজ করতে পারে, প্রতিটা কাজ
  ওখানে চোখের সামনে দেখা যায়।
- Desktop-এ চারটা shortcut: **Start** (চালু), **Pair** (নতুন কোড,
  পুরনোটা বাতিল), **Pause** (সঙ্গে সঙ্গে বন্ধ), **Resume** (আবার চালু)।

## বন্ধ করা

যেকোনো একটা করুন, সঙ্গে সঙ্গে বন্ধ:

১. কালো জানালাটা বন্ধ করে দিন, অথবা
২. **Pause** shortcut-এ ডাবল-ক্লিক করুন।

পুরোপুরি সরাতে: Windows-এ `installer/Uninstall.bat`,
Ubuntu-তে `bash installer/uninstall-ubuntu.sh`।

## সমস্যা হলে

- **সহকারী PC দেখতে পাচ্ছে না:** দুজন একই Tailscale অ্যাকাউন্টে তো?
  Tailscale Connected দেখাচ্ছে তো? কালো জানালাটা খোলা আছে তো?
- **কোড কাজ করছে না:** ১০ মিনিট পেরিয়ে গেছে হয়তো। জানালা বন্ধ করে
  **Pair** চালান, নতুন কোড পাঠান।
- **স্ক্রিন কালো বা লক:** PC ঘুমিয়ে গেলে বা লক হলে সহকারী দেখে না।
  জাগিয়ে লগইন করে রাখুন; চাইলে ফর্মে "ঘুমাতে না দেওয়া" টিক দিন।
- **Ubuntu-তে ক্লিক-টাইপ হচ্ছে না:** Wayland। উপরের মতো Xorg-এ ঢুকুন।
- **সেটআপ মাঝপথে থামল:** বার্তাটা পড়ুন, তারপর আবার চালান। অর্ধেক
  লুকানো কিছু থাকে না, আবার চালানো নিরাপদ।
- **winget নেই (Windows):** অফিসিয়াল পেজ নিজে খুলবে, সেখান থেকে
  বসিয়ে OK চাপলেই সেটআপ এগোবে।

> ⚠️ এটা দূর থেকে PC চালানোর সফটওয়্যার। শুধু নিজের PC-তে, বিশ্বস্ত
> সহকারীর জন্যই বসান। কোড ছোট রাখা হয়েছে ইচ্ছে করেই, পড়ে নিতে পারেন।

---

# 🇬🇧 In English, simply

Techseba Bridge lets an AI assistant you trust (like Ido) work on your own
PC: see the screen, click, type (Bengali included), open the browser, move
files. No VNC, no SSH keys, no proxy to set up by hand.
**One double-click, one form, one code. That's it.**

## What you need first

1. Internet on the PC.
2. A free **Tailscale** account — the same account your assistant is on.
   Tailscale is your own private network; outside it, nobody can even see
   this PC.
3. The PC must be yours, and you must be sitting at it for setup.

## Step 1 — Download

1. Go to [github.com/idoyoudocan/techseba-bridge](https://github.com/idoyoudocan/techseba-bridge)
2. Green **Code** button → **Download ZIP**
3. Unzip it somewhere, say the Desktop. You need the whole folder,
   not a single file.

## Step 2 — On Windows

1. Open the `installer` folder inside.
2. Double-click **`Install.bat`**. No need to run as administrator.
3. If Windows asks permission on the way (one firewall rule, or while
   installing Tailscale), press **Yes**. If it asks about Python and the
   firewall, choose **Allow access**.
4. Everything else is automatic: Tailscale and Python are installed from
   official sources if missing, and desktop shortcuts appear.

## Step 2 — On Ubuntu

1. Open the `installer` folder inside.
2. Double-click **`Techseba-Bridge-Setup.desktop`**.
   (If double-click doesn't run it, in a terminal:
   `bash installer/install-ubuntu.sh`)
3. Everything else is automatic: Tailscale from its official repository,
   the needed packages, desktop shortcuts.

> **Wayland, honestly:** Ubuntu's newer Wayland session deliberately stops
> one program sending clicks and typing to another. There the assistant
> can see the screen and move files, but not click or type. For everything,
> log out, press the gear icon on the login screen, choose
> **"Ubuntu on Xorg"**, and log in. No re-setup needed.

## Step 3 — The one form

Setup opens one form, in Bengali and English:

1. **Name of this PC** — pre-filled, change it if you like.
2. **Username** — pre-filled.
3. **This PC's password** — with a show/hide eye. It is checked on this PC
   only (on Ubuntu it is the `sudo` that installs packages), then discarded.
   **Never written anywhere, never sent to the assistant.**
4. Three choices, all off by default:
   - **Allow commands** — leave it off; screen, mouse and files don't need it.
   - **Start when I log in** — tick if you want it; the window still opens
     in plain sight.
   - **Keep this PC awake** — a sleeping PC is invisible to the assistant;
     useful while plugged in.
5. Tick **"I own this PC..."** — setup won't continue without it.
6. Press **Set up**.

## Step 4 — Sign in to Tailscale

On the way, Tailscale's own window or browser page opens.
**Sign in with the same account your assistant is on.** A different account
means the assistant cannot see this PC at all. We never take or see that
password — the sign-in happens on Tailscale's own page.
When done, press **OK** in the setup window.

## Step 5 — Give the code to your assistant

At the end, two things are shown big:

- **Tailscale IP** (like 100.x.x.x)
- **Pairing code** — works once, within 10 minutes

Press **Copy** and send that text to your assistant (Ido). Once they
connect, you're done. If the code expires, don't worry: the **Pair**
shortcut on the desktop makes a new one.

## Everyday use

- While the black window is open, the assistant can work, and every action
  is shown there in plain sight.
- Four desktop shortcuts: **Start**, **Pair** (new code, the old client is
  revoked), **Pause** (stop at once), **Resume**.

## Stopping it

Either one stops access immediately:

1. Close the black window, or
2. Double-click the **Pause** shortcut.

To remove it entirely: `installer/Uninstall.bat` on Windows,
`bash installer/uninstall-ubuntu.sh` on Ubuntu.

## If something goes wrong

- **The assistant can't see the PC:** Same Tailscale account on both sides?
  Does Tailscale say Connected? Is the black window open?
- **The code doesn't work:** It may be older than 10 minutes. Close the
  window, run **Pair**, send the new code.
- **Black or locked screen:** A sleeping or locked PC is invisible. Wake it
  and stay logged in; tick "keep awake" in the form if you like.
- **No clicking or typing on Ubuntu:** That's Wayland. Log in on Xorg, above.
- **Setup stopped halfway:** Read the message, then run it again. Nothing
  is left half-hidden; re-running is safe.
- **No winget (Windows):** The official download page opens by itself;
  install from there, press OK, and setup continues.

> ⚠️ This is remote-access software. Install it only on computers you own,
> for an assistant you trust. The code is small on purpose — read it.

MIT license. Built by **Techseba** (Md Imran Hossain) with Ido.
