#!/usr/bin/python3
# <xbar.title>Claude cache countdown</xbar.title>
# <xbar.desc>How long each recent Claude Code conversation's prompt cache stays warm.</xbar.desc>
# <swiftbar.hideAbout>true</swiftbar.hideAbout>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideLastUpdated>true</swiftbar.hideLastUpdated>
# <swiftbar.hideDisablePlugin>true</swiftbar.hideDisablePlugin>
# <swiftbar.hideSwiftBar>true</swiftbar.hideSwiftBar>
"""SwiftBar plugin: per-conversation prompt-cache countdown.

The desktop app gives mods no place to draw (session.surfaces() is empty), so this reads
the transcripts instead. Cache lifetime per code.claude.com/docs/en/prompt-caching
("Cache lifetime"): it counts from the main loop's last request, each cache hit restarts
it; the tier (1h or 5m) is read from the latest main-loop usage.cache_creation split.
"""
import glob, json, os, re, subprocess, time
from datetime import datetime

HOUR, FIVE_MIN = 3600, 300
WINDOW = 6 * HOUR          # show conversations active within this long
TAIL = 2 * 1024 * 1024     # bytes read from the end of each transcript
MAX_ROWS = 12
# Both paths can be overridden so tests/countdown_test.py runs on made-up records.
ROOT = os.environ.get("CC_ROOT") or os.path.expanduser("~/.claude/projects")
SKIP_DIRS = ("-private-tmp", "-tmp", "-private-var-folders")  # throwaway runs in temp folders ($TMPDIR is /private/var/folders/…)

APP_SESSIONS = os.environ.get("CC_APP_SESSIONS") or os.path.expanduser("~/Library/Application Support/Claude/claude-code-sessions")

def app_sessions(now):
    """Desktop-app session records, keyed by transcript id: (record file, is_archived, title, model, focused_at).
    One desktop conversation can own several transcripts (priorCliSessionIds after a resume or
    relocation); all map to the same record so the conversation shows as one row.
    Only records written recently are parsed: the folder holds >100 MB of JSON and a record's
    mtime is never earlier than its lastActivityAt (checked on all records, 2026-11-17)."""
    out = {}
    for f in glob.glob(os.path.join(APP_SESSIONS, "*", "*", "local_*.json")):
        try:
            if now - os.path.getmtime(f) > WINDOW + HOUR:
                continue
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
            # model is what the next request will use: /model or the app's picker sets it at once
            # (seen 2026-11-17: record claude-fable-5-2, last response claude-opus-5-5).
            # lastFocusedAt moves when you switch to the conversation, before you type anything
            # (seen 2026-11-17: a conversation last typed into 3.8 h ago had been focused 2 min ago).
            lf = d.get("lastFocusedAt")
            focused = lf / 1000 if isinstance(lf, (int, float)) and lf > 0 else None
            # Every field is checked for its type: one odd record must not take the whole menu down.
            title = d.get("title") if isinstance(d.get("title"), str) else None
            model = d.get("model") if isinstance(d.get("model"), str) else ""
            rec = (f, d.get("isArchived") is True, title, model.split("[")[0], focused)
            for sid in [d.get("cliSessionId"), d.get("lastAssistantCliSessionId")] + list(d.get("priorCliSessionIds") or []):
                if isinstance(sid, str) and sid:
                    out[sid] = rec
        except Exception:
            continue
    return out

T3_DB = os.environ.get("CC_T3_DB") or os.path.expanduser("~/.t3/userdata/statev2.sqlite")
# Menu language: English unless CACHE_COUNTDOWN_LANG=zh (install.sh writes it into the LaunchAgent).
ZH = (os.environ.get("CACHE_COUNTDOWN_LANG") or "").lower().startswith("zh")
L = lambda en, zh: zh if ZH else en

