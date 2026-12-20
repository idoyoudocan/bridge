# Techseba Bridge — সেটআপ / Setup 🌉

# 🇧🇩 বাংলায়, ধাপে ধাপে, সহজ করে

Techseba Bridge দিয়ে আপনার বিশ্বস্ত AI সহকারী (যেমন Ido) আপনার নিজের PC-তে
কাজ করতে পারে: স্ক্রিন দেখা, ক্লিক, টাইপ (বাংলাসহ), ব্রাউজার খোলা, ফাইল
আনা-পাঠানো। VNC, SSH চাবি, proxy — কিছুই হাতে সাজাতে হবে না।
**একটা ফাইলে ডাবল-ক্লিক, একটা ফর্ম, একটা কোড। ব্যস।**

কারিগরি জানা লাগবে না। এই গাইডে প্রতিটা ধাপে বলা আছে পর্দায় কী দেখবেন,
কোথায় চাপ দেবেন, আর আটকে গেলে কী করবেন। তাড়াহুড়া নেই — একটা ধাপ শেষ
করে তারপর পরেরটায় যান।

**ছবিটা মাথায় রাখুন, দুটো পাশ:**

1. **আপনার PC** — এখানে Techseba Bridge বসবে। একটাই আইকন থাকবে, আর
   ওটা খুললেই একটা সাধারণ জানালা-অ্যাপ — চালু, বন্ধ, Pause, নতুন কোড,
   অনুমতি, লগ, সব ওখানেই। রোজকার কাজে Terminal লাগবে না, কালো জানালাও
   না।
2. **আপনার AI সহকারী** — সে অন্য কোথাও চলে (তার নিজের কম্পিউটারে বা
   ক্লাউডে)।

মাঝখানের রাস্তাটা হলো **Tailscale** — আপনার নিজের গোপন নেটওয়ার্ক।
PC-টা internet-এ খোলা নয়; আপনার Tailscale নেটওয়ার্কের বাইরে থেকে কেউ
এই PC দেখতেই পাবে না। আর নেটওয়ার্কে থাকলেও সহকারী ঢুকতে পারবে শুধু
আপনি কোড দিলে, Bridge চালু থাকলে, আর আপনি যতটুকু অনুমতি দিয়েছেন
ততটুকুই।

---

> ## 🛑 Windows হলে সবার আগে এইটা — ZIP-টা Unblock করুন
>
> Internet থেকে নামানো ফাইলে Windows একটা অদৃশ্য চিহ্ন রাখে। ওই চিহ্ন
> থাকলে **Smart App Control** সেটআপের ফাইলটা (`Install.bat`) আটকে দিতে
> পারে — প্রথম আসল সেটআপে ঠিক এটাই হয়েছিল। সমাধান সহজ, আর
> **Smart App Control বন্ধ করার দরকার নেই, বন্ধ করবেনও না** (ওটা আপনার
> PC-র পাহারা)।
>
> ZIP নামানোর পর, খোলার (Extract করার) **আগে**:
>
> 1. নামানো **ZIP ফাইলটার** ওপর right-click করুন।
> 2. **Properties**-এ চাপ দিন।
> 3. **General** ট্যাবের একদম নিচে **Security** অংশে **Unblock** ঘরটা
>    দেখবেন — ওখানে **টিক দিন**।
> 4. **OK** চাপুন।
> 5. এবার ZIP-টা Extract করুন।
>
> Unblock ঘরটা না থাকলে কিছু করার নেই, পরের ধাপে যান — মানে ফাইলটায়
> ওই চিহ্ন নেই।
>
> আগেই Extract করে ফেলেছেন আর "Smart App Control blocked a file"
> দেখাচ্ছে? **Okay** চাপুন, তারপর মূল ZIP-টা উপরের মতো Unblock করে
> **আবার নতুন জায়গায় Extract করুন** — আগের খোলা ফোল্ডারটা নয়, ওর
> ফাইলে internet-এর চিহ্ন এখনো আছে। নতুন ফোল্ডার থেকে চালান।

---

## শুরু করার আগে

- PC-তে internet, আর PC-টা চার্জে লাগানো থাকলে ভালো।
- PC-টা **আপনার নিজের** হতে হবে, আর আপনাকেই বসে সেটআপ করতে হবে।
- আপনার AI সহকারীর সঙ্গে কথা বলার জায়গাটা খোলা রাখুন (চ্যাট, WhatsApp —
  যেখানে কথা বলেন)। শেষে কোডটা ওখানেই পাঠাতে হবে, আর কোডটা মাত্র
  **১০ মিনিট** কাজ করে। তাই সহকারীর পাশটা **আগে** তৈরি করে নিলে
  তাড়াহুড়া লাগে না।

## ধাপ ০ — Tailscale অ্যাকাউন্ট (ফ্রি), আর দুই পাশে একই অ্যাকাউন্ট

অ্যাকাউন্ট আগে থেকেই থাকলে এই ধাপের প্রথম অংশটা বাদ দিন।

