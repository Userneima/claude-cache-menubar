# Claude Cache Menubar

[中文说明](README.zh-CN.md)

A macOS menu bar countdown for the prompt cache of every recent Claude Code conversation.

Claude Code keeps each conversation's context in Anthropic's prompt cache for 5 minutes or 1 hour after the last reply. Send the next message inside that window and the context is read from cache at a fraction of the price. Send it after the window and the whole conversation is written into the cache again, at 1.25× (5-minute tier) or 2× (1-hour tier) the normal input price. On a long conversation that is the difference between cents and dollars for one message.

This app shows, before you type, which conversations are still warm and how long they have left.

![Menu in light and dark mode](docs/menu-en.png)

## What it shows

- **Menu bar**: the time left on the conversation you were last in. A yellow dot appears under 10 minutes, red once expired.
- **Menu**: every conversation active in the last 6 hours, with its title, expiry time and time left. Hover over the menu bar item to open it.
- **Click a row** to jump to that conversation.
- **Warnings** when the next message will rewrite the cache anyway: right after a compaction, or after you switched models.
- **A running count** of how many times in the last 6 hours you typed into a conversation whose cache had already expired, so you can see whether it helps.

## Where it works

| Where you run Claude Code | Listed | Click opens it |
|---|---|---|
| Claude desktop app | yes, with the app's titles | yes |
| Terminal (`claude`) | yes | no |
| [T3 Code](https://t3.codes) | yes, with T3's titles; settled and archived threads are hidden | yes: in the T3 app, or in its local web page when the app is not running (an already open tab is reused) |

Scripted runs (`claude -p`) are skipped.

## Install

Requires macOS and the Xcode command line tools (`xcode-select --install`).

```bash
git clone https://github.com/Userneima/claude-cache-menubar.git
cd claude-cache-menubar
./install.sh                         # English menu
CACHE_COUNTDOWN_LANG=zh ./install.sh # Chinese menu
```

The installer runs the tests, builds `~/Applications/CacheCountdown.app` and starts it at login. Rerun it after pulling updates.

The first time you click a T3 row while T3 runs in the browser, macOS asks whether the app may control your browser. Allow it to reuse the open T3 tab; deny it and each click opens a new tab.

Uninstall: `./install.sh --uninstall`. To stop it until the next login, use the last menu item.

## How it works

Everything is read locally; nothing is sent anywhere.

- Transcripts in `~/.claude/projects/*/*.jsonl` give the time of each conversation's last reply and the cache tier (from `usage.cache_creation`, split into 5-minute and 1-hour tokens).
- Titles come from the desktop app's session records and from T3's local database (read-only).
- The countdown starts 90 seconds before the reply is stamped, because the cache restarts when the request is sent and the transcript only records the response. It may say "expired" slightly early, but never says "warm" for a cold cache.
- If transcripts stop carrying a cache tier (for example after a format change), the menu shows `⏱ ?` and says so instead of guessing.

These are the apps' internal file formats, not public APIs, so an update can break them; the tests in `tests/` run the logic on made-up records.

## Development

```bash
/usr/bin/python3 tests/countdown_test.py   # countdown logic
./install.sh                               # also runs the hover tests and rebuilds
```

`countdown.py` prints the menu as text, one line per row; `main.swift` draws it and refreshes every 30 seconds. `CacheCountdown countdown.py --snapshot out.png` renders the menu to an image without opening it.

## License

MIT