def t3_web():
    """Origin of T3's local web server (server-runtime.json), e.g. http://127.0.0.1:3773; its thread
    page is <origin>/<env>/<thread> (as shown in the browser's address bar, 2026-11-24). Only loopback origins are used."""
    try:
        with open(os.path.join(os.path.dirname(T3_DB), "server-runtime.json"), encoding="utf-8") as f:
            origin = json.load(f).get("origin") or ""
        return origin if re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d{1,5}", origin) else None
    except Exception:
        return None

def t3_env():
    """T3's local environment id: a thread opens with t3code://threads/<env>/<thread> (the app's
    promptLinkAppPath accepts host "threads" and maps it to its /<env>/<thread> route; read from the
    app bundle 2026-11-24)."""
    try:
        with open(os.path.join(os.path.dirname(T3_DB), "environment-id"), encoding="utf-8") as f:
            env = f.read().strip()
        return env if re.fullmatch(r"[A-Za-z0-9-]{1,64}", env) else None
    except Exception:
        return None

def t3_settled(payload):
    """A thread you settled in T3 (marked done) is hidden like an archived one. The thread payload has
    settledOverride ("settled" / "active" / null) and settledAt / unsettledAt ISO times; without an
    override the later of the two wins (seen 2026-11-25)."""
    try:
        d = json.loads(payload or "{}")
    except Exception:
        return False
    if d.get("settledOverride") in ("settled", "active"):
        return d["settledOverride"] == "settled"
    settled, unsettled = d.get("settledAt"), d.get("unsettledAt")
    return bool(settled) and (not unsettled or settled > unsettled)

def t3_sessions(provider):
    """T3 Code threads for one provider, keyed by transcript id: (record key, is_archived, title, "", None).
    T3 drives Claude Code through the Agent SDK, so its transcripts land in ~/.claude/projects like
    any other, but there is no desktop-app record. The thread title and archive state live in T3's
    own database; each Claude provider thread names its transcript in payload_json.nativeThreadRef.nativeId
    (checked 2026-11-24). Read-only; a locked or changed database just means no T3 titles."""
    out = {}
    if not os.path.exists(T3_DB):
        return out
    try:
        import sqlite3
        con = sqlite3.connect(f"file:{T3_DB}?mode=ro", uri=True, timeout=2)
        q = """select p.payload_json, t.thread_id, t.title, t.archived_at, t.deleted_at, t.payload_json
               from orchestration_v2_projection_provider_threads p
               join orchestration_v2_projection_threads t on t.thread_id = p.thread_id
               where p.provider = ?"""
        for payload, thread_id, title, archived, deleted, tpayload in con.execute(q, (provider,)):
            try:
                sid = (json.loads(payload).get("nativeThreadRef") or {}).get("nativeId")
            except Exception:
                continue
            if isinstance(sid, str) and sid:
                out[sid] = ("t3:" + thread_id, bool(archived or deleted) or t3_settled(tpayload), title, "", None)
        con.close()
    except Exception:
        pass
    return out

def tail_lines(path, limit=TAIL):
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - limit) if limit else 0)
        data = f.read()
    return data.decode("utf-8", "replace").splitlines(), size