1. যান [tailscale.com](https://tailscale.com) → **Get started** বা
   **Sign up**।
2. নতুন পাসওয়ার্ড বানাতে হবে না: **Google, Microsoft বা GitHub** —
   যেটা আপনার আছে, সেটা দিয়ে সাইন আপ করুন। ব্যক্তিগত ব্যবহারে ফ্রি,
   কার্ড লাগে না।
3. কোন অ্যাকাউন্ট দিয়ে খুললেন মনে রাখুন। একটু পরেই PC-তে ঠিক সেটা
   দিয়েই লগইন করতে হবে।

**দুই পাশে একই অ্যাকাউন্ট কেন লাগে?** Tailscale অ্যাকাউন্ট মানেই একটা
আলাদা গোপন নেটওয়ার্ক, যেন একটা বাড়ি। PC আর সহকারী একই বাড়িতে থাকলে
তবেই তারা একে অপরকে দেখতে পায়। অন্য অ্যাকাউন্ট মানে অন্য বাড়ি — সহকারী
আপনার PC খুঁজেই পাবে না, কোড যত ঠিকই হোক। সেটআপ আটকানোর সবচেয়ে সাধারণ
কারণ এটাই।

> আপনার Tailscale পাসওয়ার্ড সহকারীকে দেবেন না, কোথাও লিখবেনও না।
> লগইন সবসময় Tailscale-এর নিজের পেজেই হয়; Techseba Bridge ওটা দেখে না,
> নিতেও পারে না।

### সহকারীর পাশে কী লাগবে

এটা সহকারীর কাজ, আপনার নয় — তবু জেনে রাখুন, যাতে তাকে বলতে পারেন:

1. **সহকারীকেও আপনার Tailscale নেটওয়ার্কে থাকতে হবে।** কীভাবে, সেটা
   নির্ভর করে আপনার সহকারী কোথায় চলে তার ওপর:
   - কোনো কোনো সহকারীর নিজেরই Tailscale-এ যুক্ত হওয়ার ব্যবস্থা থাকে
     (যেমন Muse-এর Tailscale connect) — তাহলে ওই ব্যবস্থা দিয়েই
     আপনার অ্যাকাউন্টে যুক্ত হতে হয়।
   - সহকারী সাধারণ একটা কম্পিউটারে বা সার্ভারে চললে ওখানে Tailscale
     বসিয়ে **একই অ্যাকাউন্টে** লগইন করতে হয়।
   এই গাইড প্রতিটা সহকারীর বোতাম দেখাতে পারে না, আর আন্দাজে ভুয়া ধাপ
   লেখাও ঠিক নয়। সহকারীকে শুধু জিজ্ঞেস করুন: *"তুমি কি আমার Tailscale
   নেটওয়ার্কে আছো? না থাকলে তোমার ব্যবস্থা অনুযায়ী যুক্ত হয়ে নাও, আমি
   কোড পাঠাচ্ছি।"*
2. **Client** — এই একই প্রজেক্টেই আছে:
   [github.com/idoyoudocan/techseba-bridge](https://github.com/idoyoudocan/techseba-bridge)
   এর `client/bridge.py`। Python 3.10 বা নতুন হলেই চলে, বাড়তি কিছু
   বসাতে হয় না। এটা সহকারী নিজেই নামিয়ে নেবে; আপনার PC-তে ওটা চালানোর
   দরকার নেই।
3. সহকারী তৈরি বললে তবেই পরের ধাপে যান — কোডের ১০ মিনিট তখন আর চাপ
   মনে হবে না।

## ধাপ ১ — নামিয়ে নিন

1. যান [github.com/idoyoudocan/techseba-bridge](https://github.com/idoyoudocan/techseba-bridge)
2. সবুজ **Code** বোতাম → **Download ZIP**
3. **Windows হলে: উপরের লাল বাক্সটা আগে করুন** — ZIP-এ right-click →
   Properties → **Unblock** টিক → OK।
4. ZIP-টা খুলে (Extract / unzip করে) ফোল্ডারটা রাখুন, যেমন Desktop-এ।
   পুরো ফোল্ডারটাই লাগবে, একটা ফাইল আলাদা করে নয়।

## ধাপ ২ — সেটআপ চালু করুন

### Windows হলে

1. ফোল্ডারের ভেতরে `installer` ফোল্ডার খুলুন।
2. **`Install.bat`**-এ ডাবল-ক্লিক করুন। Administrator হিসেবে চালানোর
   দরকার নেই — Bridge আপনার নিজের লগইনের ভেতরেই চলে।
3. সেটআপের ফর্ম আসবে, আর পেছনে একটা জানালায় সেটআপের কাজের লেখা
   চলতে থাকবে — ওটা শুধু সেটআপের সময়ের, পরে আর আসবে না। Windows
   মাঝে অনুমতি চাইতে পারে (firewall-এর একটা নিয়মের জন্য, বা
   Tailscale বসানোর সময়) — **Yes** চাপুন। Python নিয়ে firewall-এর
   প্রশ্ন এলে **Allow access**।
4. বাকি সব নিজে নিজে হবে: Tailscale আর Python না থাকলে অফিসিয়াল
   জায়গা থেকে বসবে, আর শেষে Desktop আর Start menu-তে **একটাই
   "Techseba Bridge" আইকন** আসবে।

### Ubuntu হলে

1. ফোল্ডারের ভেতরে `installer` ফোল্ডার খুলুন।
2. **`Techseba-Bridge-Setup.desktop`**-এ ডাবল-ক্লিক করুন।
   (ডাবল-ক্লিকে না খুললে terminal খুলে লিখুন:
   `bash installer/install-ubuntu.sh`)
3. বাকি সব নিজে নিজে হবে: Tailscale অফিসিয়াল পথে বসবে, দরকারি
   প্যাকেজ আসবে (জানালাটার নিজের প্যাকেজও — Ubuntu-তে বাংলা ঠিক করে
   দেখানোর জন্য GTK, কারণ ওখানকার Tk-তে বাংলা অক্ষর ভেঙে যায়), আর
   শেষে Desktop আর app তালিকায় **একটাই "Techseba Bridge" আইকন**
   আসবে। প্যাকেজ বসতে কিছুক্ষণ লাগতে পারে — সেটআপের জানালায় লেখা
   চলতে থাকলে বুঝবেন কাজ হচ্ছে। ওই লেখার জানালাটা শুধু সেটআপের
   সময়ের; এরপর রোজকার কাজে Terminal লাগবে না।

> **Wayland নিয়ে সৎ কথা:** Ubuntu-র নতুন Wayland পর্দায় একটা প্রোগ্রাম
> আরেকটাতে ক্লিক-টাইপ পাঠাতে পারে না, ওটা নিরাপত্তার জন্যই এমন। তখন
> সহকারী স্ক্রিন দেখতে আর ফাইল নিতে পারবে, ক্লিক-টাইপ নয়। সেটআপ নিজেই
> এটা জানিয়ে দেবে। পুরোটা চাইলে লগআউট করে লগইনের পর্দায় গিয়ার আইকনে
> চেপে **"Ubuntu on Xorg"** বেছে ঢুকুন। সেটআপ আবার লাগবে না।

## ধাপ ৩ — একটাই ফর্ম

ফর্মের মাথায় তিনটা ধাপ দেখা যাবে: **১ ফর্ম → ২ Tailscale → ৩ কোড**।
আপনি এখন ১ নম্বরে।

1. **PC-র নাম** — বসানোই থাকবে, চাইলে বদলান (যেমন "আমার দ্বিতীয় PC")।
2. **Username** — বসানো থাকবে।
3. **সহকারীর নাম (ঐচ্ছিক)** — আপনার সহকারীকে যে নামে ডাকেন, যেমন Ido।
   খালি রাখলে জানালায় শুধু "আপনার AI সহকারী" লেখা থাকবে। এই অ্যাপে
   কারো নাম বসানো নেই — ওটা সবার PC-তেই চলে।

> **PC-র পাসওয়ার্ডের কোনো ঘর নেই, ইচ্ছে করেই।** Bridge আপনার লগইন করা
> session-এর ভেতরেই চলে, তাই যুক্ত হওয়ার জন্য PC-র পাসওয়ার্ড কোনোদিনই
> লাগেনি। আগের সংস্করণে শুধু "মালিক নিজে বসে আছেন কিনা" যাচাইয়ের জন্য
> একটা ঘর ছিল — প্রথম আসল সেটআপে Windows সঠিক পাসওয়ার্ডটাকেই ভুল বলল
> (PIN / Microsoft অ্যাকাউন্টে এমন হয়), আর পাসওয়ার্ড ছাড়াই সব হলো। তাই
> ঘরটা তুলে দেওয়া হয়েছে। **আসল তালা দুটোই ছিল, এখনো তাই:** আপনার নিজের
> Tailscale নেটওয়ার্ক (PC-টা internet-এ খোলা নয়) আর একবারের pairing
> code, তারপর 256-bit token — সঙ্গে নিচের সম্মতির ঘরটা। Ubuntu-তে প্যাকেজ
> বসাতে sudo লাগলে **Ubuntu নিজেই** terminal-এ চাইবে, শুধু তখনই; সব বসানো
> থাকলে পাসওয়ার্ডই লাগবে না। Windows-এ firewall-এর অনুমতি লাগলে Windows-এর
> নিজের জানালা আসবে। আমরা কোনো পাসওয়ার্ড দেখি না, রাখিও না।

তারপর টিকের ঘরগুলো — দুই জায়গাতেই ৪টা, নিচে হুবহু যা দেখবেন তাই লেখা।

### Windows-এ ৪টা ঘর

1. **"সহকারীকে command চালাতে দেওয়া"** — **বন্ধই রাখুন।** স্ক্রিন,
   মাউস, কিবোর্ড, ফাইলের জন্য লাগে না। চালু করলে সহকারী এই PC-তে
   যেকোনো command চালাতে পারবে; দরকার বুঝে পরে app-এর **অনুমতি**
   পাতা থেকে যেকোনো সময় দেওয়া বা তুলে নেওয়া যায়, সেটআপ আবার
   লাগবে না।
2. **"Windows চালু হলে নিজে শুরু হবে"** — চাইলে টিক দিন। PC চালু করে
   লগইন করলেই app-এর জানালাটা চোখের সামনে খুলবে, Bridge চালু
   অবস্থায়, লুকানো কিছু নয়। পরে মন বদলালে app-এর **সেটিংস** পাতায়
   একই সুইচ আছে।
3. **"PC-কে ঘুমাতে না দেওয়া"** — PC ঘুমিয়ে গেলে বা স্ক্রিন লক হলে
   সহকারী কিছুই দেখে না। চার্জে থাকলে এটা কাজের; বিদ্যুৎ একটু বেশি
   খরচ হবে।
4. **"আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি"** — **টিক দিতেই
   হবে**, এটা ছাড়া সেটআপ এগোবে না।

### Ubuntu-তে ৪টা ঘর

একই ৪টা ঘর। ঘরগুলো টিকের বদলে **হ্যাঁ/না** বাছাই
হিসেবেও আসতে পারে, জিনিস একই:

1. **"সহকারীকে command চালাতে দেওয়া"** — বন্ধই রাখুন, উপরের কারণেই।
2. **"লগইন করলে নিজে শুরু হবে"** — চাইলে হ্যাঁ; জানালা চোখের সামনেই
   খুলবে।
3. **"PC-কে ঘুমাতে না দেওয়া"** — চার্জে থাকলে কাজের।
4. **"আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি"** — হ্যাঁ দিতেই হবে।

শেষে বড় সবুজ **সেটআপ করো** বোতামে চাপ দিন। কিছু বাকি থাকলে ফর্মটাই
সহজ করে বলে দেবে কোনটা — ভুল হলে PC-তে কিছুই বদলায় না।

## ধাপ ৪ — Tailscale-এ লগইন

মাঝপথে Tailscale-এর নিজের জানালা (Windows) বা ব্রাউজারের পেজ (Ubuntu)
খুলবে।

1. **সহকারী যে অ্যাকাউন্টে আছে, ঠিক সেই অ্যাকাউন্টেই লগইন করুন** —
   ধাপ ০-তে যেটা খুলেছিলেন। অন্য অ্যাকাউন্ট হলে সহকারী এই PC দেখতেই
   পাবে না।
2. লগইনটা Tailscale-এর নিজের পেজেই হয়। এই পাসওয়ার্ড আমরা নিই না,
   দেখিও না।
3. হয়ে গেলে Tailscale **Connected** দেখাবে, আর PC-টা একটা ঠিকানা পাবে
   (100 দিয়ে শুরু)। সেটআপের জানালায় **OK** চাপুন, বাকিটা নিজে এগোবে।

আগে থেকেই Tailscale connected থাকলে এই ধাপটা চুপচাপ পেরিয়ে যাবে।

## ধাপ ৫ — "port দখল" জানালা এলে (না-ও আসতে পারে)

Port হলো PC-র একটা নম্বরওয়ালা দরজা। Bridge সাধারণত **8765** নম্বর
দরজা ব্যবহার করে। অন্য কোনো প্রোগ্রাম আগে থেকে ওই দরজায় থাকলে Bridge
ওখানে চালু হতে পারে না — প্রথম আসল সেটআপে এটাও হয়েছিল। এখন সেটআপ
নিজেই ধরে ফেলে আর একটা জানালায় সহজ করে বলে দেয় **কে দখল করে আছে**
(প্রোগ্রামের নাম আর নম্বর, জানা গেলে)। আপনার সামনে পছন্দ থাকবে:

- **Bridge নিজেই আগে থেকে চলছে বললে:** **Techseba Bridge app-টা খুলে
  ভেতর থেকে Stop (Bridge বন্ধ করো) করুন**, তারপর **আবার চেষ্টা /
  Retry** চাপুন। শুধু জানালা বন্ধ করলেই হবে না — বন্ধ করতে গেলে ওটা
  জিজ্ঞেস করবে পেছনে চলতে থাকবে কিনা, আর চলতে থাকলে port দখলই
  থাকবে। একই PC-তে দুটো Bridge একসাথে চালানো নিরাপদ নয়। যেমন চলছে
  তেমনই রাখতে চাইলে **বাতিল** করুন।
- **অন্য প্রোগ্রাম বললে:** সবচেয়ে সহজ হলো **অন্য ফাঁকা port** বোতামটা
  (বোতামেই নতুন নম্বরটা লেখা থাকবে)। আইকন, firewall — সব জায়গায়
  ওই port-ই বসবে, আপনাকে কিছু মনে রাখতে হবে না; শুধু শেষের পুরো
  ঠিকানাটা (Address) সহকারীকে পাঠাবেন। চাইলে ওই প্রোগ্রামটা নিজে বন্ধ
  করে **আবার চেষ্টা**-ও করতে পারেন। সেটআপ আপনার অন্য প্রোগ্রাম কখনো
  নিজে বন্ধ করবে না — ওটা আপনার সিদ্ধান্ত।
- **বাতিল / Cancel:** Bridge বসানো বা চালু করা হবে না, port-এ যা চলছিল
  তাই চলবে। পরে আবার চালালেই হবে।

## ধাপ ৬ — কোডটা সহকারীকে দিন

সব ঠিক হলে **শেষ জানালাতেই** বড় করে দুটো জিনিস আসবে। কোড খুঁজতে অন্য
কোথাও যেতে হবে না, আর কোড খালি থাকলে সেটআপ "হয়ে গেছে" বলবেই না —
Bridge সত্যি চালু হয়েছে প্রমাণ পেলেই কেবল এই জানালা আসে।

- **Address** — যেমন `100.101.102.103:8765`। এটা IP **আর** port,
  দুটোই। Port বদলে থাকলে এখানেই ঠিক নম্বরটা থাকবে, তাই শুধু IP নয়,
  **পুরো Address-টাই** পাঠাবেন।
- **Pairing code** — যেমন `K7QX-4M2P`। **১০ মিনিটের মধ্যে, একবারই**
  কাজ করবে।

1. **Copy** বোতামে চাপ দিন — পুরো লেখাটা copy হয়ে যাবে।
2. সহকারীর সঙ্গে আপনার নিজের চ্যাটে paste করে পাঠিয়ে দিন।
   **সবার সামনে কোথাও পোস্ট করবেন না** — কোডটা আপনার PC-র একবারের চাবি।
3. কোডটা পাঠিয়ে এই শেষ জানালাটা বন্ধ করুন — **Techseba Bridge
   app-টা নিজেই খুলবে**, Bridge চালু অবস্থায়। এরপর থেকে সব ওই একটা
   জানালাতেই। কালো জানালা খোলা রাখার কিছু নেই; থামাতে চাইলে app-এর
   ভেতরে **Pause** বা **Bridge বন্ধ করো**।

কোডের সময় পেরিয়ে গেলে ভয় নেই: app-এর **অবস্থা** পাতায় **নতুন
pairing code** বোতামে চাপ দিলেই নতুন কোড আসবে — বড় করে, বাকি সময়
গোনাসহ, ঠিকানাসহ Copy করার বোতামসহ। মাঝপথে মন বদলালে **কোডটা
বন্ধ করো** চাপলেই ওই কোডে আর কেউ যুক্ত হতে পারবে না।

### সহকারী যুক্ত হলে কী দেখবেন

সহকারী তার পাশে client দিয়ে কোডটা ব্যবহার করবে (তার জন্য লেখা,
আপনার চালানোর দরকার নেই):

```bash
python3 client/bridge.py pair pc2 100.101.102.103:8765 K7QX-4M2P
```

হয়ে গেলে app-এর **অবস্থা** পাতায় **"কে যুক্ত আছে"**-র নিচে সহকারীর
নাম আর যুক্ত হওয়ার সময় দেখা যাবে (জানালাটা কয়েক সেকেন্ড পরপর নিজেই
অবস্থা দেখে নেয়), আর কোডটা আর খোলা থাকবে না — ওটা আর কারো কাজে
আসবে না। সহকারীকে বলুন স্ক্রিনটা দেখতে — সে দেখতে পেলেই বুঝবেন সব
ঠিক। এরপর সহকারী যা করবে, প্রতিটা কাজ app-এর **লগ** পাতায় মানুষের
ভাষায় লেখা থাকবে ("স্ক্রিনের ছবি নেওয়া হয়েছে", "ক্লিক করা হয়েছে")।
যা টাইপ করা হয়েছে বা গোপন চাবি, সেগুলো লগে থাকেই না।

## রোজের ব্যবহার — একটা আইকন, একটা জানালা

Desktop-এ (আর Windows-এর Start menu / Ubuntu-র app তালিকায়) **একটাই
"Techseba Bridge" আইকন**। ওটা খুললেই সব; Terminal লাগবে না। আগে চারটা
terminal shortcut ছিল (Start/Pair/Pause/Resume) — এখন আর বানানো হয়
না, পুরনো বসানোর থাকলে সেটআপ সেগুলো সরিয়েও দিয়েছে। জানালায় চারটা
পাতা:

- **অবস্থা** — Bridge **চলছে, থামানো আছে (Paused), না বন্ধ**, আর তাতে
  কী হয়, সহজ কথায়। ঠিকানা (IP আর port) Copy করার বোতামসহ, কে যুক্ত
  আছে আর কবে থেকে, শেষ কাজটা কী ছিল, সংস্করণ। বোতামগুলোও এখানেই:
  **Bridge চালু করো / Bridge বন্ধ করো**, **Pause করো / Pause তোলো
  (Resume)**, **নতুন pairing code** (বড় কোড, বাকি সময় গোনা, Copy,
  চাইলে মাঝপথে কোড বন্ধ), আর **যুক্ত হওয়া বাতিল করো** — বাতিল করলে
  সহকারী আর আসতে পারবে না, নতুন কোড ছাড়া কেউই না। "চলছে" লেখা হয়
  শুধু Bridge সত্যি সাড়া দিলে; চালু না হলে কারণটাই দেখাবে, আন্দাজে
  "হয়ে গেছে" নয়। সাবধান একটাই: নতুন কোডে নতুন জোড়া লাগলেই
  **আগের জোড়াটা বাতিল** হয়ে যায় — একসঙ্গে একজনই থাকতে পারে, আর
  জানালাটা কোড বানানোর আগেই এটা বলে দেবে।
- **অনুমতি** — চারটা আলাদা সুইচ: **স্ক্রিন দেখা**, **মাউস আর
  কিবোর্ড**, **ফাইল**, **Command চালানো**। Command শুরুতে বন্ধ, আর
  চালু করতে গেলে জানালা আগে বুঝিয়ে জিজ্ঞেস করবে; বাকি তিনটা চালু
  থাকে, আপনি বন্ধ না করলে। Bridge চলা অবস্থায় সুইচ বদলালে **সঙ্গে
  সঙ্গেই** কাজ করবে — সহকারীকে পরিষ্কার বলে দেওয়া হবে কোন সুইচটা
  বন্ধ; Bridge বন্ধ থাকলে বদলটা পরের চালুতে কাজ করবে, জানালায়
  লেখাও থাকবে। একটা খুঁটিনাটি: নাম ধরে বোতামে ক্লিক করতে স্ক্রিন
  আর মাউস-কিবোর্ড **দুটোই** লাগে, কারণ বোতামটা খোঁজা মানেই স্ক্রিন
  পড়া — স্ক্রিন বন্ধ রেখে ওই পথে দেখে নেওয়া যাবে না।
- **লগ** — সহকারী এই PC-তে যা যা করেছে, মানুষের ভাষায়, নতুনটা আগে।
  আপনার নিজের PC-তেই থাকে, বাইরে কোথাও যায় না।
- **সেটিংস** — লগইন করলে নিজে চালু হবে কিনা তার সুইচ, এই PC-র নাম,
  সহকারীর নাম (ঐচ্ছিক), ভাষা **বাংলা/English** (মনে থাকবে), **নতুন
  সংস্করণ আছে কিনা দেখো**, সাহায্য, আর **Bridge সরিয়ে ফেলো
  (Uninstall)** বোতাম।

আরও দুটো কথা, সৎভাবে:

- **জানালা বন্ধ করতে গেলে, Bridge চললে, জিজ্ঞেস করবে:** পেছনে চলতে
  থাকবে, নাকি Bridge-ও বন্ধ হবে, নাকি বাতিল। ভুলে জানালা বন্ধ করায়
  কিছু লুকিয়ে চলতেও থাকবে না, থেমেও যাবে না।
- **Tray-তে (ঘড়ির পাশে) ছোট আইকন নেই।** তাই "পেছনে চলতে থাক" বাছলে
  মনে করানোর মতো কিছু পর্দায় থাকে না — ওই একটা আইকন আবার খুললেই
  অবস্থা দেখতে পাবেন, থামাতেও পারবেন। সন্দেহ হলে খুলে দেখে নিন।
- PC বন্ধ, ঘুমন্ত বা লক থাকলে সহকারী কাজ করতে পারে না — ওটা ইচ্ছে
  করেই এমন। Auto-start চালু থাকলে লগইন করলেই জানালাটা নিজে খুলবে,
  চোখের সামনে।

## বন্ধ করা

App-এর **অবস্থা** পাতা থেকে, যেকোনো একটা — সঙ্গে সঙ্গে:

1. **Pause করো** — Bridge চলতেই থাকে, কিন্তু সহকারী কিছুই দেখতে বা
   করতে পারে না, স্ক্রিন দেখাও না। আবার দিতে **Pause তোলো (Resume)**।
   একটুক্ষণের জন্য থামাতে এটাই সহজ।
2. **Bridge বন্ধ করো** — পুরোপুরি বন্ধ, কেউ এই PC-তে আসতে পারবে না।
   আবার **Bridge চালু করো** চাপলেই চলবে, নতুন কোড লাগবে না, জোড়া
   মনে থাকে।

জোড়াটাই শেষ করে দিতে চাইলে **যুক্ত হওয়া বাতিল করো**। আর শুধু একটা
কাজ থামাতে চাইলে **অনুমতি** পাতার সুইচ — যেমন ফাইল বন্ধ, বাকি সব চলুক।

## নতুন সংস্করণ নেওয়া (আপডেট)

App নিজে নিজে আপডেট হয় না, ইচ্ছে করেই। **সেটিংস → নতুন সংস্করণ আছে
কিনা দেখো** শুধু GitHub থেকে সংস্করণ-নম্বরটা পড়ে জানিয়ে দেয় —
কিছু নামায়ও না, বসায়ও না। নেওয়ার সিদ্ধান্ত আপনার। নিতে চাইলে:

1. App খুলে **Bridge বন্ধ করো** করুন। (না করলেও installer নিজেই
   বলবে আগে Stop করতে — একই PC-তে দুটো Bridge চালাবে না।)
2. ধাপ ১-এর মতো নতুন ZIP নামান — **Windows হলে আবার Unblock**, তারপর
   নতুন জায়গায় Extract — আর installer চালান।
3. **ফর্মটা আবার আসবে।** নিচের "কী থাকে, কী আবার" পড়ে ঘরগুলো বাছুন।
4. শেষে আগের মতোই একটা কোডের জানালা আসবে, কারণ সেটআপ প্রমাণ ছাড়া
   "হয়ে গেছে" বলে না। **জোড়া বদলাতে না চাইলে কোডটা কাউকে দেবেন না**
   — ১০ মিনিটে ওটা নিজেই বন্ধ হয়ে যাবে, আর আগের জোড়াটাই চলতে
   থাকবে। জানালা বন্ধ করলেই নতুন app খুলবে।

**যা যেমন ছিল তেমনই থাকবে:** সহকারীর জোড়া (নতুন কোড ব্যবহার না
করলে), **অনুমতি পাতার স্ক্রিন / মাউস-কিবোর্ড / ফাইল সুইচ**, ভাষা,
আর পুরো লগ। Pause দেওয়া থাকলে installer চুপিচুপি খুলবে না —
জিজ্ঞেস করবে Pause তুলে শেষ করবে কিনা।

**যা ফর্মে আবার বাছতে হবে:** ফর্মের ঘরগুলো আগের বাছাই মনে রেখে আসে
না, সব বন্ধ থেকে শুরু হয়। তাই **command** আর **লগইনে নিজে চালু**
আগে চালু থাকলেও, এইবার টিক না দিলে বন্ধ হয়ে যাবে / autostart সরে
যাবে (পরে app-এর অনুমতি আর সেটিংস পাতা থেকে এক চাপেই ফেরানো যায়)।
"ঘুমাতে না দেওয়া" চাইলে আবার টিক দিন। PC-র নাম আর সহকারীর নাম ফর্মে
যা দেবেন তাই বসবে — সহকারীর নাম খালি রাখলে আগের নামটা মুছে জানালায়
শুধু "আপনার AI সহকারী" থাকবে।

**Port নিয়ে একটা সৎ কথা:** installer প্রতিবার সাধারণ port 8765
থেকেই শুরু করে। আগেরবার port বদলে থাকলে (ধাপ ৫) আর এবার 8765 ফাঁকা
থাকলে, Bridge 8765-এই বসবে — মানে **ঠিকানাটা বদলে যাবে**। শেষ
জানালার পুরো Address-টা সহকারীকে জানিয়ে দিন; সে ঠিকানা বদলে নেবে,
নয়তো ওই কোড দিয়েই আবার জোড়া লাগাবে (তাতে পুরনো চাবিটা বাতিল হয়ে
নতুনটাই চলবে, ক্ষতি নেই)।


## PC থেকে সম্পূর্ণ মুছে ফেলা

সবচেয়ে সহজ পথ দুই জায়গাতেই এক: **app-এর সেটিংস পাতা → Bridge
সরিয়ে ফেলো (Uninstall)**। জানালা আগে জিজ্ঞেস করবে সত্যিই সরাবেন
কিনা, তারপর uninstaller নিজের জানালায় খুলবে — সরানোর সময় কী কী
সরছে, প্রতিটা লাইন চোখের সামনে থাকা উচিত, তাই ওই একটা জায়গায়
লেখার জানালা আসে। App খুলছে না বলেই সরাতে চাইলে নিচের হাতের পথও
আছে।

### Windows

1. App-এর **সেটিংস → Bridge সরিয়ে ফেলো (Uninstall)**, তারপর
   নিশ্চিত করুন। চলন্ত Bridge আর app জানালা uninstaller নিজেই আগে
   থামাবে, আপনার অজান্তে কিছু মারবে না, আর port দখল করে থাকা অন্য
   প্রোগ্রামকে ছোঁবেই না।
   হাতে করতে চাইলে: নামানো ফোল্ডারের `installer` ফোল্ডার থেকে
   **`Uninstall.bat`**-এ ডাবল-ক্লিক করুন। ফোল্ডারটা মুছে ফেলে থাকলে
   আবার নামিয়ে নিন (ধাপ ১, Unblock-সহ)।
2. Windows একবার অনুমতি চাইতে পারে (firewall-এর নিয়মটা সরাতে) — **Yes**।
3. সম্পূর্ণ মোছার জানালা এলে **"হ্যাঁ, সম্পূর্ণ মুছে ফেলো"** বলুন।
   ওতেই সহকারীর জোড়াটা সত্যি বাতিল হয়।

**যা যা মুছবে:** Desktop আর Start menu-র একটা আইকন (পুরনো বসানোর
চারটা terminal shortcut এখনো থাকলে সেগুলোও), Windows চালুর সঙ্গে
নিজে শুরুর shortcut, firewall-এর নিয়ম, প্রোগ্রামের ফাইল, আর হ্যাঁ
বললে সেটিংস (config), জোড়ার token আর লগ। ঘুম বন্ধ করে থাকলে সেটাও
আগের মতো করে দেওয়ার কথা উঠবে। শেষে একটা জানালায় লেখা থাকবে ঠিক কী
কী সরল, আর কিছু সরানো না গেলে তাও। **Tailscale আর Python থাকবে** —
ওগুলো আলাদা, অন্য কাজেও লাগতে পারে।

### Ubuntu

1. App-এর **সেটিংস → Bridge সরিয়ে ফেলো (Uninstall)**, তারপর
   নিশ্চিত করুন। Uninstaller একটা terminal জানালায় খুলবে, যাতে কী
   সরছে সব দেখা যায়; চলন্ত Bridge আর app জানালা ও নিজেই আগে থামাবে।
   হাতে করতে চাইলে: terminal খুলে নামানো ফোল্ডার থেকে চালান
   `bash installer/uninstall-ubuntu.sh`
2. ufw-র নিয়ম সরাতে sudo পাসওয়ার্ড চাইতে পারে — terminal-এই দিন।
3. **"সব মুছব? [Y/n]"** এলে শুধু Enter চাপুন। Default-ই সম্পূর্ণ মোছা;
   `n` বললেই কেবল সেটিংস আর লগ রয়ে যাবে।

**যা যা মুছবে:** Desktop আর app তালিকার একটা আইকন (পুরনো বসানোর
terminal shortcut এখনো থাকলে সেগুলোও), autostart, ufw-র নিয়ম
(শুধু Tailscale-এর দিকেরটা), প্রোগ্রামের ফাইল, config, জোড়ার token,
PAUSED আর লগ। স্ক্রিন আর ঘুমের সময় বদলে থাকলে আগের মতো করে দেবে।
শেষে যাচাই করেও বলবে কিছু রয়ে গেল কিনা। **Tailscale, xdotool, scrot
থাকবে** — সাধারণ প্যাকেজ বলে।

### Tailscale-ও সরাতে চাইলে (আলাদা কাজ)

Bridge মুছলেই সহকারীর ঢোকা শেষ; Tailscale রাখা না-রাখা আপনার ইচ্ছে।
সরাতে চাইলে এই ক্রমে করুন:

1. **আগে লগআউট:** Windows-এ Tailscale-এর আইকনে right-click করে
   লগআউট; Ubuntu-তে `sudo tailscale logout`।
2. **তারপর অ্যাপটা মুছুন:**
   - Windows: **Settings → Apps → Installed apps → Tailscale →
     Uninstall**।
   - Ubuntu: `sudo apt remove tailscale` এবং
     `sudo rm -f /etc/apt/sources.list.d/tailscale.list`
3. **শেষে অ্যাকাউন্ট থেকেও PC-টা সরান:** [tailscale.com](https://tailscale.com)-এ
   লগইন করে **Admin console → Machines**, এই PC-টার পাশের মেনু থেকে
   **Remove / Delete**। না হলে অ্যাকাউন্টে ওর নামটা রয়েই যাবে, যদিও
   PC-তে আর কিছু নেই।

সহকারীর পাশেও বলুন জোড়াটা ভুলে যেতে (`bridge.py forget`) — আপনার
PC-তে token মুছে যাওয়ার পর ওই জোড়া এমনিতেই আর কাজ করবে না, তবু
পরিষ্কার থাকা ভালো।

## সমস্যা হলে

- **"Smart App Control blocked a file" (Windows):** **Okay** চাপুন
  (Smart App Control বন্ধ করবেন না)। মূল ZIP-টা Unblock করে (গাইডের
  শুরুর লাল বাক্স) আবার নতুন জায়গায় Extract করুন — আগের খোলা
  ফোল্ডারটা নয় — তারপর নতুন ফোল্ডার থেকে `Install.bat` চালান।
- **PC-র পাসওয়ার্ড কোথায় দেব?** কোথাও না — ঘরই নেই। PIN, Microsoft
  অ্যাকাউন্ট, পাসওয়ার্ড ছাড়া PC, সব একইভাবে চলবে। তালা Tailscale আর
  একবারের pairing code।
- **sudo হচ্ছে না (Ubuntu):** প্যাকেজ/Tailscale বসানোর সময় Ubuntu নিজে
  terminal-এ যে পাসওয়ার্ড চায়, সেটা মেলেনি, নয় এই user admin নয়।
  Ubuntu-তে প্রথম user-টাই admin — সেই user দিয়ে লগইন করে আবার চালান।
  সব বসানো আর connected থাকলে sudo-ই চাওয়া হবে না।
- **"port দখল" জানালা:** ধাপ ৫ দেখুন। অন্য প্রোগ্রাম হলে **অন্য ফাঁকা
  port**-ই সবচেয়ে সহজ; Bridge নিজে চললে app খুলে ভেতর থেকে **Stop**
  করে আবার চেষ্টা — শুধু জানালা বন্ধ করলে ওটা পেছনে চলতেও থাকতে পারে।
- **শেষ জানালায় কোড নেই / "শেষ হয়নি" বলছে:** মানে Bridge সত্যি চালু
  হয়েছে প্রমাণ পাওয়া যায়নি, তাই ইচ্ছে করেই কোড দেখানো হয়নি। অন্য
  কোথাও কোড খুঁজবেন না। Bridge-এর জানালায় কারণটা লেখা থাকবে; ঠিক করে
  installer আবার চালান — আবার চালানো নিরাপদ, শুধু ফর্মের ঘরগুলো
  আবার বাছতে হবে (উপরে "নতুন সংস্করণ নেওয়া" দেখুন)।
- **সহকারী PC দেখতে পাচ্ছে না:** এই ক্রমে দেখুন — ১) দুজন **একই**
  Tailscale অ্যাকাউন্টে তো? ২) দুই পাশেই Tailscale **Connected** তো?
  ৩) App খুলে দেখুন — **চলছে** লেখা আছে তো, Pause করা নেই তো?
  ৪) শুধু IP নয়, **পুরো Address (IP:port)** পাঠিয়েছেন তো? আপডেটের
  পর port বদলে থাকতে পারে, app-এর অবস্থা পাতার ঠিকানাটাই ঠিক।
  ৫) কোডটা ১০ মিনিটের ভেতরের তো?
