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

1. **আপনার PC** — এখানে Techseba Bridge বসবে, একটা জানালা খোলা থাকবে।
2. **আপনার AI সহকারী** — সে অন্য কোথাও চলে (তার নিজের কম্পিউটারে বা
   ক্লাউডে)।

মাঝখানের রাস্তাটা হলো **Tailscale** — আপনার নিজের গোপন নেটওয়ার্ক।
PC-টা internet-এ খোলা নয়; আপনার Tailscale নেটওয়ার্কের বাইরে থেকে কেউ
এই PC দেখতেই পাবে না। আর নেটওয়ার্কে থাকলেও সহকারী ঢুকতে পারবে শুধু
আপনি কোড দিলে, জানালাটা খোলা থাকলে।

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
3. একটা কালো জানালা আর সেটআপের ফর্ম আসবে। Windows মাঝে অনুমতি চাইতে
   পারে (firewall-এর একটা নিয়মের জন্য, বা Tailscale বসানোর সময়) —
   **Yes** চাপুন। Python নিয়ে firewall-এর প্রশ্ন এলে **Allow access**।
4. বাকি সব নিজে নিজে হবে: Tailscale আর Python না থাকলে অফিসিয়াল
   জায়গা থেকে বসবে, Desktop-এ shortcut আসবে।

### Ubuntu হলে

1. ফোল্ডারের ভেতরে `installer` ফোল্ডার খুলুন।
2. **`Techseba-Bridge-Setup.desktop`**-এ ডাবল-ক্লিক করুন।
   (ডাবল-ক্লিকে না খুললে terminal খুলে লিখুন:
   `bash installer/install-ubuntu.sh`)
3. বাকি সব নিজে নিজে হবে: Tailscale অফিসিয়াল পথে বসবে, দরকারি
   প্যাকেজ আসবে, Desktop-এ shortcut আসবে। প্যাকেজ বসতে কিছুক্ষণ লাগতে
   পারে — জানালায় লেখা চলতে থাকলে বুঝবেন কাজ হচ্ছে।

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
   যেকোনো command চালাতে পারবে; দরকার বুঝে পরে আবার সেটআপ চালিয়ে
   দেওয়া যায়।
2. **"Windows চালু হলে নিজে শুরু হবে"** — চাইলে টিক দিন। PC চালু করে
   লগইন করলেই জানালাটা চোখের সামনে খুলবে, লুকানো কিছু নয়।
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

- **Bridge নিজেই আগে থেকে চলছে বললে:** খোলা Bridge জানালাটা বন্ধ করুন,
  তারপর **আবার চেষ্টা / Retry** চাপুন। একই PC-তে দুটো Bridge একসাথে
  চালানো নিরাপদ নয়। যেমন চলছে তেমনই রাখতে চাইলে **বাতিল** করুন।
- **অন্য প্রোগ্রাম বললে:** সবচেয়ে সহজ হলো **অন্য ফাঁকা port** বোতামটা
  (বোতামেই নতুন নম্বরটা লেখা থাকবে)। Shortcut, firewall — সব জায়গায়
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
3. Bridge-এর কালো জানালাটা **খোলা রাখুন**। ওটা বন্ধ করলেই সহকারীর
   ঢোকা বন্ধ — এটাই আপনার হাতের সুইচ।

কোডের সময় পেরিয়ে গেলে ভয় নেই: জানালা বন্ধ করে Desktop-এর **Pair**
shortcut চালালেই নতুন কোড আসবে।

### সহকারী যুক্ত হলে কী দেখবেন

সহকারী তার পাশে client দিয়ে কোডটা ব্যবহার করবে (তার জন্য লেখা,
আপনার চালানোর দরকার নেই):

```bash
python3 client/bridge.py pair pc2 100.101.102.103:8765 K7QX-4M2P
```

হয়ে গেলে আপনার কালো জানালায় লেখা উঠবে:

```
Paired. The pairing code is now closed.
```

মানে জোড়া লেগে গেছে, আর ওই কোডটা আর কারো কাজে আসবে না। সহকারীকে
বলুন স্ক্রিনটা দেখতে — সে দেখতে পেলেই বুঝবেন সব ঠিক। এরপর সহকারী যা
করবে, প্রতিটা কাজ কালো জানালায় চোখের সামনে লেখা উঠবে। লুকানো কিছু নেই।

