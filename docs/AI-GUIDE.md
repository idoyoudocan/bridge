# AI সহকারীর জন্য / For the AI assistant

তুমি যদি এই PC চালানো AI হও, এই পাতাটা তোমার জন্যই। স্ক্রিনশট দিয়ে শুরু
কোরো না — ওটা সবচেয়ে দামি আর সবচেয়ে কম নির্ভুল পথ।

*If you are the AI driving this PC, this page is for you. The endpoints
save nothing by themselves; this order of using them is the saving.*

## The order

1. **Look with text first.**
   `bridge.py observe` — the UI as short text, or `screenshot-needed`.
   Need more? `bridge.py ui --all`, `bridge.py ui --interactive`,
   `bridge.py text` (just the readable words).
2. **Act by name, not by pixel.**
   `bridge.py click-name "Yes"` · `bridge.py click-id e2`
   Several matches? The 409 lists them as `candidates`, ids included —
   add `--role button` or click a candidate id. Do not take a screenshot
   to disambiguate a list you already have. Ids stay clickable for 120
   seconds after the look that produced them; a disabled element is a
   409, not a silent no-op click.
3. **Check cheaply.**
   `bridge.py ui --since` → `unchanged <hash>` if nothing moved (the
   client remembers the hash of your last look at the same view).
   `bridge.py changes` → percent and regions, if pixels are the question
   (the very first call only sets the baseline: `baseline_set`).
4. **Never poll. Wait on the PC.**
   `bridge.py wait --text "Done" --timeout 120` — also `--window`,
   `--element`, `--changed`. One call, one answer, exit 1 if it never
   came. A screenshot every five seconds is how a two-minute installer
   eats tens of thousands of tokens.
5. **Batch what you already know.**
   If the next five steps do not depend on looking in between, they are
   one call, with one look at the end:

   ```bash
   bridge.py batch --return ui <<'JSON'
   [{"do":"click","name":"Yes"},
    {"do":"wait","text":"Done","timeout":60},
    {"do":"type","text":"হ্যালো"},
    {"do":"key","key":"enter"}]
   JSON
   ```

   It stops at the first failed step and tells you how far it got
   (`results`, one `{"i":…,"ok":…}` per step). At most 50 actions and
   180 seconds a batch, waits at most 120 seconds, `sleep` takes `ms`
   (`seconds` works too); no commands or screenshots inside a batch.
6. **A picture only when text cannot answer — smallest first.**
   `observe` said `screenshot-needed`, or it is a canvas, a game, an
   image, a chart, colours that matter:
   `bridge.py screenshot --preview -o shot.png` to see where you are,
   then `bridge.py screenshot --region x,y,w,h -o part.png` to read the
   corner that matters (`changes` gives you that rectangle). Full-size
   whole screen is the last resort, not the default.
   Click what you see with `click --from-image part.png <x> <y>` — the
   sidecar knows the region and the scale, so do no arithmetic.

## Habits that cost

- Screenshot → guess coordinates → click → screenshot to check. That is
  two pictures and a guess for what `observe` + `click-name` does exactly.
- Polling anything. There is a `wait` for that.
- Looking between steps whose outcome you already know. Batch them.
- `ui --all` when the active window was the question, `--json` when the
  text said the same thing shorter, a big `--max-chars` "just in case".
- Re-looking because you forgot. The tree you were given, with its ids
  and hash, is still in your context; `ui --since` tells you for ~10
  tokens whether it is still true.

## When text lies by omission

Canvas, games, video and text inside images are not in the UI tree;
some Chrome/Electron and custom-drawn apps expose only part of theirs;
names can be missing. If the tree looks too empty for the window you
expect, believe that, not the tree — take a preview. And a hash means
the *tree* is unchanged, not every pixel: a video inside an unchanged
window still says `unchanged`. `changes` is the pixel question.

Wayland: no synthetic input, by design. If the agent says 501, tell the
owner about "Ubuntu on Xorg" instead of retrying.

## Manners

This is somebody's own computer, with a visible window and an audit log.
Cheap is not sneaky: say what you are doing, do not batch anything
destructive behind a `wait`, stop when the owner pauses the bridge
(pause blocks reading the screen too, on purpose — that 403 is the
owner talking, not an error to route around), and the same goes for a
permission 403: since 0.4.0 the owner has four switches in the app
(screen, input, files, commands), and a refusal names the one that is
off in a `permission` field — `{"error": "the owner has turned off
screen access…", "permission": "screen"}`. Clicking an element by name
or id needs screen *and* input, so with the screen off there is no
click-by-name and no honest way around it; `/info` reports
`permissions` up front, so look there first instead of discovering it
by failing. Tell the owner which switch is off, in their words, and
stop — never hunt for another endpoint that does the same thing, and
never ask them to turn commands on just to get around a screen or file
switch. And never repeat an action whose answer you did not see — look first
(cheaply, now you know how).