- **সহকারী বলছে অনুমতি নেই / স্ক্রিন বা ফাইল বন্ধ:** app-এর **অনুমতি**
  পাতায় ওই সুইচটা বন্ধ আছে। ওটা আপনারই সুইচ — চাইলে চালু করুন,
  সঙ্গে সঙ্গেই কাজ করবে। স্ক্রিন বন্ধ থাকলে নাম ধরে ক্লিকও চলবে না,
  কারণ বোতাম খোঁজা মানেই স্ক্রিন পড়া।
- **জানালা বন্ধ করে ফেলেছি, Bridge কি চলছে?** Tray আইকন নেই, তাই
  পর্দায় দেখে বোঝার উপায় নেই — ওই একটা আইকন আবার খুলুন, অবস্থা
  পাতাই বলে দেবে। বন্ধ করার সময় জানালা জিজ্ঞেস করেছিল পেছনে চলতে
  থাকবে কিনা; মনে না থাকলে খুলে দেখাই ঠিক পথ।
- **কোড কাজ করছে না:** ১০ মিনিট পেরিয়ে গেছে, বা কয়েকবার ভুল চেষ্টায়
  বন্ধ হয়ে গেছে। App-এর **অবস্থা** পাতা থেকে **নতুন pairing code**
  বানিয়ে পাঠান। মনে রাখবেন নতুন জোড়া লাগলে আগেরটা বাতিল।
