import XCTest

// Puts the page Safari already shows on the home screen, opens it from its icon, and photographs what a phone would show:
// the home list, the app's own theme against the system's, a sheet, a session and its header, the keyboard up and down,
// the session read as answers only and as problems only, and a card put away.
// Everything it sees goes to /tmp/ulak-shots: pictures, and the element tree wherever a step could not find its button.
// A green run is not a look: steps fail softly and are tried again, so the pictures are what counts.
final class Tour: XCTestCase {
    let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
    let board = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    let out = URL(fileURLWithPath: "/tmp/ulak-shots")
    var n = 0

    func shot(_ name: String) {
        n += 1
        let file = String(format: "%02d-%@", n, name)
        let png = XCUIScreen.main.screenshot().pngRepresentation
        try? png.write(to: out.appendingPathComponent(file + ".png"))
    }

    func tree(_ name: String, _ app: XCUIApplication) {
        try? app.debugDescription.write(to: out.appendingPathComponent(name + ".txt"), atomically: true, encoding: .utf8)
    }

    func tap(_ x: CGFloat, _ y: CGFloat) {
        board.coordinate(withNormalizedOffset: CGVector(dx: x, dy: y)).tap()
    }

    // The first of these names that is on screen, as a button, a cell or a text.
    func find(_ app: XCUIApplication, _ names: [String], wait: TimeInterval = 4) -> XCUIElement? {
        let end = Date().addingTimeInterval(wait)
        repeat {
            for name in names {
                for q in [app.buttons, app.switches, app.cells, app.staticTexts, app.otherElements] {
                    let e = q[name].firstMatch
                    if e.exists && e.isHittable { return e }
                }
            }
            usleep(300_000)
        } while Date() < end
        return nil
    }