def title_of(path):
    try:
        out = subprocess.run(["/usr/bin/grep", "-a", "-o", '"customTitle":"[^"]*"', path],
                             capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        if out:
            return json.loads("{" + out[-1] + "}")["customTitle"]
    except Exception:
        pass
    return None

def stamp(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

def scan(path, limit=TAIL):
    """Returns (last_at, ttl, typed_at, compacted_at, model, cwd, cold_resume_times); ttl is None when no response
    carries a cache_creation tier, so the caller can tell a format change from a real tier.
    last_at: the main loop's latest real response. Lines are not in time order (a compaction
    re-appends kept messages with their old timestamps), so take the maximum, not the last line.
    typed_at: the latest prompt the user typed themselves: turnOrigin "human" (not task
    notifications, peer sessions, the host's first prompt of a side session, skill bodies or
    compaction summaries), or a message you queued mid-turn (attachment queued_command, origin
    human), which never becomes a user line of its own.
    compacted_at: the latest compact_boundary; when newer than last_at, the next request writes
    the compacted conversation into the cache whatever the timer says.
    request_at: the latest user line (a prompt or a tool result) at or before last_at. The request
    that produced the last reply was sent right after it was written, and the cache lifetime
    restarts at the request, not when the reply lands (a long reply can take minutes), so counting
    from here never runs past the real expiry."""
    last_at = ttl = typed_at = compacted_at = model = cwd = None
    user_times = []
    replies, typed_all = [], []
    lines, size = tail_lines(path, limit)
    for line in reversed(lines):
        if not ('"assistant"' in line or '"user"' in line or "queued_command" in line or "compact_boundary" in line):
            continue
        try:
            row = json.loads(line)
            kind = row.get("type")
            if row.get("isSidechain") or not row.get("timestamp"):
                continue
            t = stamp(row["timestamp"])
            if kind == "user":
                # Meta lines (skill bodies, hook context) and compaction summaries are not the line a
                # request followed, so they must not move the countdown's start.
                if not row.get("isMeta") and not row.get("isCompactSummary"):
                    user_times.append(t)
                # T3 Code sends what you type through the Agent SDK, so its prompts are marked "sdk";
                # only trusted from T3 (entrypoint t3-code), since scripted runs can carry "sdk" too.
                origin = row.get("turnOrigin")
                if (origin == "human" or (origin == "sdk" and row.get("entrypoint") == "t3-code")) and not row.get("isCompactSummary") and not row.get("isMeta"):
                    typed_at = max(typed_at or 0, t)
                    typed_all.append(t)
                continue
            if kind == "attachment":
                a = row.get("attachment") or {}
                if a.get("type") == "queued_command" and (a.get("origin") or {}).get("kind") == "human":
                    typed_at = max(typed_at or 0, stamp(a.get("timestamp") or row["timestamp"]))
                continue
            if kind == "system":
                if row.get("subtype") == "compact_boundary":
                    compacted_at = max(compacted_at or 0, t)
                continue
            if kind != "assistant":
                continue
            msg = row.get("message") or {}
            # Client-made stand-ins (API errors such as ENOTFOUND, "No response requested.")
            # carry model "<synthetic>" and never reached the cache, so they must not restart it.
            if row.get("isApiErrorMessage") or msg.get("model") == "<synthetic>":
                continue
            replies.append(t)
            if last_at is None or t > last_at:
                last_at, model = t, msg.get("model")
            cwd = cwd or row.get("cwd")
            cc = (msg.get("usage") or {}).get("cache_creation") or {}
            h, m = cc.get("ephemeral_1h_input_tokens", 0) or 0, cc.get("ephemeral_5m_input_tokens", 0) or 0
        except Exception:
            continue
        if ttl is None and h + m > 0:
            ttl = HOUR if h >= m else FIVE_MIN
    request_at = max((u for u in user_times if last_at is not None and u <= last_at), default=None)
    if (last_at is None or ttl is None or typed_at is None or request_at is None) and limit and size > limit:
        return scan(path, 0)  # the answer lies before the tail: read the whole file once
    return last_at, ttl, typed_at, compacted_at, model, cwd, cold_resumes(replies, typed_all, ttl or FIVE_MIN, user_times), request_at

def request_start(reply, user_times):
    """When the request behind a reply was sent: the latest user line at or before it, else 90 s
    before the reply (replies landed up to ~80 s after the request, p99 78 s, measured 2026-11-16)."""
    return max((u for u in user_times if u <= reply), default=reply - 90)

def cold_resumes(replies, typed, ttl, user_times):
    """Times you typed into this conversation after its cache had already expired: the measure of
    whether the countdown is worth having. Only covers what was read (the tail, or the whole
    file when the tail fell short), so it can undercount a very long conversation."""
    replies = sorted(replies)
    out = []
    for t in typed:
        before = [r for r in replies if r < t]
        # Same clock as the countdown: from the request behind the last reply, not the reply itself.
        if before and t - request_start(before[-1], [x for x in user_times if x < t]) > ttl:
            out.append(t)
    return out

def astra_rows(now, apps):
    if not apps:
        return
    import sqlite3
    home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
    sessions = os.path.realpath(os.path.join(home, "sessions"))
    try:
        db = sqlite3.connect(f"file:{home}/state_5.sqlite?mode=ro", uri=True, timeout=1)
        try:
            recent = db.execute("select id, rollout_path from threads where archived=0 and source in ('vscode','cli') and updated_at>=?",
                                (int(now - WINDOW),)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return
    for sid, path in recent:
        if sid not in apps or not isinstance(path, str):
            continue
        rec, hidden, title, _, _ = apps[sid]
        if hidden or not os.path.realpath(path).startswith(sessions + os.sep) or not path.endswith(".jsonl"):
            continue
        try:
            with open(path, "rb") as f:
                row = astra_usage(reverse_lines(f), sid, now)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            continue
        if row:
            row.update(name=title or "Astra", local=t3_link(rec))
            yield rec, row

def reverse_lines(f):
    # A single tool result can exceed TAIL. Keep incomplete lines across reads.
    pos = f.seek(0, 2)
    suffix = b""
    while pos:
        size = min(pos, TAIL)
        pos -= size
        f.seek(pos)
        parts = (f.read(size) + suffix).split(b"\n")
        suffix = parts[0]
        yield from reversed(parts[1:])
    if suffix:
        yield suffix

def astra_usage(lines, sid, now):
    # Only a recorded model request advances the clock. A tool can finish long
    # after the previous response, or the turn can be cancelled before resuming.
    last = start = typed = None
    compacted = False
    for line in lines:
        if start is not None and b'"task_started"' not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue  # partial tail or append
        kind, p = event["type"], event["payload"]
        if kind == "compacted" and last is None:
            compacted = True
        if kind == "token_usage_record" and p.get("thread_id") == sid:
            if last is None:
                if p.get("model") != "gpt-6.3-astra" or not p["usage"].get("input_tokens"):
                    return
                last = stamp(event["timestamp"])
                if now - last > WINDOW:
                    return
            elif start is None:
                start = stamp(event["timestamp"])
        if last is None:
            continue
        if kind == "response_item" and p.get("type") in ("function_call_output", "custom_tool_call_output"):
            if start is None:
                start = stamp(event["timestamp"])
        if kind == "event_msg" and p.get("type") == "task_started":
            typed = stamp(event["timestamp"])
            start = start or typed
            break
    if last and start:
        return dict(last=last, start=start, ttl=1800, estimated=True, typed=typed, seen=typed,
                    note=("compacted", L("compacted", "已压缩")) if compacted else None)

def t3_link(rec):
    if rec.startswith("t3:") and T3_ENV and re.fullmatch(r"[A-Za-z0-9:_-]{1,128}", rec[3:]):
        return f"t3:{T3_ENV}/{rec[3:]}"


def fmt(sec):
    mins = int((sec + 59) // 60)
    if mins > 60:
        return L(f"{mins // 60}h {mins % 60}m", f"{mins // 60}小时{mins % 60}分")
    return L(f"{mins} min", f"{mins}分钟")

now = time.time()
rows = {}
seen_any_response = tier_known = False
cold_times = set()
apps = app_sessions(now)
T3_ENV, T3_WEB = t3_env(), t3_web()
apps.update({k: v for k, v in t3_sessions("claudeAgent").items() if k not in apps})
for path in glob.glob(os.path.join(ROOT, "*", "*.jsonl")):
    if os.path.basename(os.path.dirname(path)).startswith(SKIP_DIRS):
        continue
    try:
        if now - os.path.getmtime(path) > WINDOW + HOUR:
            continue
        last_at, ttl, typed_at, compacted_at, model, cwd, colds, request_at = scan(path)
        # A resumed conversation keeps a copy of its history in the new transcript, so the same
        # message shows up in both files; count each typed moment once.
        cold_times.update(round(c) for c in colds if now - c <= WINDOW)
    except Exception:
        continue
    if last_at is None or now - last_at > WINDOW:
        continue
    app = apps.get(os.path.basename(path)[:-6])
    if app is None and typed_at is None:
        continue  # no desktop record and never typed into: a scripted `claude -p` run (e.g. the rootmap's summaries)
    rec, archived, app_title, next_model, focused = app or (path, False, None, "", None)
    if archived:
        continue
    old = rows.get(rec)
    typed_at = max(typed_at or 0, old["typed"] if old else 0) or None
    if old and old["last"] >= last_at:
        old["typed"] = typed_at
        continue  # an older transcript of the same desktop conversation
    # An untitled conversation is named after its folder, from the transcript's cwd: the project
    # directory name turns every non-ASCII character into "-", so a Chinese folder name is lost there.
    name = app_title or title_of(path) or (L(f"Untitled ({os.path.basename(cwd)})", f"未命名（{os.path.basename(cwd)}）") if cwd else L("Untitled", "未命名对话"))
    note = None
    if compacted_at and compacted_at > last_at:
        note = ("compacted", L("compacted", "已压缩"))
    elif next_model and model and next_model != model:
        note = ("model", L("model changed", "换了模型"))
    # A desktop conversation can be opened with claude://code/continue?session=local_<id>
    # (the app's own URL handler accepts ^local_[A-Za-z0-9-]{1,64}$; read from the app bundle 2026-11-17).
    # A T3 thread opens with t3code://threads/<env>/<thread>; main.swift builds that from "t3:<env>/<thread>".
    # Threads started by another thread through T3's MCP tools have ids like mcp:launch:<hex>.
    base = os.path.basename(rec)[:-5] if rec.endswith(".json") else ""
    if re.fullmatch(r"local_[A-Za-z0-9-]{1,64}", base):
        local = base
    else:
        local = t3_link(rec)
    seen_any_response = True
    if ttl:
        tier_known = True
    # "seen": the last time you were in this conversation, typing or just switching to it.
    seen = max(typed_at or 0, focused or 0) or None
    # The cache restarts when the request is sent; transcripts stamp the reply. Count from the line the
    # request followed; without one, from 90 s before the reply (replies landed up to ~80 s after the
    # request, p99 78 s, measured 2026-11-16).
    start = request_at if request_at is not None else request_start(last_at, [])
    # A conversation whose transcript names no tier is counted on the shorter 5-minute tier, so it
    # may say "expired" early but never "warm" for a cold cache.
    rows[rec] = {"last": last_at, "start": start, "ttl": ttl or FIVE_MIN, "tier_known": ttl is not None,
                 "typed": typed_at, "seen": seen, "name": name, "note": note, "local": local}

claude_unknown = seen_any_response and not tier_known
if claude_unknown:
    rows.clear()
for rec, row in astra_rows(now, t3_sessions("codex")):
    if rec not in rows or rows[rec]["last"] < row["last"]:
        rows[rec] = row

# The conversation you were last in (switched to or typed into) comes first and drives the menu bar,
# so it shows the one on your screen at the moment you decide whether to type. Ones you were never in
# (a side session started by another session, a background run) follow by last response.
rows = sorted(rows.values(), key=lambda r: (r["seen"] is not None, r["seen"] or r["last"]), reverse=True)
# Self-check: these files are the apps' internal formats, not a public API. If responses exist but
# none carries a cache tier, the format changed and every number below would be a guess; say so
# instead of showing a confident countdown.
if claude_unknown and not rows:
    print("⏱ ? | status=critical")
    print("---")
    print(L("Can't read cache info, so the countdown is paused; a Claude update probably changed the transcript format | color=gray",
            "读不到缓存信息，倒计时先停了；多半是 Claude 更新改了记录格式，让 agent 修一下 | color=gray"))
    raise SystemExit
if not rows:
    print("⏱ –")
    print("---")
    print(L("No conversations in the last 6 hours", "最近 6 小时没有对话"))
    raise SystemExit

r = rows[0]
left = r["start"] + r["ttl"] - now
if r["note"]:
    print(f"⏱ {r['note'][1]} | status=warning")
elif left > 0:
    prefix = L("~", "约") if r.get("estimated") else ""
    print(f"⏱ {prefix}{fmt(left)}" + (" | status=warning" if left <= 600 else ""))
else:
    print((L("⏱ timed out", "⏱ 已超时") if r.get("estimated") else L("⏱ expired", "⏱ 已过期")) + " | status=critical")
print("---")
# Each row is "name<TAB>detail<TAB>time": main.swift puts the name in normal ink, the detail in
# small grey after it, and the time in a right-aligned bold column so all times scan at once.
for r in rows[:MAX_ROWS]:
    left = r["start"] + r["ttl"] - now
    opener = f" open={r['local']}" if r["local"] else ""
    if opener and r["local"].startswith("t3:") and T3_WEB:
        opener += f" web={T3_WEB}"  # main.swift opens the web page when the T3 app is not running
    name = r["name"].replace("|", "｜").replace("\t", " ").replace("\n", " ")
    short = name if len(name) <= 22 else name[:21] + "…"
    tier = L("1h tier", "1小时档") if r["ttl"] == HOUR else L("5m tier", "5分钟档")
    if r["note"] and r.get("estimated"):
        print(f"{short}\tAstra · {r['note'][1]}\t" + L("pending", "待更新") + f" | status=warning{opener}")
    elif r["note"]:
        detail = L("just compacted", "刚压缩过") if r["note"][0] == "compacted" else L("model changed", "换了模型")
        print(f"{short}\t{detail}\t" + L("next turn rewrites", "下一条会重写") + f" | status=warning{opener}")
    elif r.get("estimated"):
        until = datetime.fromtimestamp(r["start"] + r["ttl"]).strftime("%H:%M")
        if left > 0:
            status = "warning" if left <= 600 else "good"
            print(f"{short}\tAstra · {until}\t" + L("~", "约") + fmt(left) + f" | status={status}{opener}")
        else:
            print(f"{short}\tAstra\t" + L("timed out", "已超时") + f" | status=critical dim=1{opener}")
    elif left > 0:
        until = datetime.fromtimestamp(r["start"] + r["ttl"]).strftime("%H:%M")
        status = "warning" if left <= 600 else "good"
        # Almost every row is the 1-hour tier, so only the exception is named.
        expires = L(f"expires {until}", f"{until} 过期")
        if not r["tier_known"]:
            tier = L("tier unknown, counted as 5m", "档位未知，按 5 分钟算")
        detail = expires if r["ttl"] == HOUR else f"{tier} · {expires}"
        print(f"{short}\t{detail}\t{fmt(left)} | status={status}{opener}")
    else:
        print(f"{short}\t\t" + L("expired", "已过期") + f" | status=critical dim=1{opener}")
if len(rows) > MAX_ROWS:
    print(L(f"{len(rows) - MAX_ROWS} more not listed", f"另有 {len(rows) - MAX_ROWS} 个对话没列出") + " | size=11 color=gray")
# Whether the tool earns its place: how often you still typed into a conversation whose cache had
# expired. Shown only when it happened, as a number, not as advice.
if claude_unknown:
    print(L("Claude cache tier unavailable", "读不到 Claude 缓存档位") + " | color=gray")
if cold_times:
    print("---")
    print(L(f"Claude · Resumed after expiry {len(cold_times)} times in the last 6 hours",
            f"Claude · 最近 6 小时有 {len(cold_times)} 次在过期后才接着聊") + " | size=11 color=gray")