- **স্ক্রিন কালো বা লক:** PC ঘুমিয়ে গেলে বা লক হলে সহকারী দেখে না।
  জাগিয়ে লগইন করে রাখুন; চাইলে ফর্মে "ঘুমাতে না দেওয়া" দিন।
- **Ubuntu-তে ক্লিক-টাইপ হচ্ছে না, স্ক্রিন দেখা যাচ্ছে:** Wayland।
  লগআউট করে লগইনের পর্দায় গিয়ারে চেপে **"Ubuntu on Xorg"** বেছে ঢুকুন।
- **Command চলছে না:** ওটা default বন্ধ, ইচ্ছে করেই। সত্যি দরকার হলে
  app-এর **অনুমতি** পাতায় **Command চালানো** সুইচটা চালু করুন —
  জানালা আগে বুঝিয়ে জিজ্ঞেস করবে। বুঝে দিন, ওটা সবচেয়ে বড় অনুমতি,
  আর স্ক্রিন-মাউস-ফাইলের জন্য ওটা লাগেই না।
- **winget নেই (Windows):** অফিসিয়াল পেজ নিজে খুলবে, সেখান থেকে বসিয়ে
  OK চাপলেই সেটআপ এগোবে।
- **সেটআপ মাঝপথে থামল:** বার্তাটা পড়ুন, তারপর আবার চালান। অর্ধেক
  লুকানো কিছু থাকে না, আবার চালানো নিরাপদ, আর যা বসে গেছে তা আবার
  বসবে না। ফর্মের ঘরগুলো শুধু আবার বাছতে হবে।