## রোজের ব্যবহার

- **কালো জানালাটা খোলা থাকলেই** সহকারী কাজ করতে পারে। PC বন্ধ, ঘুমন্ত
  বা লক থাকলে পারে না — ওটা ইচ্ছে করেই এমন।
- Desktop-এ চারটা shortcut:
  - **Techseba Bridge - Start** — চালু করুন। আবার কোড লাগে না, জোড়া
    মনে থাকে।
  - **Techseba Bridge - Pair** — নতুন কোড। সাবধান: নতুন জোড়া লাগলে
    **আগের সহকারীর জোড়া বাতিল** হয়ে যায়।
  - **Techseba Bridge - Pause** — সঙ্গে সঙ্গে বন্ধ, জানালা খোলা থাকলেও।
  - **Techseba Bridge - Resume** — Pause তুলে আবার চালু।
- Auto-start দিয়ে থাকলে লগইন করলেই জানালা নিজে খুলবে।

## বন্ধ করা

যেকোনো একটা করুন, সঙ্গে সঙ্গে বন্ধ:

1. কালো জানালাটা বন্ধ করে দিন, অথবা
2. **Pause** shortcut-এ ডাবল-ক্লিক করুন।

Pause করলে জানালা খোলা থাকলেও সহকারী স্ক্রিন দেখতে, ক্লিক করতে বা
ফাইল নিতে পারবে না। আবার দিতে **Resume**।


## PC থেকে সম্পূর্ণ মুছে ফেলা

### Windows

1. আগে Bridge-এর **কালো জানালাটা বন্ধ** করুন। (খোলা থাকলে uninstaller
   নিজেই জিজ্ঞেস করবে বন্ধ করে মুছবে কিনা।)
2. নামানো ফোল্ডারের `installer` ফোল্ডার থেকে **`Uninstall.bat`**-এ
   ডাবল-ক্লিক করুন। ফোল্ডারটা মুছে ফেলে থাকলে আবার নামিয়ে নিন
   (ধাপ ১, Unblock-সহ)।
3. Windows একবার অনুমতি চাইতে পারে (firewall-এর নিয়মটা সরাতে) — **Yes**।
4. সেটিংস আর লগ মোছার প্রশ্ন এলে **সম্পূর্ণ মুছতে হ্যাঁ বলুন**। ওতেই
   সহকারীর জোড়াটা সত্যি বাতিল হয়।

**যা যা মুছবে:** Desktop-এর চারটা shortcut, Windows চালুর সঙ্গে নিজে
শুরুর shortcut, firewall-এর নিয়ম, প্রোগ্রামের ফাইল, আর হ্যাঁ বললে
সেটিংস (config), জোড়ার token আর লগ। ঘুম বন্ধ করে থাকলে সেটাও আগের
মতো করে দেওয়ার কথা উঠবে। **Tailscale আর Python থাকবে** — ওগুলো আলাদা,
অন্য কাজেও লাগতে পারে।

### Ubuntu

1. আগে Bridge-এর **জানালাটা বন্ধ** করুন।
2. Terminal খুলে নামানো ফোল্ডার থেকে চালান:
   `bash installer/uninstall-ubuntu.sh`
3. ufw-র নিয়ম সরাতে sudo পাসওয়ার্ড চাইতে পারে — terminal-এই দিন।
4. **"সব মুছব? [Y/n]"** এলে শুধু Enter চাপুন। Default-ই সম্পূর্ণ মোছা;
   `n` বললেই কেবল সেটিংস আর লগ রয়ে যাবে।

**যা যা মুছবে:** Desktop আর মেনুর shortcut, autostart, ufw-র নিয়ম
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
  port**-ই সবচেয়ে সহজ; Bridge নিজে চললে জানালা বন্ধ করে আবার চেষ্টা।
- **শেষ জানালায় কোড নেই / "শেষ হয়নি" বলছে:** মানে Bridge সত্যি চালু
  হয়েছে প্রমাণ পাওয়া যায়নি, তাই ইচ্ছে করেই কোড দেখানো হয়নি। অন্য
  কোথাও কোড খুঁজবেন না। Bridge-এর জানালায় কারণটা লেখা থাকবে; ঠিক করে
  installer আবার চালান — আবার চালানো নিরাপদ।
