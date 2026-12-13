"""Runs countdown.py on made-up transcripts and desktop records. Run: python3 tests/countdown_test.py"""
import json, os, subprocess, sys, tempfile, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")

def run(convs, lang="zh"):
    """convs: list of dicts with sid, typed (s ago), reply (s ago), tier ('1h'/'5m'/None), focused (s ago or None)."""
    root, apps = tempfile.mkdtemp(), tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "-p"))
    os.makedirs(os.path.join(apps, "a", "b"))
    now = time.time()
    for c in convs:
        cc = {"1h": {"ephemeral_1h_input_tokens": 5000}, "5m": {"ephemeral_5m_input_tokens": 5000}}.get(c["tier"])
        usage = {"cache_creation": cc} if cc else {"input_tokens": 3}
        lines = [{"type": "user", "turnOrigin": "human", "timestamp": iso(now - c["typed"]), "message": {"content": "hi"}},
                 {"type": "assistant", "timestamp": iso(now - c["reply"]), "cwd": "/x/proj",
                  "message": {"model": "m", "usage": usage}}]
        with open(os.path.join(root, "-p", c["sid"] + ".jsonl"), "w") as f:
            f.write("\n".join(json.dumps(l) for l in lines))
        rec = {"cliSessionId": c["sid"], "title": c["sid"], "model": "m",
               "lastFocusedAt": (now - c["focused"]) * 1000 if c.get("focused") is not None else None}
        with open(os.path.join(apps, "a", "b", f"local_{c['sid']}.json"), "w") as f:
            json.dump(rec, f)
    env = dict(os.environ, CC_ROOT=root, CC_APP_SESSIONS=apps, CC_T3_DB="/nonexistent", CACHE_COUNTDOWN_LANG=lang)
    return subprocess.run([sys.executable, os.path.join(HERE, "countdown.py")], env=env, capture_output=True, text=True).stdout

failed = 0
def check(ok, name):
    global failed
    print("ok  " if ok else "FAIL", name)
    failed += not ok

out = run([{"sid": "a", "typed": 600, "reply": 590, "tier": "1h"}])
check(out.startswith("⏱ 50分钟"), "1-hour tier counts down from the request (the user line before the reply)")
out = run([{"sid": "a", "typed": 330, "reply": 170, "tier": "5m"}])
check(out.startswith("⏱ 已过期"), "a slow reply does not extend the countdown: the request was sent over 5 minutes ago")
out = run([{"sid": "a", "typed": 400, "reply": 390, "tier": "5m"}])
check(out.startswith("⏱ 已过期"), "5-minute tier expires after 5 minutes")
out = run([{"sid": "a", "typed": 60, "reply": 50, "tier": "1h"},
           {"sid": "b", "typed": 5000, "reply": 4990, "tier": "1h", "focused": 10}])
check(out.startswith("⏱ 已过期") and out.split("\n")[2].startswith("b\t"), "menu bar follows the conversation switched to last")
out = run([{"sid": "a", "typed": 60, "reply": 50, "tier": None}])
check(out.startswith("⏱ ?") and "读不到缓存信息" in out, "no cache tier anywhere: says the format changed instead of guessing")
out = run([{"sid": "a", "typed": 60, "reply": 50, "tier": "1h"}])
check("open=local_a" in out, "rows carry the desktop id so a click opens them")
def run_lines(lines, t3db=None, lang="zh"):
    root, apps = tempfile.mkdtemp(), tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "-p")); os.makedirs(os.path.join(apps, "a", "b"))
    with open(os.path.join(root, "-p", "c.jsonl"), "w") as f:
        f.write("\n".join(json.dumps(l) for l in lines))
    return subprocess.run([sys.executable, os.path.join(HERE, "countdown.py")], capture_output=True, text=True,
                          env=dict(os.environ, CC_ROOT=root, CC_APP_SESSIONS=apps, CC_T3_DB=t3db or "/nonexistent", CACHE_COUNTDOWN_LANG=lang)).stdout