- **লগইন করলেই জানালা খুলছে, চাই না:** app-এর **সেটিংস** পাতায়
  **লগইন করলে নিজে চালু হবে** সুইচটা বন্ধ করে দিন — autostart সরে
  যাবে, installer আবার লাগবে না।
- **Ubuntu-তে বাংলা ভাঙা দেখাচ্ছে:** জানালাটা GTK-তে খোলার কথা, ওতেই
  বাংলা ঠিক থাকে; ভাঙা মানে GTK পাওয়া যায়নি বলে Tk fallback খুলেছে।
  `sudo apt install python3-gi gir1.2-gtk-3.0` বসিয়ে app আবার খুলুন।

> ⚠️ এটা দূর থেকে PC চালানোর সফটওয়্যার। শুধু নিজের PC-তে, বিশ্বস্ত
> সহকারীর জন্যই বসান। কোড ছোট রাখা হয়েছে ইচ্ছে করেই, পড়ে নিতে পারেন।

---


# 🇬🇧 In English, step by step, simply

Techseba Bridge lets an AI assistant you trust (like Ido) work on your own
PC: see the screen, click, type (Bengali included), open the browser, move
files. No VNC, no SSH keys, no proxy to set up by hand.
**One double-click, one form, one code. That's it.**

You don't need to be technical. Every step says what you will see, what to
press, and what to do if you get stuck. No hurry — finish one step, then
the next.