    func testTour() throws {
        continueAfterFailure = true
        try? FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        if safari.state != .runningForeground { safari.activate() }  // the workflow has already opened the page in it
        sleep(4)
        for _ in 0..<3 { if let b = find(safari, ["Continue", "Not Now", "Close"], wait: 1) { b.tap(); sleep(1) } }
        shot("safari-tab")
        tree("tree-safari", safari)

        var share = find(safari, ["ShareButton", "Share"])
        if share == nil, let more = find(safari, ["MoreMenuButton", "More", "PageFormatMenuButton", "Page Menu"]) {
            more.tap(); sleep(1); shot("more-menu"); tree("tree-more", safari)
            share = find(safari, ["ShareButton", "Share", "Share…", "Share..."])
        }
        guard let share else { shot("no-share"); XCTFail("no Share button; see tree-safari.txt"); return }
        share.tap(); sleep(2); shot("share-sheet"); tree("tree-share", safari)

        var add = find(safari, ["Add to Home Screen"], wait: 2)
        for _ in 0..<4 where add == nil {
            if let more = find(safari, ["View More", "More"], wait: 1) { more.tap() } else { safari.swipeUp() }
            sleep(1); add = find(safari, ["Add to Home Screen"], wait: 2)
        }
        guard let add else { shot("no-add"); tree("tree-share-2", safari); XCTFail("no Add to Home Screen"); return }
        add.tap(); sleep(2); shot("add-dialog"); tree("tree-add", safari)
        // On iOS 27 the Add button is there before it can be pressed: a tap then adds nothing. Wait until it is live, and until the dialog has gone.
        guard let ok = find(safari, ["AddToHomeScreenAddButton", "Add"]) ?? find(board, ["Add"]) else { shot("no-add-button"); tree("tree-board-add", board); XCTFail("no Add"); return }
        for _ in 0..<5 {
            let live = Date().addingTimeInterval(15)
            while !ok.isEnabled && Date() < live { usleep(500_000) }
            if ok.exists { ok.tap() }
            sleep(3)
            if !ok.exists { break }
        }
        shot("after-add"); tree("tree-board", board)
        if ok.exists { XCTFail("the Add dialog never closed") }

        XCUIDevice.shared.press(.home); sleep(2)
        var icon = board.icons["Ulak"].firstMatch
        for _ in 0..<3 where !icon.isHittable { board.swipeLeft(); sleep(1); icon = board.icons["Ulak"].firstMatch }
        guard icon.exists else { shot("no-icon"); tree("tree-board-2", board); XCTFail("no icon"); return }
        icon.tap()

        // The page is its own app once it is on the home screen. Wait for it to draw: a picture taken too early is black.
        var app = board
        let seen = { (a: XCUIApplication) -> Bool in
            let p = NSPredicate(format: "label CONTAINS[c] 'New session' OR label BEGINSWITH 'Control line' OR label CONTAINS[c] 'waiting for you' OR label BEGINSWITH 'Open '")
            return a.buttons.matching(p).firstMatch.exists || a.staticTexts.matching(p).firstMatch.exists
        }
        let end = Date().addingTimeInterval(40)
        var drawn = false
        while !drawn && Date() < end {
            for id in ["com.apple.webapp", "com.apple.springboard"] {
                let a = XCUIApplication(bundleIdentifier: id)
                if a.state == .runningForeground || id == "com.apple.springboard", seen(a) { app = a; drawn = true; break }
            }
            if !drawn { sleep(1) }
        }
        sleep(3)
        tree("tree-app", app)
        if !drawn { tree("tree-webapp", XCUIApplication(bundleIdentifier: "com.apple.webapp")); XCTFail("the app never drew; see tree-app.txt") }
        shot("home")

        // The control page has no cards: scroll its text under the clock and look.
        if app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Control line'")).firstMatch.exists {
            app.swipeUp(); sleep(3); shot("control-scrolled")
            board.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.6)).press(forDuration: 0.1, thenDragTo: board.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)))
            sleep(2); shot("control-dragged")
            return
        }

        // The app's own theme against the system's: without the status-bar tag, does the clock's band follow the page?
        if let moon = find(app, ["Dark theme"], wait: 3) {
            moon.tap(); sleep(4); shot("home-other-theme")
            if let limits = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Claude '")).allElementsBoundByIndex.first(where: { $0.isHittable }) {
                limits.tap(); sleep(3); shot("sheet-other-theme")
                find(app, ["Close"], wait: 3)?.tap(); sleep(2)
            }
        } else { XCTFail("no theme button") }

        // Into a session: its header is where the blur was seen on the phone. By the card's own button, by place only if that is not found.
        let open = NSPredicate(format: "label BEGINSWITH 'Open '")
        let card = app.buttons.matching(open).firstMatch
        if card.exists { card.tap() } else { XCTFail("no card button; tapped by place"); tap(0.3, 0.393) }
        _ = find(app, ["Back"], wait: 10)
        sleep(3)
        shot("session")
        tree("tree-session", app)

        // What the phone had done before its picture and the first tour had not: the keyboard up and down, and the page dragged.
        let box = app.textViews.firstMatch
        if box.exists { box.tap() } else { tap(0.55, 0.925) }
        sleep(3); shot("keyboard")
        app.typeText("x"); sleep(1); shot("typed")
        tap(0.5, 0.2); sleep(1)
        if app.keyboards.firstMatch.exists { app.swipeDown(); sleep(1) }
        sleep(2); shot("after-keyboard")
        app.swipeUp(); sleep(2); shot("after-swipe-up")
        app.swipeDown(); sleep(2); shot("after-swipe-down")
        // The looks that were still owed from the phone: what a session shows when only answers or only problems are asked for, and a card put away.
        if app.keyboards.firstMatch.exists { tap(0.5, 0.2); sleep(1) }
        if let menu = find(app, ["Menu"], wait: 4) {
            menu.tap(); sleep(3); shot("menu")
            for name in ["Answers", "Problems"] {
                if let b = find(app, [name], wait: 3) { b.tap(); sleep(3); shot("read-" + name.lowercased()) } else { XCTFail("no " + name) }
                if find(app, [name], wait: 1) == nil, let again = find(app, ["Menu"], wait: 3) { again.tap(); sleep(2) }
            }
            find(app, ["All"], wait: 2)?.tap(); sleep(1)
            find(app, ["Cancel", "Close"], wait: 2)?.tap(); sleep(2)
        } else { XCTFail("no menu button") }
        find(app, ["Back"], wait: 3)?.tap(); sleep(2); shot("home-after")
        app.swipeUp(); sleep(2); shot("home-lower")
        if let arch = find(app, ["Archive"], wait: 3) { arch.tap(); sleep(3); shot("archived"); app.swipeUp(); sleep(2); shot("archived-lower") } else { XCTFail("no Archive on any card") }
    }
}
