// Run: swiftc -parse-as-library hover.swift tests/hover_test.swift -o /tmp/ht && /tmp/ht
@main struct HoverTest {
    static var failed = 0
    static func check(_ ok: Bool, _ name: String) { print(ok ? "ok  " : "FAIL", name); if !ok { failed += 1 } }
    static func main() {
        var g = HoverGate()
        g.moved(onItem: true, at: 0)
        check(!g.shouldOpen(onItem: true, at: 0.1), "does not open before the dwell")
        check(g.shouldOpen(onItem: true, at: 0.3), "opens after resting 0.3 s")

        g = HoverGate()
        g.moved(onItem: true, at: 0); g.moved(onItem: false, at: 0.1)
        check(!g.shouldOpen(onItem: false, at: 0.3), "crossing the menu bar does not open it")

        g = HoverGate()
        g.moved(onItem: true, at: 0); _ = g.shouldOpen(onItem: true, at: 0.3)
        g.menuClosed(onItem: true)
        g.moved(onItem: true, at: 1); g.moved(onItem: true, at: 1.1)
        check(!g.shouldOpen(onItem: true, at: 2), "Esc while on the item: twitching does not reopen")
        g.moved(onItem: false, at: 3); g.moved(onItem: true, at: 4)
        check(g.shouldOpen(onItem: true, at: 4.3), "leaving and coming back opens again")

        g = HoverGate()
        g.menuClosed(onItem: false); g.moved(onItem: true, at: 0)
        check(g.shouldOpen(onItem: true, at: 0.3), "menu closed elsewhere: next hover opens")

        g = HoverGate()
        g.moved(onItem: true, at: 0); _ = g.shouldOpen(onItem: true, at: 0.3)
        check(!g.shouldClose(insideItemOrMenu: true, at: 1), "hover-opened menu stays while the pointer is on it")
        check(!g.shouldClose(insideItemOrMenu: false, at: 2), "just left: waits out the grace period")
        check(!g.shouldClose(insideItemOrMenu: true, at: 2.2), "came back within the grace period: stays")
        check(!g.shouldClose(insideItemOrMenu: false, at: 3), "left again: grace restarts")
        check(g.shouldClose(insideItemOrMenu: false, at: 3.5), "stayed away past the grace period: closes")

        g = HoverGate()
        check(!g.shouldClose(insideItemOrMenu: false, at: 10), "a clicked-open menu never auto-closes")

        g = HoverGate()
        g.moved(onItem: true, at: 0); _ = g.shouldOpen(onItem: true, at: 0.3)
        g.menuClosed(onItem: false)
        check(!g.shouldClose(insideItemOrMenu: false, at: 5), "after closing, nothing is left to close")

        if failed > 0 { print("\(failed) failed"); exit(1) }
    }
}
import Foundation