**Keep the picture in mind, two sides:**

1. **Your PC** — Techseba Bridge is installed here. There is one icon,
   and opening it gives you an ordinary windowed app — start, stop,
   Pause, a new code, permissions, the log, all in there. Everyday use
   needs no terminal and no black window.
2. **Your AI assistant** — running somewhere else (its own computer, or
   the cloud).

The road between them is **Tailscale**, your own private network. The PC is
never open to the internet; outside your Tailscale network nobody can even
see it. And even on the network, the assistant gets in only if you give it
a code, only while the bridge is running, and only as far as the
permissions you gave.

---

> ## 🛑 On Windows, this first — Unblock the ZIP
>
> Windows puts an invisible mark on files downloaded from the internet.
> With that mark present, **Smart App Control** may block the setup file
> (`Install.bat`) — exactly what happened on the first real setup. The fix
> is easy, and **do not turn Smart App Control off**; it is guarding your PC.
>
> After downloading the ZIP, **before** extracting it:
>
> 1. Right-click the downloaded **ZIP file**.
> 2. Press **Properties**.
> 3. At the very bottom of the **General** tab, under **Security**, tick
>    **Unblock**.
> 4. Press **OK**.
> 5. Now extract the ZIP.
>
> If there is no Unblock box, there is nothing to do — the file has no mark.
>
> Already extracted, and seeing "Smart App Control blocked a file"? Press
> **Okay**, Unblock the original ZIP as above, and **extract it again
> somewhere new** — not the folder you already extracted, whose files still
> carry the internet mark. Run setup from the new folder.

---

## Before you start

- Internet on the PC; plugged into power is a good idea.
- The PC must be **yours**, and you must be sitting at it.
- Keep the chat with your AI assistant open. At the end you will send it a
  code, and the code works for only **10 minutes** — so getting the
  assistant's side ready **first** means no rushing later.

## Step 0 — A Tailscale account (free), the same one on both sides

Already have an account? Skip the first part.

