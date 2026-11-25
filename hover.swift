import Foundation

// Decides when hovering over the menu bar item should open the menu, and when a menu that hover
// opened should close again because the pointer has left both the item and the menu. Kept free of AppKit and of
// the real pointer so tests/hover_test.swift can drive it with made-up positions and times,
// instead of moving the real mouse (which took over the user's pointer while they were working, 2026-11-17).
struct HoverGate {
    var dwell: TimeInterval = 0.3   // rest this long first, so crossing the menu bar does not open it
    private(set) var armed = true   // false after the menu closed with the pointer still on the item
    private var enteredAt: TimeInterval?
    var closeDelay: TimeInterval = 0.4   // grace for a pointer that slips out on its way into the menu
    private(set) var openedByHover = false
    private var leftAt: TimeInterval?

    mutating func moved(onItem: Bool, at t: TimeInterval) {
        if !onItem { enteredAt = nil; armed = true; return }
        if armed && enteredAt == nil { enteredAt = t }
    }

    // Called a dwell after a move; true means open the menu now.
    mutating func shouldOpen(onItem: Bool, at t: TimeInterval) -> Bool {
        // The check is scheduled exactly one dwell after the move, so allow for float and timer slack.
        guard onItem, armed, let e = enteredAt, t - e >= dwell - 0.05 else { return false }
        enteredAt = nil
        openedByHover = true
        leftAt = nil
        return true
    }

    // Polled while the menu is open. A menu the user clicked open stays until they close it, as menus
    // normally do; one that hover opened closes once the pointer has been outside the item and
    // the menu for closeDelay (opening on hover but not closing on leave was asymmetric, 2026-11-18).
    mutating func shouldClose(insideItemOrMenu inside: Bool, at t: TimeInterval) -> Bool {
        guard openedByHover else { return false }
        if inside { leftAt = nil; return false }
        if leftAt == nil { leftAt = t; return false }
        return t - leftAt! >= closeDelay
    }

    // Esc with the pointer still on the item must not reopen it on the next twitch;
    // it re-arms once the pointer leaves.
    mutating func menuClosed(onItem: Bool) { armed = !onItem; enteredAt = nil; openedByHover = false; leftAt = nil }
}