- **সহকারী PC দেখতে পাচ্ছে না:** এই ক্রমে দেখুন — ১) দুজন **একই**
  Tailscale অ্যাকাউন্টে তো? ২) দুই পাশেই Tailscale **Connected** তো?
  ৩) কালো জানালাটা খোলা আছে তো, Pause করা নেই তো? ৪) শুধু IP নয়,
  **পুরো Address (IP:port)** পাঠিয়েছেন তো? ৫) কোডটা ১০ মিনিটের
  ভেতরের তো?
- **কোড কাজ করছে না:** ১০ মিনিট পেরিয়ে গেছে, বা কয়েকবার ভুল চেষ্টায়
  বন্ধ হয়ে গেছে। জানালা বন্ধ করে **Pair** চালান, নতুন কোড পাঠান।
  মনে রাখবেন নতুন জোড়া লাগলে আগেরটা বাতিল।
- **স্ক্রিন কালো বা লক:** PC ঘুমিয়ে গেলে বা লক হলে সহকারী দেখে না।
  জাগিয়ে লগইন করে রাখুন; চাইলে ফর্মে "ঘুমাতে না দেওয়া" দিন।
- **Ubuntu-তে ক্লিক-টাইপ হচ্ছে না, স্ক্রিন দেখা যাচ্ছে:** Wayland।
  লগআউট করে লগইনের পর্দায় গিয়ারে চেপে **"Ubuntu on Xorg"** বেছে ঢুকুন।
- **Command চলছে না:** ওটা default বন্ধ, ইচ্ছে করেই। সত্যি দরকার হলে
  installer আবার চালিয়ে command-এর ঘরে হ্যাঁ দিন — বুঝে দিন, ওটা বড়
  অনুমতি।
- **winget নেই (Windows):** অফিসিয়াল পেজ নিজে খুলবে, সেখান থেকে বসিয়ে
  OK চাপলেই সেটআপ এগোবে।
- **সেটআপ মাঝপথে থামল:** বার্তাটা পড়ুন, তারপর আবার চালান। অর্ধেক
  লুকানো কিছু থাকে না, আবার চালানো নিরাপদ, আর যা বসে গেছে তা আবার
  বসবে না।
- **লগইন করলেই জানালা খুলছে, চাই না:** installer আবার চালিয়ে
  auto-start-এর ঘরে না বলুন, অথবা shortcut-টা মুছে দিন।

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

1. **Your PC** — Techseba Bridge is installed here, and a window stays open.
2. **Your AI assistant** — running somewhere else (its own computer, or
   the cloud).

The road between them is **Tailscale**, your own private network. The PC is
never open to the internet; outside your Tailscale network nobody can even
see it. And even on the network, the assistant gets in only if you give it
a code, and only while the window is open.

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
3. A black window and the setup form appear. Windows may ask permission on
   the way (one firewall rule, or while installing Tailscale) — press
   **Yes**. If it asks about Python and the firewall, choose **Allow access**.
4. Everything else is automatic: Tailscale and Python from official
   sources if missing, and desktop shortcuts.

### On Ubuntu

