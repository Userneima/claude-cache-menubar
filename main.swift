// Menu bar countdown for Claude Code prompt caches.
// Runs countdown.py (beside this file's install path, given as argv[1]) every 30 s and shows its
// output: first line is the menu bar title, lines after "---" are menu rows,
// "text | status=good|warning|critical size=11 color=gray dim=1 open=local_<id>" puts a status
// dot before the text, sets its font size, greys it, greys a conversation row, or makes the row
// open that desktop conversation when clicked; a lone "---" is a separator.
// A conversation row is "name<TAB>detail<TAB>time": name in normal ink, detail in small grey
// after it, time in a bold right-aligned column shared by all rows, so the one thing you open
// the menu for (how long is left) reads straight down instead of hunting mid-line.
// Text always stays in the system ink and only the dot carries the status color: whole rows in
// green/red read poorly on both light and dark menus (seen 2026-11-17), and the words
// "还剩 / 已过期" already say the state, so the color is never the only cue.
import AppKit
// Menu language: English unless CACHE_COUNTDOWN_LANG=zh, the same switch countdown.py reads.
let zhMenu = (ProcessInfo.processInfo.environment["CACHE_COUNTDOWN_LANG"] ?? "").lowercased().hasPrefix("zh")
func L(_ en: String, _ zh: String) -> String { zhMenu ? zh : en }

// A menu row drawn by us. Clickable rows (open=) get a hover wash and open the conversation;
// plain rows stay inert. A view-based row keeps the text colors that a disabled item would fade.
final class RowView: NSView {
    var url: URL?
    var hovered = false { didSet { needsDisplay = true } }
    override func updateTrackingAreas() {
        trackingAreas.forEach(removeTrackingArea)
        if url != nil { addTrackingArea(NSTrackingArea(rect: bounds, options: [.mouseEnteredAndExited, .activeAlways], owner: self)) }
    }
    override func mouseEntered(with e: NSEvent) { hovered = true }
    override func mouseExited(with e: NSEvent) { hovered = false }
    override func mouseUp(with e: NSEvent) { open() }
    func open() {
        guard let u = url else { return }
        enclosingMenuItem?.menu?.cancelTracking()
        if u.scheme == "http", u.host == "127.0.0.1" || u.host == "localhost" { openInExistingTab(u); return }
        NSWorkspace.shared.open(u)
    }
    override func draw(_ r: NSRect) {
        if hovered || (url != nil && enclosingMenuItem?.isHighlighted == true) {
            NSColor.labelColor.withAlphaComponent(0.1).setFill()
            NSBezierPath(roundedRect: bounds.insetBy(dx: 5, dy: 0), xRadius: 5, yRadius: 5).fill()
        }
    }
}