now = time.time()
u = lambda ago: {"type": "user", "turnOrigin": "human", "timestamp": iso(now - ago), "message": {"content": "x"}}
a = lambda ago: {"type": "assistant", "timestamp": iso(now - ago), "cwd": "/x/p", "message": {"model": "m", "usage": {"cache_creation": {"ephemeral_1h_input_tokens": 9}}}}
out = run_lines([u(30000), a(29990), u(12000), a(11990), u(11000), a(10990), u(100), a(90)])  # gaps 29990→12000 and 10990→100 both exceed 1 h and fall inside 6 h
check("最近 6 小时有 2 次在过期后才接着聊" in out, "counts typing into an expired conversation within 6 hours")
out = run([{"sid": "a", "typed": 60, "reply": 50, "tier": "1h"}])
check("过期后才接着聊" not in out, "no cold resume: the line is not shown")
def t3_db(sid, title, archived=False, env=None, thread=None):
    """A made-up T3 database holding one Claude thread whose transcript is <sid>."""
    import sqlite3
    path = os.path.join(tempfile.mkdtemp(), "state.sqlite")
    con = sqlite3.connect(path)
    con.execute("create table orchestration_v2_projection_provider_threads (thread_id text, provider text, payload_json text)")
    con.execute("create table orchestration_v2_projection_threads (thread_id text, title text, archived_at text, deleted_at text, payload_json text)")
    con.execute("insert into orchestration_v2_projection_provider_threads values ('th1', 'claudeAgent', ?)",
                (json.dumps({"nativeThreadRef": {"nativeId": sid}}),))
    con.execute("insert into orchestration_v2_projection_threads values ('th1', ?, ?, null, ?)", (title, "2026-11-24" if archived else None, json.dumps(thread or {})))
    con.commit(); con.close()
    if env:
        with open(os.path.join(os.path.dirname(path), "environment-id"), "w") as f:
            f.write(env + "\n")
        with open(os.path.join(os.path.dirname(path), "server-runtime.json"), "w") as f:
            json.dump({"origin": "http://127.0.0.1:3773"}, f)
    return path
t3u = lambda ago: {"type": "user", "turnOrigin": "sdk", "entrypoint": "t3-code", "timestamp": iso(now - ago), "message": {"content": "x"}}
out = run_lines([t3u(600), a(590)], t3_db("c", "T3 里的对话"))
check(out.startswith("⏱ 50分钟") and "T3 里的对话" in out and "open=" not in out, "a T3 thread shows with its T3 title; without an environment id it is not clickable")
out = run_lines([t3u(600), a(590)], t3_db("c", "T3 里的对话", archived=True))
check(out.startswith("⏱ –"), "an archived T3 thread is skipped")
sdk = dict(t3u(600)); sdk.pop("entrypoint")
out = run_lines([sdk, a(590)])
check(out.startswith("⏱ –"), "an sdk prompt outside T3 is a scripted run, still skipped")
out = run_lines([t3u(600), a(590)], t3_db("c", "T3 里的对话", env="env-1"))
check("open=t3:env-1/th1 web=http://127.0.0.1:3773" in out, "with T3's environment id the row opens its thread, with the local web page as fallback")
import sqlite3
db = t3_db("c", "子对话", env="env-1"); con = sqlite3.connect(db)
con.execute("update orchestration_v2_projection_provider_threads set thread_id='mcp:launch:ab12'")
con.execute("update orchestration_v2_projection_threads set thread_id='mcp:launch:ab12'"); con.commit(); con.close()
out = run_lines([t3u(600), a(590)], db)
check("open=t3:env-1/mcp:launch:ab12" in out, "a thread launched through T3's MCP tools (id with colons) opens too")
out = run([{"sid": "a", "typed": 600, "reply": 590, "tier": "1h"}], lang="en")
check(out.startswith("⏱ 50 min") and "expires" in out and not any("\u4e00" <= ch <= "\u9fff" for ch in out),
      "English is the default language and shows no Chinese")
out = run([{"sid": "a", "typed": 5000, "reply": 4990, "tier": "1h"}], lang="en")
check(out.startswith("⏱ expired"), "English expired state")
out = run_lines([t3u(600), a(590)], t3_db("c", "T3 里的对话", thread={"settledAt": "2026-11-25T02:00:00Z"}))
check(out.startswith("⏱ –"), "a thread settled in T3 is hidden")
out = run_lines([t3u(600), a(590)], t3_db("c", "T3 里的对话", thread={"settledAt": "2026-11-25T02:00:00Z", "unsettledAt": "2026-11-25T03:00:00Z"}))
check("T3 里的对话" in out, "a thread reopened after settling shows again")
out = run_lines([t3u(600), a(590)], t3_db("c", "T3 里的对话", thread={"settledAt": "2026-11-25T02:00:00Z", "settledOverride": "active"}))
check("T3 里的对话" in out, "a manual 'active' override beats settledAt")
out = run([{"sid": "a", "typed": 600, "reply": 590, "tier": "1h"}, {"sid": "b", "typed": 100, "reply": 90, "tier": None, "focused": 5}])
check(out.startswith("⏱ 4分钟") and "档位未知" in out, "a conversation without a tier is counted on the 5-minute tier and says so, even when others have one")
def run_records(records):
    """Desktop records written as given (file name -> JSON), each with a matching transcript."""
    root, apps = tempfile.mkdtemp(), tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "-p")); os.makedirs(os.path.join(apps, "a", "b"))
    for fname, rec in records.items():
        with open(os.path.join(apps, "a", "b", fname), "w") as f:
            json.dump(rec, f)
        with open(os.path.join(root, "-p", rec["cliSessionId"] + ".jsonl"), "w") as f:
            f.write("\n".join(json.dumps(l) for l in [u(600), a(590)]))
    return subprocess.run([sys.executable, os.path.join(HERE, "countdown.py")], capture_output=True, text=True,
                          env=dict(os.environ, CC_ROOT=root, CC_APP_SESSIONS=apps, CC_T3_DB="/nonexistent", CACHE_COUNTDOWN_LANG="zh")).stdout