1. Open the `installer` folder inside.
2. Double-click **`Techseba-Bridge-Setup.desktop`**. (If double-click
   doesn't run it, in a terminal: `bash installer/install-ubuntu.sh`)
3. Everything else is automatic: Tailscale from its official repository,
   the needed packages, desktop shortcuts. Packages can take a while —
   text moving in the window means it is working.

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
   PC; you can re-run setup later if you ever really want it.
2. **Start with Windows** — tick if you like. The window still opens in
   plain sight when you log in, nothing hidden.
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

- **If it says the bridge itself is already running:** close the open bridge
  window, then press **Retry**. Two bridges at once on one PC is not safe.
  To leave it as it is, press **Cancel**.
- **If it is another program:** the easiest choice is **the other free
  port** button (the new number is written on it). Shortcuts, firewall,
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
3. **Leave the black bridge window open.** Closing it ends the assistant's
   access; that is your switch.

If the code expires, don't worry: close the window and run the **Pair**
shortcut on the desktop for a new one.

### What you will see when the assistant connects

The assistant uses the code with the client on its side (written for it;
you don't run this):

```bash
python3 client/bridge.py pair pc2 100.101.102.103:8765 K7QX-4M2P
```

Your black window will then say:

```
Paired. The pairing code is now closed.
```

That means the pairing is made, and that code is useless to anyone now. Ask
the assistant to look at the screen — if it can, everything works. From
then on, every action the assistant takes is written in the black window in
plain sight. Nothing is hidden.

## Everyday use

- **While the black window is open**, the assistant can work. PC off,
  asleep or locked means it cannot — deliberately.
- Four desktop shortcuts:
  - **Techseba Bridge - Start** — start it. No new code needed; the pairing
    is remembered.
  - **Techseba Bridge - Pair** — a new code. Careful: a new pairing
    **revokes the previous assistant**.
  - **Techseba Bridge - Pause** — stop access at once, window open or not.
  - **Techseba Bridge - Resume** — lift the pause.
- With auto-start on, the window opens by itself when you log in.

## Stopping it

Either one stops access immediately:

1. Close the black window, or
2. Double-click the **Pause** shortcut.

Paused means the assistant cannot see the screen, click or take files, even
with the window open. **Resume** allows it again.

## Removing it from the PC completely

### Windows

1. **Close the black bridge window** first. (If it is open, the uninstaller
   asks before closing it.)
2. In the downloaded folder's `installer` folder, double-click
   **`Uninstall.bat`**. Deleted the folder? Download it again (Step 1,
   Unblock included).
3. Windows may ask permission once, to remove the firewall rule — **Yes**.
4. When asked about settings and the log, **say yes to remove everything**.
   That is what truly revokes the assistant's pairing.

**What goes:** the four desktop shortcuts, the start-with-Windows shortcut,
the firewall rule, the program files, and — with your yes — the settings
(config), the pairing token and the log. Sleep timings setup changed are
put back or asked about. **Tailscale and Python stay**; they are separate,
and may be useful for other things.

### Ubuntu

1. **Close the bridge window** first.
2. In a terminal, from the downloaded folder:
   `bash installer/uninstall-ubuntu.sh`
3. Removing the ufw rule may ask for your sudo password — type it in the
   terminal.
4. At **"সব মুছব? [Y/n]"** just press Enter. Complete removal is the
   default; only `n` keeps the settings and log.

**What goes:** desktop and menu shortcuts, the autostart entry, the ufw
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
  free port** is easiest. The bridge itself — close its window and retry.
- **No code in the final window, or it says "not finished":** The bridge
  could not be proven running, so no code is shown on purpose. Don't hunt
  for one elsewhere. The bridge window says why; fix that and run the
  installer again — re-running is safe.
- **The assistant can't see the PC:** Check in this order — 1) **same**
  Tailscale account on both sides? 2) Tailscale **Connected** on both
  sides? 3) Black window open, and not paused? 4) Did you send the **whole
  Address (IP:port)**, not just the IP? 5) Is the code inside its 10 minutes?
- **The code doesn't work:** Ten minutes passed, or a few wrong tries closed
  it. Close the window, run **Pair**, send the new code. Remember a new
  pairing revokes the old one.
- **Black or locked screen:** A sleeping or locked PC is invisible. Wake it
  and stay logged in; tick "keep awake" in the form if you like.
- **No clicking or typing on Ubuntu, but the screen shows:** That's Wayland.
  Log out, press the gear on the login screen, choose **"Ubuntu on Xorg"**.
- **Commands don't work:** They are off by default, deliberately. If you
  really need them, re-run the installer and say yes to the command box —
  knowingly, it is a big permission.
- **No winget (Windows):** The official download page opens by itself;
  install from there, press OK, and setup continues.
- **Setup stopped halfway:** Read the message, then run it again. Nothing is
  left half-hidden, re-running is safe, and what is already installed is
  not installed again.
- **The window opens at every login and I don't want it:** Re-run the
  installer and say no to auto-start, or delete that shortcut.

> ⚠️ This is remote-access software. Install it only on computers you own,
> for an assistant you trust. The code is small on purpose — read it.

MIT license. Built by **Techseba** (Md Imran Hossain) with Ido.