1. Go to [tailscale.com](https://tailscale.com) → **Get started** or
   **Sign up**.
2. No new password to invent: sign up with **Google, Microsoft or GitHub**,
   whichever you have. Personal use is free, no card.
3. Remember which account you used. In a few minutes the PC must sign in
   with exactly that one.

**Why the same account on both sides?** A Tailscale account is one private
network — one house. The PC and the assistant can only see each other if
they are in the same house. A different account is a different house: the
assistant will not find your PC at all, however correct the code is. This
is the most common reason a setup gets stuck.

> Never give your Tailscale password to the assistant, or write it anywhere
> else. Sign-in always happens on Tailscale's own page; Techseba Bridge
> never sees it and cannot take it.

### What the assistant's side needs

This is the assistant's job, not yours — but know it, so you can ask:

1. **The assistant must be on your Tailscale network too.** How depends on
   where your assistant runs:
   - Some assistants have their own way to join Tailscale (Muse's Tailscale
     connect, for example) — use that, with your account.
   - An assistant on an ordinary computer or server needs Tailscale
     installed there, signed in to **the same account**.
   This guide cannot show every assistant's buttons, and inventing steps
   would be dishonest. Just ask yours: *"Are you on my Tailscale network?
   If not, join it your way — I am about to send you a code."*
2. **The client** — in this same project:
   [github.com/idoyoudocan/techseba-bridge](https://github.com/idoyoudocan/techseba-bridge),
   `client/bridge.py`. Python 3.10 or newer, nothing extra to install. The
   assistant downloads it itself; you never run it on your PC.
3. When the assistant says it is ready, carry on. The code's 10 minutes
   will not feel like pressure.

## Step 1 — Download

1. Go to [github.com/idoyoudocan/techseba-bridge](https://github.com/idoyoudocan/techseba-bridge)
2. Green **Code** button → **Download ZIP**
3. **On Windows: the red box at the top first** — right-click the ZIP →
   Properties → tick **Unblock** → OK.
4. Extract (unzip) it somewhere, say the Desktop. You need the whole
   folder, not a single file.

## Step 2 — Run setup

### On Windows

1. Open the `installer` folder inside.
2. Double-click **`Install.bat`**. No need to run as administrator — the
   bridge runs in your own signed-in session.
3. The setup form appears, with a window behind it showing setup's own
   lines as it works — that one is for setup only, and does not come back
   afterwards. Windows may ask permission on the way (one firewall rule,
   or while installing Tailscale) — press **Yes**. If it asks about
   Python and the firewall, choose **Allow access**.
4. Everything else is automatic: Tailscale and Python from official
   sources if missing, and at the end **one "Techseba Bridge" icon** on
   the desktop and in the Start menu.

### On Ubuntu

1. Open the `installer` folder inside.
2. Double-click **`Techseba-Bridge-Setup.desktop`**. (If double-click
   doesn't run it, in a terminal: `bash installer/install-ubuntu.sh`)
3. Everything else is automatic: Tailscale from its official repository,
   the needed packages (the window's own included — GTK on Ubuntu, so
   Bengali is drawn properly, because Tk there breaks it), and at the end
   **one "Techseba Bridge" icon** on the desktop and in the app list.
   Packages can take a while — text moving in the setup window means it
   is working. That text window is for setup only; afterwards, everyday
   use needs no terminal.

> **Wayland, honestly:** Ubuntu's newer Wayland session deliberately stops
> one program sending clicks and typing to another. There the assistant
> can see the screen and move files, but not click or type, and setup will
> tell you so itself. For everything, log out, press the gear icon on the
> login screen, choose **"Ubuntu on Xorg"**, and log in. No re-setup needed.

## Step 3 — The one form

The top of the form shows the three steps: **1 Form → 2 Tailscale →
3 Code**. You are on step 1.

1. **Name of this PC** — pre-filled, change it if you like.
2. **Username** — pre-filled.
3. **Your assistant's name (optional)** — whatever you call yours, like
   Ido. Left blank, the windows simply say "your AI assistant". Nobody's
   name is built into this app; it runs on everybody's PC.

> **There is no PC password box, on purpose.** The bridge runs inside your
> already signed-in session, so connecting never needed your PC password.
> An earlier version asked for it only as proof the owner was sitting
> there — and on the first real setup Windows rejected the owner's
> *correct* password (PIN / Microsoft accounts do that), while leaving it
> out worked. So the box is gone. **The real locks always were:** your own
> Tailscale network (this PC is never on the public internet) plus the
> one-time pairing code, then a 256-bit token — and the consent box below.
> On Ubuntu, if a package needs sudo, **Ubuntu itself** asks in the
> terminal, only then; if everything is installed, no password is asked
> at all. On Windows the firewall permission is Windows' own window. We
> never see or keep a password.

Then the tick boxes — four on both, exactly as you will see them.

### On Windows, four boxes

1. **Allow commands** — **leave it off.** Screen, mouse, keyboard and
   files don't need it. On means the assistant can run any command on this
   PC; you can turn it on or off any time later on the app's
   **Permissions** page, no re-setup needed.
2. **Start with Windows** — tick if you like. The app window still opens
   in plain sight when you log in, with the bridge running, nothing
   hidden. The same switch is on the app's **Settings** page if you
   change your mind.
3. **Keep this PC awake** — a sleeping or locked PC is invisible to the
   assistant. Useful while plugged in; uses a little more power.
4. **"আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি"** (I own this PC,
   and I am setting this up myself) — **you must tick this**, or setup will
   not continue.

### On Ubuntu, four boxes

The same four boxes. They may appear as **yes/no**
choices instead of ticks; same thing:

1. **Allow commands** — leave it off, for the reason above.
2. **Start when I log in** — yes if you like; the window opens in plain sight.
3. **Keep this PC awake** — useful while plugged in.
4. **I own this PC, and I am setting this up myself** — must be yes.

Then press the big green **Set up** button. If something is missing, the
form itself says what, simply — and nothing on the PC has changed.

## Step 4 — Sign in to Tailscale

On the way, Tailscale's own window (Windows) or browser page (Ubuntu) opens.

1. **Sign in with the same account your assistant is on** — the one from
   Step 0. A different account means the assistant cannot see this PC at all.
2. The sign-in happens on Tailscale's own page. We never take or see that
   password.
3. Tailscale will say **Connected**, and the PC gets an address starting
   with 100. Press **OK** in the setup window and the rest continues itself.

If Tailscale was already connected, this step passes quietly.

## Step 5 — If a "port in use" window appears (it may not)

A port is a numbered door on the PC. The bridge normally uses door **8765**.
If another program is already standing in that door, the bridge cannot
start there — this also happened on the first real setup. Setup now catches
it itself and tells you plainly **who is holding it** (the program's name
and number, when it can see them). Your choices:

- **If it says the bridge itself is already running:** **open the
  Techseba Bridge app and Stop it from inside**, then press **Retry**.
  Just closing the window is not enough — it asks whether the bridge
  should keep running in the background, and if it does, the port stays
  taken. Two bridges at once on one PC is not safe. To leave it as it
  is, press **Cancel**.
- **If it is another program:** the easiest choice is **the other free
  port** button (the new number is written on it). The icon, firewall,
  everything will carry that port, and you have nothing to remember — just
  send the assistant the full Address at the end. Or close that program
  yourself and press **Retry**. Setup will never close your other programs
  for you; that is your decision.
- **Cancel:** the bridge is not installed or started, and whatever was on
  the port keeps running. Run setup again whenever you like.

## Step 6 — Give the code to your assistant

When everything is right, the **final window itself** shows two things big.
You never hunt for the code anywhere else, and an empty code is never
called "done" — this window appears only once the bridge is proven running.

- **Address** — like `100.101.102.103:8765`. That is the IP **and** the
  port. If the port had to change, the right number is already here, so
  send the **whole Address**, not just the IP.
- **Pairing code** — like `K7QX-4M2P`. Works **once, within 10 minutes**.

1. Press **Copy** — the whole text is copied.
2. Paste it into your own chat with your assistant. **Never post it in
   public** — the code is a one-time key to your PC.
3. Send the code, then close this final window — **the Techseba Bridge
   app opens by itself**, with the bridge running. Everything from then
   on is in that one window. There is no black window to keep open; to
   stop anything, use **Pause** or **Stop the bridge** inside the app.

If the code expires, don't worry: press **New pairing code** on the
app's **Status** page — a big code, a live countdown, and a Copy button
for the address and code together. Changed your mind halfway? **Close
this code** and nobody can pair with it.

### What you will see when the assistant connects

The assistant uses the code with the client on its side (written for it;
you don't run this):

```bash
python3 client/bridge.py pair pc2 100.101.102.103:8765 K7QX-4M2P
```

The app's **Status** page will then show who is paired, and since when
(the window re-checks itself every few seconds), and the code is no
longer open — it is useless to anyone now. Ask the assistant to look at
the screen — if it can, everything works. From then on, everything the
assistant does is written on the app's **Log** page in plain words
("Took a picture of the screen", "Clicked"). Typed text and secret
keys were never in the log at all.

## Everyday use — one icon, one window

There is **one "Techseba Bridge" icon**, on the desktop (and in the
Windows Start menu / Ubuntu app list). Open it and everything is there;
no terminal. There used to be four terminal shortcuts
(Start/Pair/Pause/Resume) — they are not made any more, and setup removes
an earlier install's. The window has four pages:

- **Status** — whether the bridge is **running, paused or off**, and what
  that means, in plain words. The address (IP and port) with Copy, who is
  paired and since when, the last thing that happened, the version. The
  buttons are here too: **Start / Stop the bridge**, **Pause / Resume**,
  **New pairing code** (big code, live countdown, Copy, close the code
  early if you like), and **Cancel the pairing** — after that the
  assistant cannot come in, and nobody can without a new code. "Running"
  is only ever said once the bridge really answered; if it would not
  start, the window shows why, never an invented "done". One care: a new
  pairing **revokes the previous one** — only one assistant at a time,
  and the window says so before making the code.
- **Permissions** — four separate switches: **see the screen**, **mouse
  and keyboard**, **files**, **run commands**. Commands start off, and
  turning them on asks first, with the reason; the other three are on
  unless you turned them off. A switch flipped while the bridge runs
  takes effect **at once** — the assistant is told plainly which switch
  is off; flipped while it is off, it applies at the next start, and the
  window says so. One detail: clicking a button by name needs the screen
  **and** the mouse/keyboard, because finding the button reads the
  screen — with the screen off, that is not a way to look.
- **Log** — everything the assistant did on this PC, in plain words,
  newest first. It stays on your own PC and goes nowhere else.
- **Settings** — the start-at-login switch, this PC's name, your
  assistant's name (optional), language **বাংলা/English** (remembered),
  **Check for a new version**, help, and the **Uninstall** button.

Two more things, honestly:

- **Closing the window while the bridge runs always asks:** keep it
  running in the background, stop the bridge too, or cancel. Nothing
  keeps running because a window was closed by accident, and nothing
  stops by accident either.
- **There is no tray icon** (nothing by the clock). So if you choose
  "keep it running", nothing on screen reminds you — reopen the one icon
  to see the state and stop it. If in doubt, open it and look.
- PC off, asleep or locked means the assistant cannot work — deliberately.
  With auto-start on, the window opens by itself when you log in, in
  plain sight.

## Stopping it

From the app's **Status** page, either one, immediately:

1. **Pause** — the bridge keeps running, but the assistant can see and do
   nothing, screen included. **Resume** allows it again. The easy one for
   a short stop.
2. **Stop the bridge** — off completely; nobody can reach this PC. **Start
   the bridge** brings it back, no new code needed, the pairing is
   remembered.

To end the pairing itself, **Cancel the pairing**. To stop just one kind
of thing, use the **Permissions** switches — files off, everything else
as it was.

## Taking a new version (updating)

The app never updates itself, on purpose. **Settings → Check for a new
version** only reads one version number from GitHub and tells you — it
downloads and installs nothing. Taking a new version is your decision.
If you want it:

1. Open the app and **Stop the bridge**. (If you forget, the installer
   tells you to — it will not run two bridges on one PC.)
2. Download the new ZIP as in Step 1 — **on Windows, Unblock it again**,
   then extract somewhere new — and run the installer.
3. **The form comes again.** Read "what stays, what is asked again" below
   before choosing the boxes.
4. At the end there is a code window again, because setup never says
   "done" without proof. **If you do not want to change the pairing, give
   that code to nobody** — it closes by itself in 10 minutes and the old
   pairing keeps working. Close the window and the new app opens.

**What stays exactly as it was:** the assistant's pairing (unless the new
code is used), the **screen / mouse-and-keyboard / files switches** on
the Permissions page, the language, and the whole log. If the bridge was
paused, the installer does not quietly unpause it — it asks.

**What the form asks again:** the boxes do not remember your old choices;
they start off. So **commands** and **start at login**, even if they were
on, go off / the autostart entry is removed unless you tick them this
time (both are one press to restore, on the app's Permissions and
Settings pages). Tick "keep this PC awake" again if you want it. The PC's
name and the assistant's name become whatever the form says — leaving the
assistant's name blank removes the old one, and the windows go back to
"your AI assistant".

**One honest word about the port:** the installer starts from the usual
port 8765 every time. If your port had to change last time (Step 5) and
8765 is free now, the bridge will sit on 8765 — **the address changes**.
Tell your assistant the whole Address from the final window; it will
update the address, or pair again with that code (which revokes the old
key and leaves the new one working, no harm done).

## Removing it from the PC completely

The easiest way is the same on both: **the app's Settings page →
Uninstall the bridge**. The window asks whether you really mean it, then
the uninstaller opens in its own window — removing software is exactly
the moment every line of what is being removed should be in plain sight,
so that one place does show a text window. If the app will not open,
which may be why you are removing it, the by-hand way is below too.

### Windows

1. **Settings → Uninstall the bridge** in the app, then confirm. The
   uninstaller stops the running bridge and the app window first, kills
   nothing behind your back, and never touches another program holding
   the port.
   By hand instead: in the downloaded folder's `installer` folder,
   double-click **`Uninstall.bat`**. Deleted the folder? Download it
   again (Step 1, Unblock included).
2. Windows may ask permission once, to remove the firewall rule — **Yes**.
3. At the remove-everything window, **say yes, remove it completely**.
   That is what truly revokes the assistant's pairing.

**What goes:** the one icon on the desktop and in the Start menu (and an
earlier install's four terminal shortcuts, if any are still there), the
start-with-Windows shortcut, the firewall rule, the program files, and —
with your yes — the settings
(config), the pairing token and the log. Sleep timings setup changed are
put back or asked about. **Tailscale and Python stay**; they are separate,
and may be useful for other things.

### Ubuntu

1. **Settings → Uninstall the bridge** in the app, then confirm. The
   uninstaller opens in a terminal window so you can see everything it
   removes, and it stops the running bridge and the app window first.
   By hand instead: in a terminal, from the downloaded folder,
   `bash installer/uninstall-ubuntu.sh`
2. Removing the ufw rule may ask for your sudo password — type it in the
   terminal.
3. At **"সব মুছব? [Y/n]"** just press Enter. Complete removal is the
   default; only `n` keeps the settings and log.

**What goes:** the one icon on the desktop and in the app list (and an
earlier install's terminal shortcuts, if any are still there), the
autostart entry, the ufw
rule (the Tailscale-only one), the program files, config, the pairing
token, PAUSED and the log. Screen and sleep timings are put back as they
were, and at the end it checks and tells you if anything is left.
**Tailscale, xdotool and scrot stay** — ordinary packages.

### If you want Tailscale gone too (a separate job)

Removing the bridge already ends the assistant's access; keeping Tailscale
is your choice. To remove it, in this order:

1. **Log out first:** on Windows, right-click the Tailscale icon and log
   out; on Ubuntu, `sudo tailscale logout`.
2. **Then remove the app:**
   - Windows: **Settings → Apps → Installed apps → Tailscale → Uninstall**.
   - Ubuntu: `sudo apt remove tailscale` and
     `sudo rm -f /etc/apt/sources.list.d/tailscale.list`
3. **Finally remove the PC from the account:** sign in at
   [tailscale.com](https://tailscale.com), open **Admin console → Machines**,
   and **Remove / Delete** this PC from its menu. Otherwise its name stays
   in the account, even though nothing is left on the PC.

Tell the assistant to forget the pairing on its side too
(`bridge.py forget`). With the token deleted on your PC that pairing can
never work again anyway, but clean is better.

## If something goes wrong

- **"Smart App Control blocked a file" (Windows):** Press **Okay** (do not
  turn Smart App Control off). Unblock the original ZIP (the red box at the
  top), extract it again somewhere new — not the old folder — and run
  `Install.bat` from there.
- **Where do I type my PC password?** Nowhere — there is no box. PIN,
  Microsoft account, or no password at all, it works the same. The locks
  are Tailscale and the one-time pairing code.
- **sudo fails (Ubuntu):** The password Ubuntu itself asked for in the
  terminal didn't match, or this user is not an administrator. Ubuntu's
  first user is the administrator — log in as them and run it again. If
  everything is installed and connected, sudo is never asked for.
- **A "port in use" window:** See Step 5. Another program — the **other
  free port** is easiest. The bridge itself — open the app, **Stop** it
  from inside, and retry; just closing the window may leave it running
  in the background.
- **No code in the final window, or it says "not finished":** The bridge
  could not be proven running, so no code is shown on purpose. Don't hunt
  for one elsewhere. The bridge window says why; fix that and run the
  installer again — re-running is safe, only the form's boxes are
  chosen again (see "Taking a new version" above).
- **The assistant can't see the PC:** Check in this order — 1) **same**
  Tailscale account on both sides? 2) Tailscale **Connected** on both
  sides? 3) Open the app — does it say **running**, and not paused? 4) Did
  you send the **whole Address (IP:port)**, not just the IP? After an
  update the port may have changed; the address on the Status page is the
  true one. 5) Is the code inside its 10 minutes?
- **The assistant says a permission is off:** that switch is off on the
  app's **Permissions** page. It is your switch — turn it on if you want
  to, and it works at once. With the screen off, clicking by name will not
  work either, because finding a button reads the screen.
- **I closed the window — is the bridge still running?** There is no tray
  icon, so the screen will not tell you: reopen the one icon and the
  Status page will. The window did ask, when you closed it, whether to
  keep it running; if you don't remember, opening it is the right answer.
- **The code doesn't work:** Ten minutes passed, or a few wrong tries closed
  it. Make a **New pairing code** on the app's **Status** page and send
  that. Remember a new pairing revokes the old one.
- **Black or locked screen:** A sleeping or locked PC is invisible. Wake it
  and stay logged in; tick "keep awake" in the form if you like.
- **No clicking or typing on Ubuntu, but the screen shows:** That's Wayland.
  Log out, press the gear on the login screen, choose **"Ubuntu on Xorg"**.
- **Commands don't work:** They are off by default, deliberately. If you
  really need them, turn on **Run commands** on the app's **Permissions**
  page — the window explains and asks first. Knowingly: it is the biggest
  permission, and screen, mouse and files never need it.
- **No winget (Windows):** The official download page opens by itself;
  install from there, press OK, and setup continues.
- **Setup stopped halfway:** Read the message, then run it again. Nothing is
  left half-hidden, re-running is safe, and what is already installed is
  not installed again. Only the form's boxes are chosen again.
- **The window opens at every login and I don't want it:** Turn off
  **Start when I log in** on the app's **Settings** page — the autostart
  entry is removed, no re-installer needed.
- **Bengali looks broken on Ubuntu:** the window is meant to open in GTK,
  which shapes Bengali properly; broken letters mean GTK was not found and
  the Tk fallback opened. Install `sudo apt install python3-gi
  gir1.2-gtk-3.0` and open the app again.

> ⚠️ This is remote-access software. Install it only on computers you own,
> for an assistant you trust. The code is small on purpose — read it.

MIT license. Built by **Techseba** (Md Imran Hossain) with Ido.