out = run_records({"local_ok.json": {"cliSessionId": "ok", "title": "好的"},
                   "local_bad.json": {"cliSessionId": "bad", "title": {"x": 1}, "model": 3, "lastFocusedAt": "x"}})
check("好的" in out and out.count("\t") >= 4, "a record with wrong field types does not take the menu down")
out = run_records({"local_a b|web=http:.json": {"cliSessionId": "odd", "title": "怪文件名"}})
check("怪文件名" in out and "open=" not in out, "a record file name outside the app's id pattern never becomes a link")
meta = dict(u(200)); meta["isMeta"] = True
out = run_lines([u(330), meta, {**a(170), "message": {"model": "m", "usage": {"cache_creation": {"ephemeral_5m_input_tokens": 9}}}}])
check(out.startswith("⏱ 已过期"), "a meta line between the request and a slow reply does not move the start")
a5 = lambda ago: {**a(ago), "message": {"model": "m", "usage": {"cache_creation": {"ephemeral_5m_input_tokens": 9}}}}
out = run_lines([u(1000), a5(840), u(600), a5(590)])
check("过期后才接着聊" in out, "typing 6.7 min after the request (5 min after a slow reply) counts as a cold resume")
def astra(events, archived=False, lang="zh", source="vscode"):
    db = t3_db("session", "Timer", archived=archived, env="env-1")
    with sqlite3.connect(db) as con:
        con.execute("update orchestration_v2_projection_provider_threads set provider='codex'")
    with tempfile.TemporaryDirectory() as home:
        os.mkdir(os.path.join(home, "sessions"))
        path = os.path.join(home, "sessions", "rollout-session.jsonl")
        with sqlite3.connect(os.path.join(home, "state_5.sqlite")) as con:
            con.execute("create table threads(id text, rollout_path text, updated_at int, archived int, source text)")
            con.execute("insert into threads values ('session', ?, ?, 0, ?)", (path, int(time.time()), source))
        with open(path, "w") as f:
            for ago, kind, payload in events:
                print(json.dumps(dict(timestamp=iso(time.time()-ago), type=kind, payload=payload)), file=f)
        env = dict(os.environ, CC_ROOT=home, CC_APP_SESSIONS=home, CC_T3_DB=db,
                   CODEX_HOME=home, CACHE_COUNTDOWN_LANG=lang)
        return subprocess.check_output([sys.executable, os.path.join(HERE, "countdown.py")], env=env, text=True)

def usage(ago, model="gpt-6.3-astra"):
    return ago, "token_usage_record", dict(thread_id="session", model=model, usage=dict(input_tokens=100))

start = (1900, "event_msg", dict(type="task_started"))
tool = (610, "response_item", dict(type="custom_tool_call_output"))
out = astra([start, usage(1700), tool, usage(50), (1, "event_msg", dict(type="token_count"))])
check(out.startswith("⏱ 约20分钟") and "Timer" in out and "Astra" in out and "open=t3:env-1/th1" in out,
      "Astra refreshes from the tool result before the confirmed request, with a T3 link")
check("已超时" in astra([start, usage(1700), tool]), "a pending tool result cannot revive a timer")
check("Timer" not in astra([start, usage(10)], archived=True), "archived Astra threads stay hidden")
check("Timer" not in astra([start, usage(100), usage(1, "other")]), "a different model supersedes Astra")
check("~20 min" in astra([start, tool, usage(1)], lang="en"), "English estimates are marked")
large = (121, "response_item", dict(type="function_call_output", output="a" * 2200000))
check("约28分钟" in astra([start, large, usage(5)]), "a large tool result retains its request clock")
check("Timer" not in astra([start, usage(5)], source='{"subagent":{}}'), "subagents cannot take over the menu")
check("待更新" in astra([start, usage(5), (2, "compacted", {})]), "compaction pauses the estimate")
sys.exit(1 if failed else 0)
