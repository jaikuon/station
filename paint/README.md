# The paint locker

This folder holds the station's default paint. The live copy that Jarvis
works on is `/var/lib/station/paint/` on the laptop; this one is the fallback.

Jarvis may change the live copy on its own, any time, without a pull request:

- `watches.json`: colours, glow, the watch names in the bar, greetings, when
  evening and night begin
- `wallpapers/<name>.png` or `.svg`: its own wallpapers, named in
  `watches.json`

It's data only. Before anything reaches the desktop, `station paint` checks
every value: colours must be `#RRGGBB`, text must be short and plain, and
text and background must keep a readable contrast. If anything fails, the
desktop keeps the defaults and Jarvis gets a note saying what was wrong.

Every change Jarvis makes is committed to the paint locker's own git
history, so any repaint can be undone. Palette: Flexoki by Steph Ango (MIT).
