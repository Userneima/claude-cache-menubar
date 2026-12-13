# Claude Cache Menubar

[中文说明](README.zh-CN.md)

A macOS menu bar countdown for the prompt cache of every recent Claude Code conversation.

In T3 Code, the menu also shows GPT-6.3 Astra conversations. It matches T3 threads to local Codex records in `~/.codex/state_5.sqlite` and `sessions/`. The timer estimates [the default 30-minute API window](https://developers.openai.com/api/docs/guides/prompt-caching) from the turn start or tool result preceding the latest recorded model request. A pending tool result alone never resets it. “Timed out” means the estimate elapsed. Codex subscription retention and cache hits are unconfirmed. The resume count covers Claude only.

Claude Code keeps each conversation's context in Anthropic's prompt cache for 5 minutes or 1 hour, counted from the last request that used it. Send the next message inside that window and the cached part of the context is read at a fraction of the input price. Send it after the window and that part is written into the cache again, at 1.25× (5-minute tier) or 2× (1-hour tier) the base input price instead of the much cheaper cache-read price (see Anthropic's [prompt caching pricing](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)). On a long conversation that can be the difference between cents and dollars for one message on API billing; on a subscription it uses up your usage limits faster.

This app shows, before you type, which conversations are still warm and how long they have left.

![Menu in light and dark mode](docs/menu-en.png)

## What it shows

- **Menu bar**: the time left on the conversation you were last in. A yellow dot appears under 10 minutes, red once expired.
- **Menu**: conversations active in the last 6 hours (up to 12; the rest are counted), with title, expiry time and time left. Hover over the menu bar item to open it.
- **Click a row** to jump to that conversation (desktop app and T3 rows; see the table below).
- **Warnings** when the next message will rewrite the cache anyway: right after a compaction, or after you switched models.
- **A running count** of how many times in the last 6 hours you typed into a conversation whose cache had already expired, so you can see whether it helps.

## Where it works

| Where you run Claude Code | Listed | Click opens it |
|---|---|---|
| Claude desktop app | yes, with the app's titles | yes |
| Terminal (`claude`) | yes | no |
| [T3 Code](https://t3.codes) | yes, with T3's titles; settled and archived threads are hidden | yes, when T3's environment id (`~/.t3/userdata/environment-id`) is readable: in the T3 app; when the app is not running, in T3's local web page (needs its local server running). If your default browser is Chrome, Edge, Brave, Arc or ego lite and is running, the open T3 tab is reused once you allow the app to control it; otherwise a new tab opens |

Scripted runs (`claude -p`) are skipped.

## Install

Requires macOS 11 or later and the Xcode command line tools (`xcode-select --install`). Developed on recent macOS; older versions are untested.

```bash
git clone https://github.com/Userneima/claude-cache-menubar.git
cd claude-cache-menubar
./install.sh                         # English menu
CACHE_COUNTDOWN_LANG=zh ./install.sh # Chinese menu
```

The installer runs the tests, builds `~/Applications/CacheCountdown.app` and starts it at login. Rerun it after pulling updates.

The first time you click a T3 row while T3 runs in a supported browser that is already open, macOS asks whether the app may control that browser. Allow it to reuse the open T3 tab; deny it and each click opens a new tab.

Uninstall: `./install.sh --uninstall`. To stop it until the next login, use the last menu item.

## How it works

Everything is read locally; nothing is sent anywhere.

- Transcripts in `~/.claude/projects/*/*.jsonl` give the time of each conversation's last reply and the cache tier (from `usage.cache_creation`, split into 5-minute and 1-hour tokens).
- Titles come from the desktop app's session records and from T3's local database (read-only).
- The cache restarts when a request is sent, and transcripts stamp the reply, which can land minutes later. The countdown therefore starts from the transcript line the request followed (your prompt or the last tool result), or 90 seconds before the reply when there is none. A conversation whose transcript names no tier is counted on the 5-minute tier. The times are estimates that lean towards "expired": it may say expired a little early, but should not say warm for a cache that has expired.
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