final class App: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let script: String
    init(script: String) { self.script = script }

    func applicationDidFinishLaunching(_ n: Notification) {
        refresh()
        // Open the menu when the pointer rests on the item, so you do not have to click.
        // A short dwell keeps it from popping open while the pointer just crosses the menu bar.
        // A tracking area on the status button never fired (tested 2026-11-17), so watch pointer
        // moves globally instead; mouse-move monitoring needs no accessibility permission.
        NSEvent.addGlobalMonitorForEvents(matching: .mouseMoved) { [weak self] _ in self?.pointerMoved() }
        watchSessions()
        // .common so the countdown keeps ticking while the menu is open (menu tracking runs the
        // run loop in a mode the default timer mode skips).
        RunLoop.main.add(Timer(timeInterval: 30, repeats: true) { _ in self.refresh() }, forMode: .common)
        // The timer does not fire during sleep, so without this the pre-sleep countdown
        // (e.g. "40 minutes left" for a cache that expired overnight) can stay up to 30 s after wake.
        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { _ in self.refresh() }
        // Lets an agent open the menu to screenshot it (System Events needs accessibility rights
        // it does not have): post io.github.userneima.claude-cache-menubar.open as a distributed notification.
        DistributedNotificationCenter.default().addObserver(
            forName: .init("io.github.userneima.claude-cache-menubar.open"), object: nil, queue: .main) { _ in
            self.item.button?.performClick(nil)
        }
    }

    // Status palette from the dataviz skill (good / warning / critical).
    let statusColors: [String: NSColor] = [
        "good": NSColor(red: 0x0c/255.0, green: 0xa3/255.0, blue: 0x0c/255.0, alpha: 1),
        "warning": NSColor(red: 0xfa/255.0, green: 0xb2/255.0, blue: 0x19/255.0, alpha: 1),
        "critical": NSColor(red: 0xd0/255.0, green: 0x3b/255.0, blue: 0x3b/255.0, alpha: 1),
    ]

    var gate = HoverGate()
    var closeTimer: Timer?
    func menuDidClose(_ menu: NSMenu) {
        closeTimer?.invalidate(); closeTimer = nil
        gate.menuClosed(onItem: pointerOnItem())
    }
    // Opening the menu always shows fresh numbers, not ones up to 30 s old. While it is open,
    // watch where the pointer is so a menu that hover opened also closes when the pointer leaves.
    // The menu runs its own tracking loop, so the timer must be in .common mode to fire.
    func menuWillOpen(_ menu: NSMenu) {
        refresh()
        let t = Timer(timeInterval: 0.15, repeats: true) { [weak self] _ in
            guard let self = self, let menu = self.item.menu else { return }
            let p = NSEvent.mouseLocation
            let menuFrame = menu.items.compactMap { $0.view?.window?.frame }.first
            let inside = self.pointerOnItem() || (menuFrame?.contains(p) ?? false)
            if self.gate.shouldClose(insideItemOrMenu: inside, at: ProcessInfo.processInfo.systemUptime) {
                menu.cancelTracking()
            }
        }
        RunLoop.main.add(t, forMode: .common)
        closeTimer = t
    }
    func pointerOnItem() -> Bool {
        guard let f = item.button?.window?.frame else { return false }
        return f.contains(NSEvent.mouseLocation)
    }
    func pointerMoved() {
        gate.moved(onItem: pointerOnItem(), at: ProcessInfo.processInfo.systemUptime)
        DispatchQueue.main.asyncAfter(deadline: .now() + gate.dwell) { [weak self] in
            guard let self = self else { return }
            if self.gate.shouldOpen(onItem: self.pointerOnItem(), at: ProcessInfo.processInfo.systemUptime) {
                self.item.button?.performClick(nil)
            }
        }
    }

    func parse(_ line: String) -> (String, NSColor?, CGFloat?, NSColor?) {
        let parts = line.components(separatedBy: " | ")
        var color: NSColor? = nil, size: CGFloat? = nil, dot: NSColor? = nil
        if parts.count > 1, parts[1].contains("dim=1") { color = .secondaryLabelColor }
        if parts.count > 1 {
            for kv in parts[1].split(separator: " ") {
                let p = kv.split(separator: "=", maxSplits: 1).map(String.init)
                guard p.count == 2 else { continue }
                if p[0] == "color", p[1] == "gray" { color = .secondaryLabelColor }
                if p[0] == "status" { dot = statusColors[p[1]] }
                if p[0] == "size", let s = Double(p[1]) { size = CGFloat(s) }
            }
        }
        return (parts[0], color, size, dot)
    }

    func opt(_ line: String, _ key: String) -> String? {
        let parts = line.components(separatedBy: " | ")
        guard parts.count > 1 else { return nil }
        for kv in parts[1].split(separator: " ") where kv.hasPrefix(key + "=") { return String(kv.dropFirst(key.count + 1)) }
        return nil
    }

    func attr(_ text: String, _ color: NSColor?, _ size: CGFloat?, _ dot: NSColor? = nil) -> NSAttributedString {
        let font = NSFont.menuFont(ofSize: size ?? 0)
        let s = NSMutableAttributedString()
        if let d = dot { s.append(NSAttributedString(string: "● ", attributes: [.font: font, .foregroundColor: d])) }
        s.append(NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: color ?? .labelColor]))
        return s
    }

    // Rows are information, not commands. A title-only item without an action is drawn disabled,
    // which fades its green/yellow/red (seen 2026-11-17); an enabled one highlights on hover as if
    // clickable. A plain label view keeps the colors and does not highlight.
    func infoItem(_ a: NSAttributedString) -> NSMenuItem {
        let label = NSTextField(labelWithAttributedString: a)
        label.sizeToFit()
        let pad: CGFloat = 14
        let v = NSView(frame: NSRect(x: 0, y: 0, width: label.frame.width + 2 * pad, height: label.frame.height + 6))
        label.frame.origin = NSPoint(x: pad, y: 3)
        v.addSubview(label)
        let mi = NSMenuItem()
        mi.view = v
        return mi
    }

    @objc func openRow(_ mi: NSMenuItem) { (mi.view as? RowView)?.open() }

    func rowItem(_ l: NSAttributedString, _ t: NSAttributedString, _ leftW: CGFloat, _ timeW: CGFloat,
                 open: String?, webOrigin: String? = nil, spoken: String) -> NSMenuItem {
        let pad: CGFloat = 14, gap: CGFloat = 28
        let a = NSTextField(labelWithAttributedString: l); a.sizeToFit()
        let b = NSTextField(labelWithAttributedString: t); b.sizeToFit()
        let h = max(a.frame.height, b.frame.height) + 6
        let v = RowView(frame: NSRect(x: 0, y: 0, width: pad + leftW + gap + timeW + pad, height: h))
        a.frame.origin = NSPoint(x: pad, y: (h - a.frame.height) / 2)
        b.frame = NSRect(x: pad + leftW + gap, y: (h - b.frame.height) / 2, width: timeW, height: b.frame.height)
        v.addSubview(a); v.addSubview(b)
        // "t3:<env>/<thread>" is a T3 Code thread (t3code://threads/<env>/<thread>); anything else is a desktop-app session.
        // When the T3 desktop app is not running (T3's local web page may be in use instead), a T3 row
        // opens <web origin>/<env>/<thread> in the browser.
        // The menu text comes from a script reading local files, so only the three expected link shapes
        // are ever opened: a desktop session id, a T3 thread, and T3's web page on this machine.
        if let id = open {
            if matches(id, "^t3:[A-Za-z0-9-]{1,64}/[A-Za-z0-9:_-]{1,128}$") {
                let appRunning = !NSRunningApplication.runningApplications(withBundleIdentifier: "com.t3tools.t3code").isEmpty
                if !appRunning, let web = webOrigin, matches(web, "^http://(127\\.0\\.0\\.1|localhost):[0-9]{1,5}$") {
                    v.url = URL(string: web + "/" + id.dropFirst(3))
                } else { v.url = URL(string: "t3code://threads/" + id.dropFirst(3)) }
            } else if matches(id, "^local_[A-Za-z0-9-]{1,64}$") {
                v.url = URL(string: "claude://code/continue?session=\(id)")
            }
        }
        // VoiceOver would read the dot as "black circle"; give it the row in words instead.
        v.setAccessibilityElement(true)
        v.setAccessibilityRole(v.url != nil ? .button : .staticText)
        v.setAccessibilityLabel(spoken)
        let mi = NSMenuItem(); mi.view = v
        // Keyboard: arrow to a row and press Return to open it, same as clicking.
        if v.url != nil { mi.target = self; mi.action = #selector(openRow(_:)) }
        return mi
    }

    var running = false
    var pending = false
    var stream: FSEventStreamRef?

    // The desktop app rewrites a conversation's record when you switch to it (lastFocusedAt),
    // so watching that folder lets the menu bar follow you within about a second instead of
    // waiting for the 30 s timer.
    // Every turn of any running conversation also rewrites these records, so cap file-triggered
    // runs at one per 4 s (each run costs ~0.2 s of CPU): switching shows up within 4 s, and a
    // busy afternoon costs a few percent of one core at most.
    var lastChangeRun = Date.distantPast
    var changeQueued = false
    func changed() {
        guard !changeQueued else { return }
        let wait = max(0, 4 - Date().timeIntervalSince(lastChangeRun))
        changeQueued = true
        DispatchQueue.main.asyncAfter(deadline: .now() + wait) {
            self.changeQueued = false; self.lastChangeRun = Date(); self.refresh()
        }
    }

    func watchSessions() {
        let dir = NSString(string: "~/Library/Application Support/Claude/claude-code-sessions").expandingTildeInPath
        var ctx = FSEventStreamContext(version: 0, info: Unmanaged.passUnretained(self).toOpaque(), retain: nil, release: nil, copyDescription: nil)
        let cb: FSEventStreamCallback = { _, info, _, _, _, _ in
            guard let info = info else { return }
            let me = Unmanaged<App>.fromOpaque(info).takeUnretainedValue()
            DispatchQueue.main.async { me.changed() }
        }
        guard let st = FSEventStreamCreate(nil, cb, &ctx, [dir] as CFArray, FSEventStreamEventId(kFSEventStreamEventIdSinceNow), 1.0, UInt32(kFSEventStreamCreateFlagNone)) else { return }
        FSEventStreamSetDispatchQueue(st, DispatchQueue.global(qos: .utility))
        FSEventStreamStart(st)
        stream = st
    }

    // The script runs off the main thread so the menu stays responsive, is killed after 20 s
    // so a hung run cannot freeze the countdown, and runs are never stacked.
    func refresh() {
        // A change that lands mid-run is not dropped: run once more when this run ends.
        guard !running else { pending = true; return }
        running = true
        let script = self.script
        DispatchQueue.global(qos: .utility).async {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            p.arguments = [script]
            let pipe = Pipe(); p.standardOutput = pipe
            // The reason for a failure goes to a log an agent can read; the menu only says what it means for you.
            let log = NSString(string: "~/Library/Logs/CacheCountdown.log").expandingTildeInPath
            if !FileManager.default.fileExists(atPath: log) { FileManager.default.createFile(atPath: log, contents: nil) }
            let err = FileHandle(forWritingAtPath: log)
            err?.seekToEndOfFile()
            p.standardError = err ?? FileHandle.nullDevice
            var out = ""
            do {
                try p.run()
                let killer = DispatchWorkItem { if p.isRunning { p.terminate() } }
                DispatchQueue.global().asyncAfter(deadline: .now() + 20, execute: killer)
                out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
                p.waitUntilExit()
                killer.cancel()
                try? err?.close()  // one handle per run; leaving it open leaks a descriptor every refresh
                if p.terminationStatus != 0 || out.isEmpty {
                    out = "⏱ ? | status=critical\n---\n" + L("The countdown failed, so these numbers can't be trusted; see ~/Library/Logs/CacheCountdown.log", "倒计时出错了，现在的数字不可信；让 agent 查一下倒计时的日志") + " | color=gray"
                }
            } catch { out = "⏱ ? | status=critical\n---\n" + L("The countdown could not start; see ~/Library/Logs/CacheCountdown.log", "倒计时没能启动；让 agent 查一下倒计时的日志") + " | color=gray" }
            DispatchQueue.main.async {
                self.draw(out); self.running = false
                if self.pending { self.pending = false; self.refresh() }
            }
        }
    }

    func draw(_ out: String) {
        let lines = out.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
        // The menu bar shows a dot only when something needs attention; a healthy countdown stays plain.
        let (t, tc, _, td) = parse(lines.first ?? "⏱ ?")
        item.button?.attributedTitle = attr(t, tc, nil, td == statusColors["good"] ? nil : td)
        // Reuse one menu and refill it, so an open menu updates in place.
        let menu = item.menu ?? NSMenu()
        menu.removeAllItems()
        let body = lines.dropFirst(2).filter { !$0.isEmpty }
        // First pass: build every conversation row's left part and time, so the time column can
        // start at the same x on every row.
        let font = NSFont.menuFont(ofSize: 0)
        let small = NSFont.menuFont(ofSize: 11)
        let timeFont = NSFont.monospacedDigitSystemFont(ofSize: font.pointSize, weight: .semibold)
        var rows: [String: (NSAttributedString, NSAttributedString, String)] = [:]
        for line in body where line.contains("\t") {
            let (text, c, _, d) = parse(line)
            let f = text.components(separatedBy: "\t")
            let left = NSMutableAttributedString(attributedString: attr(f[0], c, nil, d))
            if f.count > 1, !f[1].isEmpty {
                left.append(NSAttributedString(string: "  " + f[1], attributes: [.font: small, .foregroundColor: NSColor.secondaryLabelColor]))
            }
            // Right-aligned so minutes line up; the field's own alignment is ignored for attributed text.
            let ps = NSMutableParagraphStyle(); ps.alignment = .right
            let time = NSAttributedString(string: f.count > 2 ? f[2] : "", attributes: [.font: timeFont, .foregroundColor: c ?? NSColor.labelColor, .paragraphStyle: ps])
            let state = d == statusColors["critical"] ? "" : (d == statusColors["warning"] ? L("expiring soon, ", "快过期，") : L("", "还剩 "))
            rows[line] = (left, time, f[0] + L(", ", "，") + state + (f.count > 2 ? f[2] : "") + (d == statusColors["good"] ? L(" left", "") : ""))
        }
        // Measure with the label itself: attributed size() is a few points narrower than the
        // text field needs, which truncated "已过期 1小时15分" (seen 2026-11-17).
        func width(_ a: NSAttributedString) -> CGFloat { let f = NSTextField(labelWithAttributedString: a); f.sizeToFit(); return ceil(f.frame.width) }
        let leftW = rows.values.map { width($0.0) }.max() ?? 0
        let timeW = rows.values.map { width($0.1) }.max() ?? 0
        for line in body {
            if line == "---" { menu.addItem(.separator()); continue }
            if let (l, t, spoken) = rows[line] { menu.addItem(rowItem(l, t, leftW, timeW, open: opt(line, "open"), webOrigin: opt(line, "web"), spoken: spoken)); continue }
            let (text, c, s, d) = parse(line)
            menu.addItem(infoItem(attr(text, c, s, d)))
        }
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: L("Quit Cache Countdown", "退出缓存倒计时"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
        menu.delegate = self
        item.menu = menu
    }

    // `CacheCountdown <script> --snapshot out.png`: draws the menu rows in light and dark side by
    // side into a PNG and exits, so the look can be checked without opening the menu on the user's screen.
    func snapshot(to path: String) {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3"); p.arguments = [script]
        let pipe = Pipe(); p.standardOutput = pipe
        try? p.run()
        let out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        p.waitUntilExit()
        draw(out)
        let views = (item.menu?.items ?? []).compactMap { $0.view }
        let w = views.map { $0.frame.width }.max() ?? 300, h = views.map { $0.frame.height }.reduce(0, +) + 16
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(w * 4), pixelsHigh: Int(h * 2), bitsPerSample: 8,
                                   samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        rep.size = NSSize(width: w * 2, height: h)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
        for (i, name) in [NSAppearance.Name.aqua, .darkAqua].enumerated() {
            NSAppearance(named: name)!.performAsCurrentDrawingAppearance {
                (name == .aqua ? NSColor(white: 0.95, alpha: 1) : NSColor(white: 0.16, alpha: 1)).setFill()
                NSRect(x: CGFloat(i) * w, y: 0, width: w, height: h).fill()
                var y = h - 8
                for v in views {
                    y -= v.frame.height
                    v.appearance = NSAppearance(named: name)
                    if let ctx = NSGraphicsContext.current?.cgContext {
                        ctx.saveGState(); ctx.translateBy(x: CGFloat(i) * w, y: y)
                        v.displayIgnoringOpacity(v.bounds, in: NSGraphicsContext.current!)
                        ctx.restoreGState()
                    }
                }
            }
        }
        NSGraphicsContext.restoreGraphicsState()
        try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
    }
}

let script = CommandLine.arguments.count > 1 ? CommandLine.arguments[1]
    : (Bundle.main.path(forResource: "countdown", ofType: "py") ?? "countdown.py")
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = App(script: script)
if let i = CommandLine.arguments.firstIndex(of: "--snapshot"), i + 1 < CommandLine.arguments.count {
    delegate.snapshot(to: CommandLine.arguments[i + 1])
    exit(0)
}
app.delegate = delegate
app.run()

// T3's local web page is a single-page app the user keeps open in one tab. Opening its thread URL
// with NSWorkspace adds a new tab each time, so point an existing tab on the same origin at the
// thread instead (left alone if already there, since setting the URL reloads the page), bring it
// to the front, and only open a new tab when none is on that origin. Works when the default browser
// is Chromium-based and scriptable (Chrome, Edge, Brave, Arc, ego lite); macOS asks once for permission to
// control it. Anything else, or a refused permission, falls back to a plain open.
func clickLog(_ msg: String) {
    let path = NSHomeDirectory() + "/Library/Logs/CacheCountdown.log"
    let line = "\(Date()) click: \(msg)\n"
    if let h = FileHandle(forWritingAtPath: path) { h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); try? h.close() }
}
func openInExistingTab(_ u: URL) {
    // Kept inside the function: a global declared below main.swift's top-level code (which ends in
    // the run loop) is never initialized, and reading it crashed the app on click (2026-11-25).
    let scriptableBrowsers: Set<String> = ["com.google.Chrome", "com.microsoft.edgemac", "com.brave.Browser", "company.thebrowser.Browser", "com.citrolabs.ego.lite"]
    guard let browser = NSWorkspace.shared.urlForApplication(toOpen: u),
          let bid = Bundle(url: browser)?.bundleIdentifier, scriptableBrowsers.contains(bid),
          // The user's own window, not a headless or automation instance of the same app.
          let app = NSRunningApplication.runningApplications(withBundleIdentifier: bid).first(where: { $0.activationPolicy == .regular }),
          let origin = u.scheme.flatMap({ s in u.host.map { "\(s)://\($0)" + (u.port.map { ":\($0)" } ?? "") } })
    else { NSWorkspace.shared.open(u); return }
    let js = """
    function run(argv) {
      const b = Application(parseInt(argv[0], 10)), url = argv[1], origin = argv[2];
      for (const w of b.windows()) {
        const tabs = w.tabs();
        for (let i = 0; i < tabs.length; i++) {
          const cur = String(tabs[i].url());
          if (!cur.startsWith(origin + "/") && cur !== origin) continue;
          if (cur !== url) tabs[i].url = url;
          w.activeTabIndex = i + 1; w.index = 1; b.activate();
          return "reused";
        }
      }
      return "none";
    }
    """
    DispatchQueue.global().async {
        let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-l", "JavaScript", "-e", js, String(app.processIdentifier), u.absoluteString, origin]
        let pipe = Pipe(), errPipe = Pipe(); p.standardOutput = pipe; p.standardError = errPipe
        var result = "", err = ""
        if (try? p.run()) != nil {
            result = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            err = String(data: errPipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            p.waitUntilExit()
        }
        if !result.hasPrefix("reused") { clickLog("browser tab not reused (\(result.trimmingCharacters(in: .whitespacesAndNewlines))) \(err.trimmingCharacters(in: .whitespacesAndNewlines))") }
        if !result.hasPrefix("reused") { DispatchQueue.main.async { NSWorkspace.shared.open(u) } }
    }
}

func matches(_ s: String, _ pattern: String) -> Bool { s.range(of: pattern, options: .regularExpression) != nil }
