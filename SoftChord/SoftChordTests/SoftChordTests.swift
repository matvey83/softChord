//
//  SoftChordTests.swift
//  SoftChordTests
//
//  Created by Matvey Adzhigirey on 10/21/26.
//

import SQLite3
import SwiftUI
import Testing
import UIKit
@testable import SoftChord

@Suite(.serialized)
struct SoftChordTests {

    @Test func songMenuListsTheShareCommands() {
        let menu = SongShareMenu.menu(songId: { 1 }, report: { _, _ in })
        let titles = menu.children.compactMap { ($0 as? UIAction)?.title }
        #expect(titles == [
            "Copy song text",
            "Copy song text with chords",
            "Copy as image",
        ])
    }

    /// MIRRORED UI: the web toolbar's buttons, in order, and its zoom steps.
    @Test func songToolbarMatchesTheWebToolbar() {
        var state = SongToolbarState()
        #expect(state.groups.flatMap(\.buttons).map(\.rawValue) == [
            "copy-text", "copy-chords", "copy-image", "print", "transpose-down", "transpose-up",
            "transpose-reset", "zoom-out", "zoom-reset", "zoom-in", "segment-chords", "segment-lyrics",
            "chord-edit", "chord-delete", "chord-undo", "chord-redo",
        ])
        #expect(state.groups.map(\.name) == [
            "Copy and print", "Transpose", "Zoom", "Chords and Lyrics", "Chord", "Undo",
        ])
        #expect(!state.isEnabled(.transposeReset) && !state.isEnabled(.zoomReset) && state.isEnabled(.print))
        #expect(state.isEnabled(.transposeUp) && state.isEnabled(.zoomIn) && state.label(.chordEdit) == "Add chord")
        state.chordMode = false
        state.pending = true
        #expect(state.groups.map(\.name) == [
            "Copy and print", "Zoom", "Chords and Lyrics", "Undo", "Finish editing",
        ])
        #expect(!state.groups.contains { $0.name == "Transpose" })
        #expect(SongZoom.stepped(105, 1) == 110 && SongZoom.stepped(105, -1) == 100 && SongZoom.stepped(50, -1) == 50)
    }

    /// MIRRORED UI: viewer.js layoutToolbar. The widest segment (Chords with Discard
    /// and Save) decides the rows, so they are the same on every segment.
    @Test func songToolbarRowsFollowTheWidestMode() {
        let metrics = SongToolbarMetrics()
        for oneRow in [true, false] {
            let widths = SongToolbarMetrics.modes.map { metrics.rowWidth($0, oneRow: oneRow, width: 700) }
            #expect(widths[0] == metrics.widestRow(oneRow: oneRow, width: 700))
            #expect(widths[0] > widths[1] && widths[0] > widths[2])
        }
        #expect(metrics.rows(width: 1200) == .oneRow)
        #expect(metrics.rows(width: 320) == .editRow && metrics.rows(width: 402) == .editRow)
        // Narrower never gives fewer rows.
        var last = SongToolbarRows.oneRow
        for width in stride(from: CGFloat(1200), through: 320, by: -10) {
            let rows = metrics.rows(width: width)
            let order: [SongToolbarRows] = [.oneRow, .buttonRow, .editRow]
            #expect(order.firstIndex(of: rows)! >= order.firstIndex(of: last)!, "\(width)")
            last = rows
        }
    }

    @Test func songPageMenuAddsChordsAndLyrics() {
        let menu = SongShareMenu.menu(songId: { 1 }, report: { _, _ in }, onSelectSegment: { _ in })
        let titles = menu.children.compactMap { ($0 as? UIAction)?.title }
        #expect(Array(titles.suffix(2)) == ["Chords", "Lyrics"])
        let listMenu = SongShareMenu.menu(songId: { 1 }, report: { _, _ in })
        let listTitles = listMenu.children.compactMap { ($0 as? UIAction)?.title }
        #expect(!listTitles.contains("Chords") && !listTitles.contains("Lyrics"))
    }

    @Test func aNewEmptySongOpensOnLyricsAndExistingSongsOpenOnChords() {
        #expect(SongEditSegment.forOpen(text: "", origin: "new") == .lyrics)
        #expect(SongEditSegment.forOpen(text: "Hello", origin: "new") == .chords)
        #expect(SongEditSegment.forOpen(text: "", origin: "paste") == .chords)
        #expect(SongEditSegment.forOpen(text: "", origin: "import") == .chords)
        #expect(SongEditSegment.forOpen(text: "") == .chords)
        #expect(SongEditSegment.forOpen(text: "A song") == .chords)
    }

    /// The list must not refresh a menu while it is closed. The cell gets one
    /// interaction, and the items are built when that interaction asks for them.
    @Test @MainActor func songRowsInstallOneContextMenu() async {
        let controller = UIHostingController(rootView: ContentView(songs: [
            SongTitle(id: 1, title: "One"),
            SongTitle(id: 2, title: "Two"),
            SongTitle(id: 3, title: "Three"),
        ]))
        let window = show(controller)
        await settle()
        let cells = controller.view.descendants(of: UICollectionViewCell.self)
        #expect(cells.isEmpty == false)
        for cell in cells {
            let menus = cell.interactions.filter { $0 is UIContextMenuInteraction }
            #expect(menus.count == 1)
        }
        window.isHidden = true
    }




    /// MIRRORED UI: the web toolbar. The chord buttons show while chords are
    /// edited, and the song starts below the toolbar, wide or narrow.
    @Test @MainActor func theToolbarShowsTheChordButtonsAndTheSongStartsBelowIt() async throws {
        let title = try #require(try Songbook.titles().first)
        let window = show(UIHostingController(rootView: SongListHarness(song: title)))
        await settle()
        await settle()
        for width: CGFloat in [402, 320, 900, 1000] {
            window.frame = CGRect(x: 0, y: 0, width: width, height: 874)
            window.layoutIfNeeded()
            await settle()
            for name in [
                "Copy song text", "Print / Save as PDF", "Transpose up",
                "Zoom in", "Chords", "Lyrics", "Add chord", "Redo",
            ] {
                #expect(onScreen(name), "\(name) \(width)")
            }
            // Save and Discard wait until the draft is dirty.
            #expect(!onScreen("Save"), "\(width)")
            // Back and the title, then at least one row of buttons (34 pt) on a phone.
            let bottom = window.safeAreaInsets.top + (SongToolbarMetrics().rows(width: width) == .oneRow ? 38 : 34 * 2)
            let chords = try #require(window.descendants(of: UIScrollView.self).first {
                $0.accessibilityIdentifier == "Song chords"
            })
            #expect(chords.convert(chords.bounds, to: window).minY >= bottom - 0.5, "\(width)")
        }
        window.isHidden = true
    }

    /// Reset transpose is dimmed until the song has been moved, and again when Up
    /// and Down cancel out or the song moved a whole octave.
    @Test @MainActor func resetTransposeIsDimmedUntilTheSongIsMoved() async throws {
        let title = try #require(try Songbook.titles().first)
        let window = show(UIHostingController(rootView: SongListHarness(song: title)))
        await settle()
        func resetIsOn() -> Bool { isEnabled("Reset transpose", in: window) }
        #expect(!resetIsOn())
        pressButton("Transpose up", in: window)
        await settle()
        #expect(resetIsOn())
        pressButton("Transpose down", in: window)
        await settle()
        #expect(!resetIsOn())
        for _ in 0..<3 { pressButton("Transpose down", in: window) }
        await settle()
        #expect(resetIsOn())
        pressButton("Reset transpose", in: window)
        await settle()
        #expect(!resetIsOn())
        for _ in 0..<12 { pressButton("Transpose up", in: window) }
        await settle()
        #expect(!resetIsOn())
        window.isHidden = true
    }

    /// Back returns to the list.
    @Test @MainActor func backButtonReturnsToTheSongList() async throws {
        let title = try #require(try Songbook.titles().first)
        let window = show(UIHostingController(rootView: SongListHarness(song: title)))
        await settle()
        #expect(navigationController(in: window.rootViewController)?.viewControllers.count == 2)
        pressBack(in: window)
        await waitUntil(in: window) { view in
            navigationController(in: view.rootViewController)?.viewControllers.count == 1
        }
        #expect(navigationController(in: window.rootViewController)?.viewControllers.count == 1)
        window.isHidden = true

        // With a change not saved, Back asks (Save / Don't Save / Cancel) and stays.
        let asking = show(UIHostingController(rootView: SongListHarness(song: title)))
        await settle()
        pressButton("Transpose up", in: asking)
        await settle()
        pressBack(in: asking)
        await settle()
        #expect(navigationController(in: asking.rootViewController)?.viewControllers.count == 2)
        asking.rootViewController?.presentedViewController?.dismiss(animated: false)
        asking.isHidden = true
    }

    /// MIRRORED UI: viewer.js selectSegment. Flipping Chords and Lyrics keeps
    /// the draft and does not ask. Discard stays on Lyrics and restores the text.
    @Test @MainActor func switchingEditModesKeepsTheDraft() async throws {
        SongSessionEdits.reset()
        defer { SongSessionEdits.reset() }
        let title = try #require(try Songbook.titles().first)
        let window = show(UIHostingController(rootView: SongListHarness(song: title)))
        await settle()
        #expect(onScreen("Add chord"))
        #expect(window.descendants(of: UITextView.self).isEmpty)
        try await openEditor(in: window)
        let field = try #require(window.descendants(of: UITextView.self).first)
        field.selectedRange = NSRange(location: 0, length: 0)
        field.insertText("Q")
        await settle()
        #expect(onScreen("Save"))
        pressButton("Chords", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty && self.onScreen("Add chord")
        }
        #expect(onScreen("Add chord") && onScreen("Save"))
        #expect(onScreen("Transpose up"))
        #expect(window.rootViewController?.presentedViewController == nil, "no question")
        pressButton("Lyrics", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty == false
        }
        let again = try #require(window.descendants(of: UITextView.self).first)
        #expect(again.text.hasPrefix("Q"))
        #expect(!onScreen("Add chord"))
        #expect(!onScreen("Transpose up"))
        pressButton("Discard", in: window)
        await settle()
        let restored = try #require(window.descendants(of: UITextView.self).first)
        #expect(!restored.text.hasPrefix("Q"))
        #expect(!onScreen("Save"))
        #expect(SongSessionEdits.copy(for: title.id) == nil)
        window.isHidden = true
    }

    /// Undo and Redo stay with the draft when the segment flips. Undoing back
    /// to the last save hides Discard and Save; Redo across segments brings
    /// the change back.
    @Test @MainActor func undoFollowsTheDraftAcrossSegmentsAndClearsDirty() async throws {
        SongSessionEdits.reset()
        defer { SongSessionEdits.reset() }
        let title = try #require(try Songbook.titles().first)
        let window = show(UIHostingController(rootView: SongListHarness(song: title)))
        await settle()
        try await openEditor(in: window)
        let field = try #require(window.descendants(of: UITextView.self).first)
        let original = field.text ?? ""
        field.selectedRange = NSRange(location: 0, length: 0)
        field.insertText("Q")
        await settle()
        #expect(onScreen("Save"))
        #expect(isEnabled("Undo", in: window))
        pressButton("Chords", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty && self.onScreen("Add chord")
        }
        #expect(isEnabled("Undo", in: window))
        pressButton("Undo", in: window)
        await settle()
        #expect(!onScreen("Save"))
        #expect(isEnabled("Redo", in: window))
        pressButton("Lyrics", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty == false
        }
        let undone = try #require(window.descendants(of: UITextView.self).first)
        #expect(undone.text == original)
        #expect(!onScreen("Save"))
        #expect(isEnabled("Redo", in: window))
        pressButton("Redo", in: window)
        await settle()
        let redone = try #require(window.descendants(of: UITextView.self).first)
        #expect(redone.text.hasPrefix("Q"))
        #expect(onScreen("Save"))
        window.isHidden = true
    }

    /// Discard on Chords after a lyric edit restores the text and stays on Chords.
    @Test @MainActor func discardOnChordsRestoresALyricEdit() async throws {
        SongSessionEdits.reset()
        defer { SongSessionEdits.reset() }
        let title = try #require(try Songbook.titles().first)
        let window = show(UIHostingController(rootView: SongListHarness(song: title)))
        await settle()
        try await openEditor(in: window)
        let field = try #require(window.descendants(of: UITextView.self).first)
        let original = field.text ?? ""
        field.selectedRange = NSRange(location: 0, length: 0)
        field.insertText("Q")
        await settle()
        pressButton("Chords", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty && self.onScreen("Add chord")
        }
        #expect(onScreen("Save") && onScreen("Add chord"))
        pressButton("Discard", in: window)
        await settle()
        #expect(onScreen("Add chord"))
        #expect(!onScreen("Save"))
        #expect(SongSessionEdits.copy(for: title.id) == nil)
        pressButton("Lyrics", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty == false
        }
        let restored = try #require(window.descendants(of: UITextView.self).first)
        #expect(restored.text == original)
        window.isHidden = true
    }

    /// A transpose is a change to the same draft: Discard and Save show, unless the
    /// song is back at the key it had. Save keeps the key for this run and stays in edit.
    @Test @MainActor func aTransposeIsAChangeToSaveOrDiscard() async throws {
        SongSessionEdits.reset()
        defer { SongSessionEdits.reset() }
        let title = try #require(try Songbook.titles().first)
        let controller = UIHostingController(rootView: NavigationStack(path: .constant([title])) {
            Text("Songs")
                .toolbar(.hidden, for: .navigationBar)
                .navigationDestination(for: SongTitle.self) { song in
                    SongPage(song: song)
                }
        })
        let window = show(controller)
        await settle()
        #expect(!onScreen("Save"))
        pressButton("Transpose up", in: window)
        await settle()
        #expect(onScreen("Discard") && onScreen("Save"))
        pressButton("Transpose down", in: window)
        await settle()
        #expect(!onScreen("Save"))
        pressButton("Transpose up", in: window)
        pressButton("Transpose up", in: window)
        await settle()
        pressButton("Discard", in: window)
        await settle()
        #expect(!onScreen("Save"))
        #expect(SongSessionEdits.copy(for: title.id) == nil)
        pressButton("Transpose up", in: window)
        await settle()
        pressButton("Save", in: window)
        await settle()
        #expect(!onScreen("Save"))
        #expect(onScreen("Add chord"))
        #expect(SongSessionEdits.copy(for: title.id)?.steps == 1)
        // From the kept key, Reset is a change again.
        pressButton("Reset transpose", in: window)
        await settle()
        #expect(onScreen("Save"))
        window.isHidden = true
    }



    /// Switching from Lyrics to Chords waits for the keyboard. The field has
    /// to still be on screen when the keyboard starts hiding. Back from a clean
    /// draft returns to the list.
    @Test @MainActor func closingTheEditorWaitsForTheKeyboard() async throws {
        let song = try #require(Songbook.titles().first)
        let window = show(UIHostingController(rootView: SongListHarness(song: song)))
        await settle()
        try await openEditor(in: window)
        pressButton("Chords", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty
        }
        #expect(window.descendants(of: UITextView.self).isEmpty)
        #expect(onScreen("Add chord") && onScreen("Zoom in"))

        try await openEditor(in: window)
        let editor = try #require(window.descendants(of: UITextView.self).first)
        let stillUpAtHideStart = KeyboardHideNote()
        let willHide = NotificationCenter.default.addObserver(
            forName: UIResponder.keyboardWillHideNotification,
            object: nil,
            queue: .main
        ) { _ in
            stillUpAtHideStart.editorWasOnScreen = editor.window != nil
            stillUpAtHideStart.hideStarted = true
        }
        #expect(editor.becomeFirstResponder())
        await settle()
        pressButton("Chords", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty
        }
        NotificationCenter.default.removeObserver(willHide)
        if stillUpAtHideStart.hideStarted {
            #expect(stillUpAtHideStart.editorWasOnScreen)
        }
        #expect(window.descendants(of: UITextView.self).isEmpty)
        window.isHidden = true

        let editBack = show(UIHostingController(rootView: SongListHarness(song: song)))
        await settle()
        try await openEditor(in: editBack)
        editBack.descendants(of: UITextView.self).first?.becomeFirstResponder()
        await settle()
        pressBack(in: editBack)
        // The Back button leaves with the chrome, before the page pops.
        await waitUntil(in: editBack) { view in
            navigationController(in: view.rootViewController)?.viewControllers.count == 1
        }
        #expect(navigationController(in: editBack.rootViewController)?.viewControllers.count == 1)
        editBack.isHidden = true

        // A tap outside the field resigns it before Back runs. The page has
        // to stay up until that hide finishes, then return to the list.
        let tappedAway = show(UIHostingController(rootView: SongListHarness(song: song)))
        await settle()
        try await openEditor(in: tappedAway)
        let typing = try #require(tappedAway.descendants(of: UITextView.self).first)
        #expect(typing.becomeFirstResponder())
        await settle()
        // The hide can already be over when resign returns: the simulator
        // may show no software keyboard, or finish the hide at once. Only a
        // hide that is still running has to hold the page.
        let tapHide = KeyboardHideNote()
        let center = NotificationCenter.default
        let tapWillHide = center.addObserver(
            forName: UIResponder.keyboardWillHideNotification,
            object: nil,
            queue: .main
        ) { _ in
            tapHide.hideStarted = true
        }
        let tapDidHide = center.addObserver(
            forName: UIResponder.keyboardDidHideNotification,
            object: nil,
            queue: .main
        ) { _ in
            tapHide.hideFinished = true
        }
        #expect(typing.resignFirstResponder())
        let hideStillRunning = tapHide.hideStarted && !tapHide.hideFinished
        pressBack(in: tappedAway)
        if hideStillRunning {
            #expect(navigationController(in: tappedAway.rootViewController)?.viewControllers.count == 2)
        }
        await waitUntil(in: tappedAway) { view in
            navigationController(in: view.rootViewController)?.viewControllers.count == 1
        }
        #expect(navigationController(in: tappedAway.rootViewController)?.viewControllers.count == 1)
        center.removeObserver(tapWillHide)
        center.removeObserver(tapDidHide)
        tappedAway.isHidden = true
    }

    /// Copy and Add to Photos from the list use the edit saved for this run.
    @Test @MainActor func copiedSongUsesTheEditSavedForThisRun() throws {
        SongSessionEdits.reset()
        defer { SongSessionEdits.reset() }
        let song = try #require(Songbook.titles().first)
        let stored = try Songbook.source(id: song.id)
        #expect(try SongSessionEdits.shownSource(id: song.id) == stored)
        SongSessionEdits.save(id: song.id, text: stored.text + "§kept", chords: nil)
        let shown = try SongSessionEdits.shownSource(id: song.id)
        #expect(shown.text == stored.text + "§kept")
        #expect(shown.chords == stored.chords)
    }

    /// Save keeps the letters for this run. Opening the song again shows them.
    /// Saving the songbook text again drops that copy. The file is not written.
    @Test @MainActor func savedSongTextStaysForThisRun() async throws {
        SongSessionEdits.reset()
        defer { SongSessionEdits.reset() }
        let song = try #require(Songbook.titles().first)
        let first = show(UIHostingController(rootView: NavigationStack {
            SongPage(song: song)
        }))
        await settle()
        try await openEditor(in: first)
        let editor = try #require(first.descendants(of: UITextView.self).first)
        let original = editor.text ?? ""
        let marked = original + "§keep"
        editor.text = marked
        editor.delegate?.textViewDidChange?(editor)
        await settle()
        pressButton("Save", in: first)
        await waitUntil(in: first) { view in
            view.descendants(of: UITextView.self).isEmpty && self.onScreen("Add chord")
        }
        #expect(onScreen("Add chord"))
        #expect(SongSessionEdits.copy(for: song.id)?.text == marked)
        first.rootViewController = nil
        first.isHidden = true
        await settle()

        let second = show(UIHostingController(rootView: NavigationStack {
            SongPage(song: song)
        }))
        await settle()
        #expect(onScreen("Add chord"))
        try await openEditor(in: second)
        let again = try #require(second.descendants(of: UITextView.self).first)
        #expect(again.text == marked)

        again.text = original
        again.delegate?.textViewDidChange?(again)
        await settle()
        pressButton("Save", in: second)
        await waitUntil(in: second) { view in
            view.descendants(of: UITextView.self).isEmpty && self.onScreen("Add chord")
        }
        #expect(SongSessionEdits.copy(for: song.id) == nil)
        second.rootViewController = nil
        second.isHidden = true
        await settle()

        let third = show(UIHostingController(rootView: NavigationStack {
            SongPage(song: song)
        }))
        await settle()
        await waitUntil(in: third) { _ in self.onScreen("Add chord") }
        try await openEditor(in: third)
        let restored = try #require(third.descendants(of: UITextView.self).first)
        #expect(restored.text == original)
        third.isHidden = true
    }

    @MainActor private func openEditor(in window: UIWindow) async throws {
        pressButton("Lyrics", in: window)
        await waitUntil(in: window) { view in
            view.descendants(of: UITextView.self).isEmpty == false
        }
        #expect(window.descendants(of: UITextView.self).isEmpty == false)
    }

    @MainActor private func pressBack(in window: UIWindow) {
        pressButton("Back", in: window)
    }

    /// The toolbar button shown now with this label (Back is nil).
    @MainActor private func toolbarButton(_ label: String) -> SongToolbarButton? {
        guard let state = SongToolbarTesting.shown?.state else {
            return nil
        }
        return state.groups.flatMap(\.buttons).first { state.label($0) == label }
    }

    @MainActor private func onScreen(_ label: String) -> Bool {
        toolbarButton(label) != nil
    }

    @MainActor private func isEnabled(_ label: String, in window: UIWindow) -> Bool {
        guard let button = toolbarButton(label), let state = SongToolbarTesting.shown?.state else {
            return false
        }
        return state.isEnabled(button)
    }

    @MainActor private func pressButton(_ title: String, in window: UIWindow) {
        if title == "Back" {
            SongToolbarTesting.shown?.back()
        } else if let button = toolbarButton(title), isEnabled(title, in: window) {
            SongToolbarTesting.shown?.press(button)
        }
    }

    @MainActor private func performMenuAction(_ title: String, in window: UIWindow) throws {
        pressButton(title, in: window)
    }

    @MainActor private func waitUntil(in window: UIWindow, _ done: (UIWindow) -> Bool) async {
        for _ in 0..<40 {
            if done(window) {
                return
            }
            await Task.yield()
            try? await Task.sleep(for: .milliseconds(50))
        }
    }

    @MainActor private func navigationController(in controller: UIViewController?) -> UINavigationController? {
        guard let controller else {
            return nil
        }
        if let navigation = controller as? UINavigationController {
            return navigation
        }
        for child in controller.children {
            if let found = navigationController(in: child) {
                return found
            }
        }
        return nil
    }


    @Test func songTextMatchesTheEditorLayout() {
        let chords = [
            SongChord(characterNum: 0, noteId: 0, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false),
            SongChord(characterNum: 5, noteId: 9, chordTypeId: 1, bassNoteId: -1, marker: "", inParentheses: false),
            SongChord(characterNum: 26, noteId: 7, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false),
        ]
        let text = "Test line one\nTest line two"
        let withChords = SongText.render(text: text, chords: chords, includeChords: true)
        #expect(withChords == "C    Am\r\nTest line one\r\n" + String(repeating: " ", count: 12) + "G\r\nTest line two")

        let plain = SongText.render(text: text, chords: chords, includeChords: false)
        #expect(plain == "Test line one\r\nTest line two")
    }

    @Test func songTextNamesStartAboveTheirLetterAndKeepASpaceBetween() {
        // Am on the S, D on the h (moved past a space after Am), Em on the last e.
        let chords = [chord(at: 10, note: 4, type: 1), chord(at: 1, note: 2), chord(at: 0, note: 9, type: 1)]
        let rendered = SongText.render(text: "Shine on me", chords: chords, includeChords: true)
        #expect(rendered == "Am D" + String(repeating: " ", count: 6) + "Em\r\nShine on me")
    }

    @Test func sheetAnchorsChordsOnTheirLetters() {
        let chords = [
            SongChord(characterNum: 0, noteId: 0, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false),
            SongChord(characterNum: 5, noteId: 9, chordTypeId: 1, bassNoteId: -1, marker: "", inParentheses: false),
            SongChord(characterNum: 26, noteId: 7, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false),
        ]
        let lines = SongText.sheet(text: "Test line one\nTest line two", chords: chords)
        #expect(lines.map(\.lyric) == ["Test line one", "Test line two"])
        #expect(lines[0].chords == [
            SongSheetChord(anchor: 0, text: "C"),
            SongSheetChord(anchor: 5, text: "Am"),
        ])
        #expect(lines[1].chords == [SongSheetChord(anchor: 12, text: "G")])
    }

    @Test func chordTextKeepsMarkerBassAndParentheses() {
        let chord = SongChord(
            characterNum: 0, noteId: 0, chordTypeId: 0, bassNoteId: 4, marker: "1", inParentheses: true)
        let rendered = SongText.render(text: "Hello world", chords: [chord], includeChords: true)
        #expect(rendered == "(1:C/E)\r\nHello world")
    }

    @Test func editingLyricsKeepsAChordOnItsLetter() {
        let chord = SongChord(
            characterNum: 4, noteId: 0, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false)
        let inserted = SongLyricChords.moved([chord], from: "Hello", to: "HeXllo")
        #expect(inserted.map(\.characterNum) == [5])

        let onTheFirstLetter = SongChord(
            characterNum: 0, noteId: 7, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false)
        let deleted = SongLyricChords.moved([onTheFirstLetter, chord], from: "Hello", to: "ello")
        #expect(deleted.map(\.characterNum) == [3])
    }

    /// Back with a dirty draft asks Save, Don't Save, or Cancel, from Chords
    /// and from Lyrics. Cancel stays; Don't Save restores the start; Save keeps
    /// the edit.
    @Test func dirtyLeavePromptActionsFromChordsAndLyrics() {
        #expect(SongLeavePrompt.actions == ["Save", "Don\u{2019}t Save", "Cancel"])
        #expect(SongLeavePrompt.shouldAsk(dirty: true) && !SongLeavePrompt.shouldAsk(dirty: false))
        #expect(SongLeavePrompt.outcome(for: .cancel) == .stay)
        #expect(SongLeavePrompt.outcome(for: .save) == .leave(save: true))
        #expect(SongLeavePrompt.outcome(for: .dontSave) == .leave(save: false))
        #expect(SongLeavePrompt.title(for: "Song").contains("Song"))
        #expect(!SongLeavePrompt.message.isEmpty)

        let startChords = [SongChord.from(text: "C", characterNum: 0)]
        for segment in [SongEditSegment.chords, SongEditSegment.lyrics] {
            var draft = SongDraftHistory(text: "Hello", chords: startChords)
            let start = draft.current
            if segment == .lyrics {
                draft.push(SongChordEditState(text: "QHello", chords: draft.chords))
            } else {
                draft.push(SongChordEditState(
                    text: draft.text,
                    chords: SongLyricChords.replaced(draft.chords, at: 0, withText: "G", steps: 0)))
            }
            #expect(SongLeavePrompt.shouldAsk(dirty: draft.current != start), "\(segment)")

            var cancelled = draft
            var cancelledStart = start
            #expect(SongLeavePrompt.applying(.cancel, to: &cancelled, start: &cancelledStart) == .stay)
            #expect(cancelled == draft && cancelledStart == start)

            var discarded = draft
            var discardedStart = start
            #expect(SongLeavePrompt.applying(.dontSave, to: &discarded, start: &discardedStart) == .leave(save: false))
            #expect(discarded.current == start)
            #expect(discardedStart == start)
            #expect(!SongLeavePrompt.shouldAsk(dirty: discarded.current != discardedStart))

            var kept = draft
            var keptStart = start
            #expect(SongLeavePrompt.applying(.save, to: &kept, start: &keptStart) == .leave(save: true))
            #expect(kept.current == draft.current)
            #expect(keptStart == draft.current)
            #expect(!SongLeavePrompt.shouldAsk(dirty: kept.current != keptStart))
        }
    }

    /// One drag is one undo step. Later finger moves update that step, so
    /// Redo, and Undo after a later edit, restore the drop, not the first landing.
    @Test func draggingThenUndoAndRedoRestoresTheDrop() {
        var draft = SongDraftHistory(
            text: "Hi you\nab",
            chords: [
                SongChord.from(text: "G", characterNum: 5),
                SongChord.from(text: "D", characterNum: 7),
            ])
        draft.beginDrag()
        var at = 5
        let first = draft.moveChord(from: at, to: at + 1, roomAt: at)
        at = first.moved(at + 1)
        let firstState = draft.states[draft.index]
        for _ in 0..<4 {
            let moved = draft.moveChord(from: at, to: at + 1, roomAt: at)
            at = moved.moved(at + 1)
        }
        let dropText = draft.text
        let dropChords = draft.chords
        #expect(draft.text != "Hi you\nab")
        #expect(dropChords.map(\.characterNum) != [5, 7])
        #expect(draft.states[draft.index] != firstState)
        #expect(draft.states[draft.index] == SongChordEditState(text: dropText, chords: dropChords))

        draft.undo()
        #expect(draft.text == "Hi you\nab")
        #expect(draft.chords.map(\.characterNum) == [5, 7])

        draft.redo()
        #expect(draft.text == dropText)
        #expect(draft.chords == dropChords)

        // A later edit, then Undo, still returns to the drop, not the first step.
        draft.push(SongChordEditState(
            text: dropText,
            chords: SongLyricChords.replaced(dropChords, at: at, withText: "C", steps: 0)))
        #expect(draft.chords != dropChords)
        draft.undo()
        #expect(draft.text == dropText)
        #expect(draft.chords == dropChords)
    }

    /// A drag that ends on the letter it started on is not an undo step.
    @Test func draggingBackToTheStartDoesNotLeaveAnUndoStep() {
        let startChords = [SongChord.from(text: "G", characterNum: 0)]
        var draft = SongDraftHistory(text: "Hello", chords: startChords)
        draft.beginDrag()
        let away = draft.moveChord(from: 0, to: 4, roomAt: 0)
        #expect(draft.canUndo)
        #expect(draft.chords.map(\.characterNum) != [0])
        _ = draft.moveChord(from: away.moved(4), to: 0, roomAt: away.moved(4))
        #expect(draft.current == SongChordEditState(text: "Hello", chords: startChords))
        #expect(!draft.canUndo)
        #expect(!draft.dragRecorded)
        #expect(draft.states.count == 1)
    }

    @Test func draggingAChordAttachesItToAnotherLetter() {
        let chord = SongChord(
            characterNum: 0, noteId: 0, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false)
        let other = SongChord(
            characterNum: 4, noteId: 7, chordTypeId: 1, bassNoteId: -1, marker: "", inParentheses: false)
        let moved = SongLyricChords.reattached([chord, other], from: 0, to: 2)
        #expect(moved.map(\.characterNum) == [2, 4])
        // A letter never gets two chords, and no chord is dropped.
        let occupied = SongLyricChords.reattached([chord, other], from: 0, to: 4)
        #expect(occupied == [chord, other])
        #expect(SongLyricChords.reattached([chord], from: 0, to: 0).map(\.characterNum) == [0])
    }

    @Test func aPressInsideAChordBoxPicksThatLetter() {
        let boxes = [
            SongChordBoxes.Box(characterNum: 0, rect: CGRect(x: 10, y: 8, width: 20, height: 12)),
            SongChordBoxes.Box(characterNum: 4, rect: CGRect(x: 40, y: 8, width: 24, height: 12)),
        ]
        #expect(SongChordBoxes.characterNum(at: CGPoint(x: 50, y: 14), boxes: boxes) == 4)
        // The border is the letter's, so a tap there can still edit the text.
        #expect(SongChordBoxes.characterNum(at: CGPoint(x: 10, y: 14), boxes: boxes) == nil)
        #expect(SongChordBoxes.characterNum(at: CGPoint(x: 30, y: 14), boxes: boxes) == nil)
    }

    @Test func aPressBesideAChordPicksThatLetter() {
        let boxes = [
            SongChordBoxes.Box(characterNum: 4, rect: CGRect(x: 40, y: 8, width: 24, height: 12)),
        ]
        let beside = CGPoint(x: 36, y: 14)
        #expect(SongChordBoxes.characterNum(at: beside, boxes: boxes, slop: SongChordPick.slop) == 4)
        #expect(SongChordBoxes.characterNum(at: beside, boxes: boxes) == nil)
    }

    @Test func aTapOnTheSelectedLetterEditsItsChord() {
        // A letter with no chord, pressed again, is a new chord.
        #expect(SongChordPick.action(
            selected: 2, hit: 2, pressedSelectedChord: false, selectedHasChord: false) == .edit)
        // The selected chord's letter, pressed below the chord, edits it as well.
        #expect(SongChordPick.action(
            selected: 4, hit: 4, pressedSelectedChord: false, selectedHasChord: true) == .edit)
        // The chord itself still drags first. A tap in place edits it.
        #expect(SongChordPick.action(
            selected: 4, hit: 4, pressedSelectedChord: true, selectedHasChord: true) == .drag)
    }

    @Test func aTypedChordReplacesOrAddsTheChordOnThatLetter() {
        let c = SongChord.from(text: "C", characterNum: 0)
        let g = SongChord.from(text: "G", characterNum: 6)
        let replaced = SongLyricChords.replaced([c, g], at: 0, withText: "Am7/G", steps: 0)
        #expect(replaced.map(\.characterNum) == [0, 6])
        #expect(SoftchordChords.chordText(replaced[0], prefer: 2) == "Am7/G")
        #expect(replaced[1] == g)
        let added = SongLyricChords.replaced([c, g], at: 3, withText: "F", steps: 0)
        #expect(added.map(\.characterNum) == [0, 3, 6])
        #expect(SongLyricChords.deleted(added, at: 3) == [c, g])
        #expect(SongLyricChords.deleted([c, g], at: 1) == [c, g])
    }

    /// MIRRORED: chord_edit.test.js and test_song.py TestChordRoom use the same
    /// text and moves.
    @Test func chordRoomRightOfTheLine() {
        var text = "Hi you\nab"
        var chords = [SongChord.from(text: "G", characterNum: 5), SongChord.from(text: "D", characterNum: 7)]
        var at = 5
        for _ in 0..<10 {
            let moved = SongLyricChords.movedWithRoom(chords, in: text, from: at, to: at + 1, roomAt: at)
            text = moved.text
            chords = moved.chords
            at = moved.moved(at + 1)
        }
        #expect(text == "Hi you" + String(repeating: " ", count: 10) + "\nab")
        #expect(chords.map(\.characterNum) == [15, 17])
        #expect(SongLyricChords.withRoom(chords, in: text, at: 15).count == 0)
        // Dragged back onto the line, the spaces go again.
        let back = SongLyricChords.movedWithRoom(chords, in: text, from: 15, to: 3, roomAt: nil)
        #expect(back.text == "Hi you\nab")
        #expect(back.chords.map(\.characterNum) == [3, 7])
        #expect(back.moved(3) == 3)
        // A delete takes away the spaces only that chord needed; other lines keep theirs.
        let deleted = SongLyricChords.tidied(
            SongLyricChords.deleted(chords, at: 15), in: text + "  ", touched: [15])
        #expect(deleted.text == "Hi you\nab  ")
        #expect(deleted.chords.map(\.characterNum) == [7])
    }

    /// The hardware keyboard's Left and Right arrows in Edit chords (SongPage
    /// nudgeSelectedChord). MIRRORED: test_song.py TestChordRoom
    /// test_arrows_add_and_take_away_spaces_with_undo_delete_and_save and
    /// chord_edit.test.js "a chord moves up to 10 letters right of its line".
    @Test func chordRoomArrowKeys() {
        var text = "Hi you\nab"
        var chords = [SongChord.from(text: "G", characterNum: 5), SongChord.from(text: "D", characterNum: 7)]
        var at = 5
        func nudge(_ direction: Int) -> Bool {
            guard let step = SongLyricChords.nudgedWithRoom(chords, in: text, from: at, direction: direction) else {
                return false
            }
            text = step.tidy.text
            chords = step.tidy.chords
            at = step.chordAt
            return true
        }
        var moved = nudge(1)
        #expect(moved)
        #expect(text == "Hi you \nab")
        #expect(chords.map(\.characterNum) == [6, 8])
        for _ in 0..<9 {
            moved = nudge(1)
            #expect(moved)
        }
        #expect(text == "Hi you" + String(repeating: " ", count: 10) + "\nab")
        #expect(chords.map(\.characterNum) == [15, 17])
        moved = nudge(1)
        #expect(!moved, "no more than 10")
        for _ in 0..<10 {
            moved = nudge(-1)
            #expect(moved)
        }
        #expect(text == "Hi you\nab")
        #expect(chords.map(\.characterNum) == [5, 7])
        #expect(at == 5)
        // No chord on the letter, or a line break that way: nothing moves.
        #expect(SongLyricChords.nudgedWithRoom(chords, in: text, from: 4, direction: 1) == nil)
        #expect(SongLyricChords.nudgedWithRoom(chords, in: text, from: 7, direction: -1) == nil)
    }

    /// SongPage nudgeSelectedChord goes through SongDraftHistory.nudgeChord:
    /// each arrow that moves the chord is exactly one push (one undo step),
    /// and an arrow that cannot move it pushes nothing.
    @Test func eachChordNudgeIsOneUndoStep() {
        var draft = SongDraftHistory(
            text: "Hi you\nab",
            chords: [SongChord.from(text: "G", characterNum: 5), SongChord.from(text: "D", characterNum: 7)])
        let start = draft.current

        let first = draft.nudgeChord(at: 5, direction: 1)
        #expect(first == 6)
        #expect(draft.states.count == 2)
        #expect(draft.index == 1)
        #expect(draft.text == "Hi you \nab")
        #expect(draft.chords.map(\.characterNum) == [6, 8])

        let second = draft.nudgeChord(at: 6, direction: 1)
        #expect(second == 7)
        #expect(draft.states.count == 3)
        #expect(draft.index == 2)
        let afterTwo = draft.current

        // No chord on the letter, or a line break that way: no push.
        #expect(draft.nudgeChord(at: 4, direction: 1) == nil)
        #expect(draft.nudgeChord(at: 9, direction: -1) == nil)
        #expect(draft.states.count == 3)
        #expect(draft.current == afterTwo)

        // One undo per nudge.
        draft.undo()
        #expect(draft.text == "Hi you \nab")
        #expect(draft.chords.map(\.characterNum) == [6, 8])
        draft.undo()
        #expect(draft.current == start)
        #expect(!draft.canUndo)

        // Left from the start position is also one push.
        #expect(draft.nudgeChord(at: 5, direction: -1) != nil)
        #expect(draft.states.count == 2)
        #expect(draft.index == 1)
        #expect(!draft.canRedo)
    }

    /// Positions are Unicode scalars (code points): the emoji is one.
    /// MIRRORED: test_song.py TestChordRoom
    /// test_arrows_count_code_points_on_cyrillic_and_emoji and chord_edit.test.js
    /// "room right of the line counts code points on Cyrillic and emoji".
    @Test func chordRoomOnCyrillicAndEmoji() {
        var text = "Да 🎵\nab"
        var chords = [SongChord.from(text: "G", characterNum: 3), SongChord.from(text: "D", characterNum: 5)]
        var at = 3
        func nudge(_ direction: Int) -> Bool {
            guard let step = SongLyricChords.nudgedWithRoom(chords, in: text, from: at, direction: direction) else {
                return false
            }
            text = step.tidy.text
            chords = step.tidy.chords
            at = step.chordAt
            return true
        }
        var moved = nudge(1)
        #expect(moved)
        #expect(text == "Да 🎵 \nab")
        #expect(chords.map(\.characterNum) == [4, 6])
        for _ in 0..<9 {
            moved = nudge(1)
            #expect(moved)
        }
        #expect(text == "Да 🎵" + String(repeating: " ", count: 10) + "\nab")
        #expect(chords.map(\.characterNum) == [13, 15])
        moved = nudge(1)
        #expect(!moved, "no more than 10")
        for _ in 0..<10 {
            moved = nudge(-1)
            #expect(moved)
        }
        #expect(text == "Да 🎵\nab")
        #expect(chords.map(\.characterNum) == [3, 5])
        #expect(at == 3)
    }

    @Test func aChordTypedWhileTransposedIsStoredUntransposed() {
        let text = "Hello there"
        // Stored C and G, shown two steps up as D and A.
        let stored = [SongChord.from(text: "C", characterNum: 0), SongChord.from(text: "G", characterNum: 6)]
        let shown = SongTranspose.shifted(stored, by: 2)
        #expect(SongText.displayedChordText(text: text, chords: shown, characterNum: 0) == "D")
        #expect(SongText.displayedChordText(text: text, chords: shown, characterNum: 6) == "A")
        #expect(SongText.displayedChordText(text: text, chords: shown, characterNum: 1) == nil)

        // The user types Em over the D. Stored is Dm, which draws as Em again.
        let edited = SongLyricChords.replaced(stored, at: 0, withText: "Em", steps: 2)
        #expect(edited[0].noteId == 2)
        #expect(edited[0].chordTypeId == 1)
        #expect(edited[1] == stored[1])
        let redrawn = SongTranspose.shifted(edited, by: 2)
        #expect(SongText.displayedChordText(text: text, chords: redrawn, characterNum: 0) == "Em")

        // A suffix this app does not know and a bass note shift with the root.
        let rich = SongLyricChords.replaced(stored, at: 6, withText: "Bmaj9/F#", steps: 2)
        #expect(rich[1].noteId == 9)
        #expect(rich[1].bassNoteId == 4)
        #expect(rich[1].suffix == "maj9")
        let shownRich = SongTranspose.shifted(rich, by: 2)
        #expect(SongText.displayedChordText(text: text, chords: shownRich, characterNum: 6) == "Bmaj9/F♯")

        // Text that is not a chord is an unrecognized chord that keeps its text, and no step changes it.
        let unknown = SongLyricChords.replaced(stored, at: 6, withText: "N.C.", steps: 5)
        #expect(unknown[1].unknown)
        #expect(SongText.displayedChordText(
            text: text, chords: SongTranspose.shifted(unknown, by: 5), characterNum: 6) == "N.C.")
    }

    @Test func movingAChordWhileTransposedKeepsItsStoredName() {
        let text = "Hello there"
        let stored = [SongChord.from(text: "C", characterNum: 0)]
        let moved = SongLyricChords.reattached(stored, from: 0, to: 3)
        #expect(moved[0].noteId == 0)
        #expect(SongText.displayedChordText(
            text: text, chords: SongTranspose.shifted(moved, by: 2), characterNum: 3) == "D")
    }

    @Test func theChordSheetPreviewsTheTypedText() {
        #expect(SongLyricChords.preview(ofTyped: "Bbm7") == "Shown as B♭m7")
        #expect(SongLyricChords.preview(ofTyped: "xyz") == "Not a chord. Start with a note from A to G.")
        #expect(SongLyricChords.preview(ofTyped: "") == "Not a chord. Start with a note from A to G.")
    }

    /// The chord sheet turns the field red and blocks OK and Return for text that is not a
    /// valid chord. Valid means a note A to G first, the same test transposing relies on.
    @Test func theChordSheetOnlyAcceptsValidChords() {
        for text in ["asdf", "", "   ", "?", "xyz", "N.C.", "m7"] {
            let entry = SongLyricChords.ChordEntry(text: text)
            #expect(entry.showsRed, "\(text)")
            #expect(!entry.canSave, "\(text)")
            #expect(entry.footer == "Not a chord. Start with a note from A to G.", "\(text)")
        }
        for text in ["C", "Bb", "F#m7/C#", "Em7/G", "Аm", "Сmaj7", "(Am)", "v:Am", "Gsus2add9"] {
            let entry = SongLyricChords.ChordEntry(text: text)
            #expect(!entry.showsRed, "\(text)")
            #expect(entry.canSave, "\(text)")
            #expect(entry.footer.hasPrefix("Shown as "), "\(text)")
        }
        // An empty chord shows "?", so it opens red.
        #expect(SongLyricChords.ChordEntry(text: "?").showsRed)
    }

    @Test func aSecondPressClearsTheSelectedLetter() {
        #expect(SongChordPick.action(
            selected: nil, hit: 4, pressedSelectedChord: true, selectedHasChord: true) == .select(4))
        #expect(SongChordPick.action(
            selected: 4, hit: 4, pressedSelectedChord: true, selectedHasChord: true) == .drag)
        #expect(SongChordPick.action(
            selected: 4, hit: 1, pressedSelectedChord: false, selectedHasChord: true) == .clear)
        #expect(SongChordPick.action(
            selected: 4, hit: nil, pressedSelectedChord: false, selectedHasChord: true) == .clear)
        // A letter with no chord can be selected, and a later press is not a drag.
        #expect(SongChordPick.action(
            selected: nil, hit: 2, pressedSelectedChord: false, selectedHasChord: false) == .select(2))
        #expect(SongChordPick.action(
            selected: 2, hit: 5, pressedSelectedChord: false, selectedHasChord: false) == .clear)
        #expect(SongChordPick.action(
            selected: nil, hit: nil, pressedSelectedChord: false, selectedHasChord: false) == nil)
    }

    /// The edit-mode chord layer is laid out in the text view's coordinates.
    /// Those stay put when the song scrolls, so the chords can scroll with the letters.
    @Test @MainActor func caretRectStaysWithTheDocumentWhileScrolling() {
        let frame = CGRect(x: 0, y: 0, width: 220, height: 140)
        let view = UITextView(frame: frame)
        view.font = UIFont(name: "TimesNewRomanPSMT", size: 20)
        view.textContainerInset = UIEdgeInsets(top: 16, left: 16, bottom: 16, right: 16)
        view.text = String(repeating: "Line of lyric text here\n", count: 40)
        let window = UIWindow(windowScene: windowScene())
        window.frame = frame
        window.addSubview(view)
        window.makeKeyAndVisible()
        view.layoutIfNeeded()
        let before = view.caretRect(for: view.beginningOfDocument)
        #expect(before.isNull == false)
        view.setContentOffset(CGPoint(x: 0, y: 100), animated: false)
        view.layoutIfNeeded()
        #expect(view.contentOffset.y > 40)
        let after = view.caretRect(for: view.beginningOfDocument)
        #expect(abs(before.minY - after.minY) < 1)
    }

    /// A chord overlay sized to the song must not stretch the song.
    @Test @MainActor func textViewContentSizeIgnoresAnOverlay() {
        let frame = CGRect(x: 0, y: 0, width: 220, height: 140)
        let view = UITextView(frame: frame)
        view.font = UIFont(name: "TimesNewRomanPSMT", size: 20)
        view.text = "Hello\nWorld\n"
        let window = UIWindow(windowScene: windowScene())
        window.frame = frame
        window.addSubview(view)
        window.makeKeyAndVisible()
        view.layoutIfNeeded()
        let before = view.contentSize
        #expect(before.height > 20)
        let overlay = UIView(frame: CGRect(origin: .zero, size: before))
        overlay.isUserInteractionEnabled = false
        view.addSubview(overlay)
        view.layoutIfNeeded()
        #expect(abs(view.contentSize.height - before.height) < 1)
        #expect(abs(view.contentSize.width - before.width) < 1)
    }

    @MainActor private func windowScene() -> UIWindowScene {
        let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
        precondition(scene != nil)
        return scene!
    }

    @MainActor private func show(_ controller: UIViewController) -> UIWindow {
        let window = UIWindow(windowScene: windowScene())
        window.frame = CGRect(x: 0, y: 0, width: 402, height: 874)
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.layoutIfNeeded()
        return window
    }

    @MainActor private func settle() async {
        for _ in 0..<8 {
            await Task.yield()
            await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) {
                    continuation.resume()
                }
            }
        }
    }

    @Test func chordsWithNoLetterAreNotDrawnAndDoNotCrash() {
        // "ab\ncd": index 2 is the line break, 5 is the end, 99 is far past it.
        let text = "ab\ncd"
        let letters = [chord(at: 0, note: 0, type: 0), chord(at: 3, note: 7, type: 0)]
        for stray in [2, 5, 99, -1] {
            let chords = letters + [chord(at: stray, note: 3, type: 0)]
            let lines = SongText.sheet(text: text, chords: chords)
            #expect(lines[0].chords.map(\.anchor) == [0])
            #expect(lines[1].chords.map(\.anchor) == [0])
            let rendered = SongText.render(text: text, chords: chords, includeChords: true)
            #expect(rendered == "C\r\nab\r\nG\r\ncd")
        }
        // A name longer than its line runs past its end.
        let long = SongChord(
            characterNum: 1, noteId: 0, chordTypeId: 11, bassNoteId: 7, marker: "", inParentheses: false)
        #expect(SongText.render(text: "Oh", chords: [long], includeChords: true) == " C°/G\r\nOh")
    }

    @Test func blankLinesStayInTheSheet() {
        let lines = SongText.sheet(text: "One\n\nTwo", chords: [])
        #expect(lines.map(\.lyric) == ["One", "", "Two"])
    }

    @Test func anEmptySongRendersAndSheetsWithoutCrashing() {
        #expect(SongText.render(text: "", chords: [], includeChords: true) == "")
        #expect(SongText.sheet(text: "", chords: []).map(\.lyric) == [""])
        _ = SongText.render(text: "\n", chords: [], includeChords: false)
        _ = SongText.sheet(text: "\n", chords: [])
    }

    @Test func aMajorSpellsSharps() {
        let chords = progression([(9, 0), (4, 0), (6, 1), (2, 0)], times: 3)
        let rendered = SongText.render(text: String(repeating: "x", count: 80), chords: chords, includeChords: true)
        #expect(rendered.contains("F♯"))
        #expect(!rendered.contains("G♭"))
    }

    @Test func bFlatMajorSpellsFlats() {
        let chords = progression([(10, 0), (5, 0), (7, 1), (3, 0)], times: 3)
        let rendered = SongText.render(text: String(repeating: "x", count: 80), chords: chords, includeChords: true)
        #expect(rendered.contains("B♭"))
        #expect(rendered.contains("E♭"))
        #expect(!rendered.contains("A♯"))
    }

    @Test func cMajorSpellsCSharpAndEFlat() {
        var chords = progression([(0, 0), (7, 0), (9, 1)], times: 4)
        chords.append(chord(at: 80, note: 1))
        chords.append(chord(at: 84, note: 3))
        let rendered = SongText.render(text: String(repeating: "x", count: 100), chords: chords, includeChords: true)
        #expect(rendered.contains("C♯"))
        #expect(rendered.contains("E♭"))
        #expect(!rendered.contains("D♭"))
        #expect(!rendered.contains("D♯"))
    }

    @Test func modulationKeepsEachRegionsSpelling() {
        let aMajor = progression([(9, 0), (4, 0), (6, 1), (2, 0)], times: 4)
        let bFlat = progression([(10, 0), (5, 0), (7, 1), (3, 0)], times: 4, start: 200)
        let rendered = SongText.render(
            text: String(repeating: "x", count: 400), chords: aMajor + bFlat, includeChords: true)
        #expect(rendered.contains("F♯"))
        #expect(rendered.contains("B♭"))
        #expect(!rendered.contains("G♭"))
    }

}

struct SongTransposeTests {
    @Test func halfStepUpMovesRootAndBass() {
        let chord = SongChord(
            characterNum: 4, noteId: 0, chordTypeId: 1, bassNoteId: 7, marker: "2", inParentheses: true)
        let up = SongTranspose.shifted([chord], by: 1)
        #expect(up == [
            SongChord(
                characterNum: 4, noteId: 1, chordTypeId: 1, bassNoteId: 8, marker: "2", inParentheses: true),
        ])
    }

    @Test func halfStepDownWrapsCToBAndLeavesAMissingBass() {
        let chord = SongChord(
            characterNum: 0, noteId: 0, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false)
        let down = SongTranspose.shifted([chord], by: -1)
        #expect(down[0].noteId == 11)
        #expect(down[0].bassNoteId == -1)
    }

    @Test func anOctaveOfHalfStepsIsTheOriginalChord() {
        let chord = SongChord(
            characterNum: 2, noteId: 5, chordTypeId: 4, bassNoteId: 9, marker: "", inParentheses: false)
        #expect(SongTranspose.shifted([chord], by: 12) == [chord])
        #expect(SongTranspose.shifted([chord], by: -12) == [chord])
        #expect(SongTranspose.shifted([chord], by: 0) == [chord])
    }

    /// Reset transpose goes back to the chords as they were opened. Shifting by 0 or by
    /// a whole octave (12, -12, 24) gives those same chords, and anything between does not.
    @Test func zeroAndWholeOctavesAreTheChordsAsOpened() {
        let chords = [
            SongChord(characterNum: 0, noteId: 4, chordTypeId: 1, bassNoteId: -1, marker: "", inParentheses: false),
            SongChord(characterNum: 5, noteId: 9, chordTypeId: 0, bassNoteId: 0, marker: "1", inParentheses: true),
        ]
        for steps in [0, 12, -12, 24, -24, 36] {
            #expect(SongTranspose.shifted(chords, by: steps) == chords, "\(steps)")
            #expect(!SongTranspose.changesChords(steps, in: chords), "\(steps)")
        }
        for steps in [1, 2, 7, -3, 11, -11, 13, -13] {
            #expect(SongTranspose.shifted(chords, by: steps) != chords, "\(steps)")
            #expect(SongTranspose.changesChords(steps, in: chords), "\(steps)")
        }
        #expect(SongTranspose.shifted(chords, by: 13) == SongTranspose.shifted(chords, by: 1))
    }

    @Test func transposedChordsSpellTheNewKey() {
        let chords = progression([(9, 0), (4, 0), (6, 1), (2, 0)], times: 3)
        let rendered = SongText.render(
            text: String(repeating: "x", count: 80),
            chords: SongTranspose.shifted(chords, by: 1),
            includeChords: true)
        #expect(rendered.contains("B♭"))
        #expect(rendered.contains("E♭"))
        #expect(!rendered.contains("A♯"))
    }
}

struct SongFilterTests {
    @Test func blankFilterKeepsEverySong() {
        let songs = sampleSongs
        #expect(SongFilter.matching("   ", in: songs) == songs)
    }

    @Test func filterMatchesInsideTheTitleIgnoringCase() {
        let songs = sampleSongs
        #expect(SongFilter.matching("alp", in: songs).map(\.id) == [1, 3])
        #expect(SongFilter.matching("БОГ", in: songs).map(\.id) == [4])
        #expect(SongFilter.matching("мы с", in: songs).map(\.id) == [5])
        #expect(SongFilter.matching("zzz", in: songs).isEmpty)
    }

    @Test func titlesStartingWithTheFilterComeFirst() {
        #expect(SongFilter.matching("A", in: sampleSongs).map(\.id) == [1, 3, 2])
    }

    private var sampleSongs: [SongTitle] {
        [
            SongTitle(id: 1, title: "Alpha"),
            SongTitle(id: 2, title: "beta Song"),
            SongTitle(id: 3, title: "Alpine"),
            SongTitle(id: 4, title: "Бог моя защита"),
            SongTitle(id: 5, title: "Вместе мы с вами"),
        ]
    }
}

private final class KeyboardHideNote: @unchecked Sendable {
    var hideStarted = false
    var hideFinished = false
    var editorWasOnScreen = false
}

/// Opens one song the way the list does, with a path Back can clear.
private struct SongListHarness: View {
    @State private var path: [SongTitle]

    init(song: SongTitle) {
        _path = State(initialValue: [song])
    }

    var body: some View {
        NavigationStack(path: $path) {
            SongListTitle()
                .toolbar(.hidden, for: .navigationBar)
                .navigationDestination(for: SongTitle.self) { song in
                    SongPage(song: song)
                }
        }
    }
}

/// A real label, so the test can see that the list came back.
private struct SongListTitle: UIViewRepresentable {
    func makeUIView(context: Context) -> UILabel {
        let label = UILabel()
        label.text = "Songs"
        return label
    }

    func updateUIView(_ label: UILabel, context: Context) {}
}

private extension UIView {
    func descendants<T: UIView>(of type: T.Type) -> [T] {
        var found: [T] = []
        for child in subviews {
            if let match = child as? T {
                found.append(match)
            }
            found.append(contentsOf: child.descendants(of: type))
        }
        return found
    }
}

struct SongSheetLayoutTests {
    @Test func chordSitsAboveItsLyric() {
        let drawing = SongSheetLayout.drawing(for: [
            SongSheetLine(lyric: "Hello", chords: [SongSheetChord(anchor: 0, text: "C")]),
        ])
        let lyric = drawing.glyphs.first { $0.text == "Hello" }
        let chord = drawing.glyphs.first { $0.text == "C" }
        #expect(lyric != nil)
        #expect(chord != nil)
        #expect(chord!.baseline < lyric!.baseline)
        #expect(lyric!.x == 16)
        #expect(colorParts(lyric!.color) == [0, 1])
        #expect(colorParts(chord!.color) == [0, 0, 1, 1])
        #expect(drawing.glyphs.allSatisfy { $0.x >= 0 })
    }

    @Test func chordsAddHeightAndLongerLyricsAddWidth() {
        let plain = SongSheetLayout.drawing(for: [SongSheetLine(lyric: "Hello", chords: [])])
        let withChord = SongSheetLayout.drawing(for: [
            SongSheetLine(lyric: "Hello", chords: [SongSheetChord(anchor: 0, text: "C")]),
        ])
        let longer = SongSheetLayout.drawing(for: [SongSheetLine(lyric: "Hello there", chords: [])])
        #expect(withChord.size.height > plain.size.height)
        #expect(longer.size.width > plain.size.width)
    }

    @Test func lettersAreNumberedAcrossLines() {
        let drawing = SongSheetLayout.drawing(for: [
            SongSheetLine(lyric: "Hi", chords: []),
            SongSheetLine(lyric: "", chords: []),
            SongSheetLine(lyric: "Yo", chords: [SongSheetChord(anchor: 1, text: "G")]),
        ])
        // A newline is a miss, so the second line starts at 3 and the third at 4.
        #expect(drawing.letters.map(\.characterNum) == [0, 1, 4, 5])
        let yo = drawing.letters[3]
        #expect(drawing.letter(at: CGPoint(x: yo.rect.midX, y: yo.rect.midY)) == 5)
        #expect(drawing.letter(at: CGPoint(x: yo.rect.maxX + 30, y: yo.rect.midY)) == nil)
    }

    @Test func aChordBoxIsCenteredOnItsLetter() {
        // A wide chord on the first letter pushes the sheet right. The letters move with it.
        let drawing = SongSheetLayout.drawing(for: [
            SongSheetLine(lyric: "Hello", chords: [SongSheetChord(anchor: 0, text: "Cmaj7/G")]),
        ])
        let box = drawing.chordBoxes[0]
        let letter = drawing.letters[0]
        #expect(box.characterNum == 0)
        #expect(abs(box.rect.midX - letter.rect.midX) < 0.01)
        #expect(box.rect.maxY <= letter.rect.minY + 4)
        #expect(box.rect.minX >= 16 - 0.01)
        #expect(letter.rect.minX > 16)
        let chord = drawing.glyphs.first { $0.text == "C" }
        #expect(chord != nil)
        #expect(abs(chord!.x - box.rect.minX) < 0.01)
    }

    @Test func aPressPicksTheSameLetterAtAnyZoom() {
        let drawing = SongSheetLayout.drawing(for: [
            SongSheetLine(lyric: "Hello there friend", chords: [SongSheetChord(anchor: 1, text: "Am")]),
        ])
        let letter = drawing.letters[12]
        let box = drawing.chordBoxes[0]
        for zoom: CGFloat in [0.25, 0.5, 1, 2, 3.5] {
            func at(_ x: CGFloat, _ y: CGFloat) -> CGPoint {
                CGPoint(x: x * zoom, y: y * zoom)
            }
            #expect(SongChordPick.action(
                in: drawing, at: at(letter.rect.midX, letter.rect.midY), zoom: zoom, selected: nil) == .select(12))
            #expect(SongChordPick.action(
                in: drawing, at: at(box.rect.midX, box.rect.midY), zoom: zoom, selected: nil) == .select(1))
            #expect(SongChordPick.action(
                in: drawing, at: at(box.rect.midX, box.rect.midY), zoom: zoom, selected: 1) == .drag)
            #expect(SongChordPick.action(
                in: drawing, at: at(letter.rect.midX, letter.rect.midY), zoom: zoom, selected: 12) == .edit)
            #expect(SongChordPick.action(
                in: drawing, at: at(letter.rect.midX, letter.rect.midY), zoom: zoom, selected: 1) == .clear)
            // Five screen points off the chord still count. Twelve do not.
            let near = CGPoint(x: box.rect.maxX * zoom + 5, y: box.rect.midY * zoom)
            #expect(SongChordPick.action(in: drawing, at: near, zoom: zoom, selected: 1) == .drag)
            let far = CGPoint(x: box.rect.maxX * zoom + 12, y: box.rect.midY * zoom)
            #expect(SongChordPick.action(in: drawing, at: far, zoom: zoom, selected: 1) == .clear)
            #expect(SongChordPick.action(in: drawing, at: far, zoom: zoom, selected: nil) == nil)
        }
    }

    @Test func theNearestLetterAcceptsAFingerInTheChordRow() {
        let drawing = SongSheetLayout.drawing(for: [
            SongSheetLine(lyric: "One", chords: [SongSheetChord(anchor: 0, text: "C")]),
            SongSheetLine(lyric: "Two", chords: []),
        ])
        let two = drawing.letters[3]
        #expect(drawing.nearestLetter(at: CGPoint(x: two.rect.midX, y: two.rect.midY)) == 4)
        let one = drawing.letters[1]
        let chordRow = CGPoint(x: one.rect.midX, y: one.reach.minY + 1)
        #expect(drawing.letter(at: chordRow) == nil)
        #expect(drawing.nearestLetter(at: chordRow) == 1)
        // Past the end of the line is a miss, so a drag there does not jump.
        #expect(drawing.nearestLetter(at: CGPoint(x: one.rect.maxX + 60, y: one.rect.midY)) == nil)
        // A finger far above the sheet still takes the first line.
        #expect(drawing.nearestLetter(at: CGPoint(x: one.rect.midX, y: -50)) == 1)
    }
}

@MainActor
struct SongSheetImageTests {
    @Test func imageIsWhiteWithBlackLyricsAndBlueChords() {
        let lines = [SongSheetLine(lyric: "Hello", chords: [SongSheetChord(anchor: 0, text: "C")])]
        let drawing = SongSheetLayout.drawing(for: lines)
        let image = SongSheetImage.image(for: lines, scale: 1)
        // The renderer rounds the sheet up to a whole point, which adds a sliver of white.
        #expect(image.size.width >= drawing.size.width && image.size.width < drawing.size.width + 1)
        #expect(image.size.height >= drawing.size.height && image.size.height < drawing.size.height + 1)
        #expect(image.scale == 1)
        let pixels = pixels(of: image)
        #expect(pixels.contains { $0.x > 250 && $0.y > 250 && $0.z > 250 })
        #expect(pixels.contains { $0.x < 40 && $0.y < 40 && $0.z < 40 })
        #expect(pixels.contains { $0.x < 80 && $0.y < 80 && $0.z > 180 })
    }

    /// The same selection as the web app's: a 20% #007aff letter box, and a 25% halo
    /// 2pt past the chord with a 1pt #007aff line around it.
    @Test func selectionIsTheWebAppsBlueHalo() {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        let size = CGSize(width: 120, height: 80)
        let image = UIGraphicsImageRenderer(size: size, format: format).image { _ in
            SongSheetImage.draw(
                SongSheetLayout.drawing(for: []), zoom: 1, origin: .zero,
                clip: CGRect(origin: .zero, size: size),
                selection: SongSheetSelection(
                    letter: CGRect(x: 40, y: 50, width: 10, height: 20),
                    chord: CGRect(x: 40, y: 20, width: 30, height: 16)))
        }
        let pixels = pixels(of: image)
        func at(_ x: Int, _ y: Int) -> SIMD3<Int> {
            SIMD3<Int>(truncatingIfNeeded: pixels[y * 120 + x])
        }
        func near(_ a: SIMD3<Int>, _ b: SIMD3<Int>) -> Bool {
            abs(a.x - b.x) <= 4 && abs(a.y - b.y) <= 4 && abs(a.z - b.z) <= 4
        }
        #expect(near(at(55, 28), SIMD3(191, 222, 255)), "the halo, inside the chord")
        #expect(near(at(55, 19), SIMD3(191, 222, 255)), "the halo, 1pt above the chord")
        #expect(at(55, 17).x < 60 && at(55, 17).z > 240, "the 1pt line")
        #expect(near(at(55, 15), SIMD3(255, 255, 255)), "nothing past the line")
        #expect(near(at(45, 60), SIMD3(204, 228, 255)), "the letter")
    }
}

struct SongbookReadTests {
    @Test func readsTitlesTextAndChordsFromASongbook() throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("songbook-\(UUID().uuidString).songbook")
        defer { try? FileManager.default.removeItem(at: url) }
        try writeSongbook(at: url)

        let titles = try Songbook.titles(in: url)
        #expect(titles.map(\.id) == [1, 2])
        #expect(titles.map(\.title) == ["Alpha", "beta Song"])

        let plain = try Songbook.songText(id: 1, includeChords: false, in: url)
        #expect(plain == "Hello")
        let withChord = try Songbook.songText(id: 1, includeChords: true, in: url)
        #expect(withChord == "C\r\nHello")

        let marked = try Songbook.songText(id: 2, includeChords: true, in: url)
        #expect(marked == "(1:C/E)\r\nHello world")

        let sheet = try Songbook.sheet(id: 1, in: url)
        let source = try Songbook.source(id: 2, in: url)
        #expect(source.text == "Hello world")
        #expect(source.chords == [
            SongChord(
                characterNum: 0, noteId: 0, chordTypeId: 0, bassNoteId: 4, marker: "1", inParentheses: true,
                rootText: "C", bassText: "E"),
        ])

        #expect(sheet == [SongSheetLine(lyric: "Hello", chords: [SongSheetChord(anchor: 0, text: "C")])])

        #expect(throws: SongbookError.songNotFound) {
            try Songbook.sheet(id: 99, in: url)
        }
    }

    @Test func refusesAnOldFormatSongbook() throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("songbook-\(UUID().uuidString).songbook")
        defer { try? FileManager.default.removeItem(at: url) }
        try writeSongbook(at: url, version: 0)
        #expect(throws: SongbookError.oldFormat) {
            try Songbook.titles(in: url)
        }
        try writeSongbook(at: url, version: 3)
        #expect(throws: SongbookError.newerFormat(3)) {
            try Songbook.titles(in: url)
        }
    }

    @Test func unreadableChordStringsBecomeUnknownChords() throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("songbook-\(UUID().uuidString).songbook")
        defer { try? FileManager.default.removeItem(at: url) }
        try writeSongbook(at: url)
        try withTestDatabase(url) { db in
            try exec(
                db,
                """
                INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (2, 6, 'N.C.');
                INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (2, 7, '');
                """)
        }
        let source = try Songbook.source(id: 2, in: url)
        #expect(source.chords.count == 3)
        #expect(source.chords[1].unknown)
        #expect(source.chords[1].raw == "N.C.")
        #expect(source.chords.dropFirst().allSatisfy { $0.unknown })
        let text = try Songbook.songText(id: 2, includeChords: true, in: url)
        #expect(text.contains("N."))
        // Moving an unknown chord keeps it unknown.
        let moved = SongLyricChords.reattached(source.chords, from: 6, to: 3)
        #expect(moved.contains { $0.characterNum == 3 && $0.unknown })
    }

    @Test func theSameChordTwiceOnALetterIsReadAsStored() throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("songbook-\(UUID().uuidString).songbook")
        defer { try? FileManager.default.removeItem(at: url) }
        try writeSongbook(at: url)
        // Song 2 has '(1:C/E)' on letter 0. Add it again, and a C and a G twice.
        try withTestDatabase(url) { db in
            try exec(
                db,
                """
                INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (2, 0, '(1:C/E)');
                INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (2, 3, 'G');
                INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (2, 3, 'Am');
                INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (2, 3, 'G');
                """)
        }
        let source = try Songbook.source(id: 2, in: url)
        #expect(source.chords.map(\.characterNum) == [0, 0, 3, 3, 3])
        #expect(source.chords.map(\.rootText) == ["C", "C", "G", "A", "G"])
        // Both are drawn on the letter.
        #expect(try Songbook.sheet(id: 2, in: url).first?.chords.filter { $0.anchor == 0 }.count == 2)
        // The rows in the file are still all there.
        var count = 0
        try withTestDatabase(url) { db in
            var statement: OpaquePointer?
            sqlite3_prepare_v2(db, "SELECT COUNT(*) FROM song_chord_link WHERE song_id=2", -1, &statement, nil)
            defer { sqlite3_finalize(statement) }
            #expect(sqlite3_step(statement) == SQLITE_ROW)
            count = Int(sqlite3_column_int64(statement, 0))
        }
        #expect(count == 5)
    }
}

struct ChordParserTests {
    @Test func sharedVectors() throws {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("tests/chord_vectors.json")
        let data = try Data(contentsOf: url)
        let root = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let cases = try #require(root["cases"] as? [[String: Any]])
        #expect(cases.count > 100)
        for item in cases {
            let input = item["input"] as? String ?? ""
            let parsed = SoftchordChords.parseChord(input)
            let unknown = item["unknown"] as? Bool ?? false
            #expect(parsed.unknown == unknown, "\(input)")
            #expect(SoftchordChords.parsedChordString(parsed) == item["canonical"] as? String, "\(input)")
            if unknown {
                let display = item["display"] as? String
                #expect(parsed.display == display, "\(input)")
                #expect(SoftchordChords.unrecognizedChordDisplay(input) == display, "\(input)")
                let made = SongChord.from(text: input, characterNum: 0)
                #expect(SoftchordChords.chordText(made, prefer: 0) == display, "\(input)")
                continue
            }
            #expect(item["display"] == nil, "\(input)")
            #expect(parsed.rootText == item["root"] as? String, "\(input)")
            #expect(parsed.noteId == item["note_id"] as? Int, "\(input)")
            #expect((parsed.isMinor ? "minor" : "major") == item["quality"] as? String, "\(input)")
            #expect(parsed.chordTypeId == item["type_id"] as? Int, "\(input)")
            #expect(parsed.isKnownType == item["known_type"] as? Bool, "\(input)")
            #expect(parsed.suffix == item["suffix"] as? String, "\(input)")
            #expect((parsed.bassText.isEmpty ? nil : parsed.bassText) == item["bass"] as? String, "\(input)")
            if item["bass"] as? String != nil {
                #expect(parsed.bassNoteId == item["bass_id"] as? Int, "\(input)")
            }
            #expect(parsed.marker == item["marker"] as? String, "\(input)")
            #expect(parsed.inParentheses == item["parens"] as? Bool, "\(input)")
            // The canonical string reads back as itself.
            let canonical = SoftchordChords.parsedChordString(parsed)
            #expect(SoftchordChords.parsedChordString(SoftchordChords.parseChord(canonical)) == canonical, "\(input)")
        }
    }

    @Test func sharedValidityVectors() throws {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("tests/chord_vectors.json")
        let root = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let validity = try #require(root["validity"] as? [String: Any])
        let valid = try #require(validity["valid"] as? [String])
        let invalid = try #require(validity["invalid"] as? [String])
        #expect(valid.count > 10)
        for text in valid {
            #expect(SoftchordChords.isValidChordText(text), "\(text)")
        }
        for text in invalid {
            #expect(!SoftchordChords.isValidChordText(text), "\(text)")
        }
    }

    @Test func validChordTextIsWhatTransposingChanges() {
        for text in ["C", "Am", "Em7/G", "Bb", "F#m7/C#", "H", "Аm", "(Am)", "v:Am", "Gsus2add9",
                     "asdf", "", "?", "xyz", "N.C."] {
            let chord = SongChord.from(text: text, characterNum: 0)
            let moved = SongTranspose.shifted([chord], by: 1)[0]
            #expect(SoftchordChords.isValidChordText(text) == (moved != chord), "\(text)")
        }
    }

    @Test func garbageNeverCrashes() {
        for text in ["", "   ", "?", "(", ")", "()", ":", "/", "C/", "/C", "(:)", "\u{0}", "💥", "C/H/", "((C))"] {
            _ = SoftchordChords.parseChord(text)
            _ = SongChord.from(text: text, characterNum: 0)
        }
    }

    @Test func unknownSuffixIsKeptAndSurvivesTranspose() {
        let chord = SongChord.from(text: "Am7add13/G", characterNum: 0)
        #expect(!chord.unknown)
        #expect(chord.chordTypeId == 1)
        #expect(SoftchordChords.chordText(chord, prefer: 0) == "Am7add13/G")
        let up = SongTranspose.shifted([chord], by: 2)
        #expect(SoftchordChords.chordText(up[0], prefer: 0) == "Bm7add13/A")
        let unknown = SongChord.from(text: "N.C.", characterNum: 0)
        #expect(SongTranspose.shifted([unknown], by: 2) == [unknown])
        #expect(SoftchordChords.chordText(unknown, prefer: 0) == "N.C.")
    }

    @Test func onlyTextThatIsNotAChordIsCutToSevenCharacters() {
        func shown(_ text: String) -> String {
            SoftchordChords.chordText(SongChord.from(text: text, characterNum: 0), prefer: 0)
        }
        #expect(shown("abcdefghij") == "abcdefg")
        #expect(shown("  asdf ") == "asdf")
        #expect(shown("Пожалуйста") == "Пожалуй")
        #expect(shown("🎵🎵🎵🎵🎵🎵🎵🎵") == "🎵🎵🎵🎵🎵🎵🎵")
        #expect(shown("") == "?")
        #expect(shown("?") == "?")
        // A real chord is shown in full, spelled as it is.
        #expect(shown("Cmaj7sus4add9/F#") == "Cmaj7sus4add9/F♯")
    }

    @Test func unrecognizedChordsAreRedInTheSheetAndTheImage() {
        let chords = [
            SongChord.from(text: "C", characterNum: 0),
            SongChord.from(text: "abcdefghij", characterNum: 4),
        ]
        let sheet = SongText.sheet(text: "abc def", chords: chords)
        #expect(sheet[0].chords.map(\.text) == ["C", "abcdefg"])
        #expect(sheet[0].chords.map(\.unrecognized) == [false, true])
        let drawing = SongSheetLayout.drawing(for: sheet)
        func color(of letter: String) -> [CGFloat]? {
            drawing.glyphs.first { $0.text == letter && $0.baseline < drawing.glyphs[0].baseline }
                .flatMap { $0.color.components }
        }
        #expect(color(of: "C") == [0, 0, 1, 1])
        #expect(color(of: "a") == [1, 0, 0, 1])
        #expect(color(of: "g") == [1, 0, 0, 1])
        #expect(!drawing.glyphs.contains { $0.text == "h" })
    }

    @Test func transposingASongWithNoMovableChordChangesNothing() {
        let unrecognized = SongChord.from(text: "N.C.", characterNum: 0)
        let real = SongChord.from(text: "Am", characterNum: 4)
        #expect(!SongTranspose.changesChords(1, in: [unrecognized]))
        #expect(!SongTranspose.changesChords(1, in: []))
        #expect(SongTranspose.changesChords(1, in: [unrecognized, real]))
        #expect(!SongTranspose.changesChords(12, in: [unrecognized, real]))
        #expect(!SongTranspose.changesChords(-24, in: [unrecognized, real]))
        #expect(SongTranspose.changesChords(13, in: [real]))
    }

    @Test func unknownChordsDoNotChangeTheKeyOrCrashRendering() {
        let chords = [
            SongChord.from(text: "N.C.", characterNum: 0),
            SongChord.from(text: "C", characterNum: 2),
        ]
        let text = SongText.render(text: "abc def", chords: chords, includeChords: true)
        #expect(text.contains("N.C."))
        #expect(text.contains("C"))
        let sheet = SongText.sheet(text: "abc def", chords: chords)
        #expect(sheet.first?.chords.map(\.text) == ["N.C.", "C"])
    }
}

private func chord(at character: Int, note: Int, type: Int = 0) -> SongChord {
    SongChord(
        characterNum: character, noteId: note, chordTypeId: type, bassNoteId: -1, marker: "", inParentheses: false)
}

private func progression(_ pairs: [(Int, Int)], times: Int, start: Int = 0, step: Int = 4) -> [SongChord] {
    var chords: [SongChord] = []
    var character = start
    for _ in 0..<times {
        for (note, type) in pairs {
            chords.append(chord(at: character, note: note, type: type))
            character += step
        }
    }
    return chords
}

private func colorParts(_ color: CGColor) -> [CGFloat] {
    color.components ?? []
}

private func pixels(of image: UIImage) -> [SIMD3<UInt8>] {
    guard let cgImage = image.cgImage else {
        return []
    }
    let width = cgImage.width
    let height = cgImage.height
    var bytes = [UInt8](repeating: 0, count: width * height * 4)
    bytes.withUnsafeMutableBytes { buffer in
        guard let context = CGContext(
            data: buffer.baseAddress,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: width * 4,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else {
            return
        }
        context.draw(cgImage, in: CGRect(x: 0, y: 0, width: width, height: height))
    }
    var colors: [SIMD3<UInt8>] = []
    colors.reserveCapacity(width * height)
    var index = 0
    while index + 3 < bytes.count {
        colors.append(SIMD3(bytes[index], bytes[index + 1], bytes[index + 2]))
        index += 4
    }
    return colors
}

func songbookSchema() throws -> String {
    let url = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .appendingPathComponent("src/songbook.sql")
    return try String(contentsOf: url, encoding: .utf8)
}

func withTestDatabase(_ url: URL, _ body: (OpaquePointer) throws -> Void) throws {
    var db: OpaquePointer?
    if sqlite3_open(url.path, &db) != SQLITE_OK {
        throw SongbookError.openFailed("Could not open the test songbook.")
    }
    guard let db else {
        throw SongbookError.openFailed("Could not open the test songbook.")
    }
    defer { sqlite3_close(db) }
    try body(db)
}

/// `version` is the PRAGMA user_version, 2 unless a test needs another.
func writeSongbook(at url: URL, version: Int = 2) throws {
    try? FileManager.default.removeItem(at: url)
    var db: OpaquePointer?
    if sqlite3_open(url.path, &db) != SQLITE_OK {
        throw SongbookError.openFailed("Could not create the test songbook.")
    }
    guard let db else {
        throw SongbookError.openFailed("Could not create the test songbook.")
    }
    defer { sqlite3_close(db) }
    try exec(db, try songbookSchema())
    try exec(
        db,
        """
        INSERT INTO songs (id, uuid, text, title, updated_at) VALUES (2, '2b0f0a5e-6f38-4d0b-9d6e-6c1d9a6e1b02', 'Hello world', 'beta Song', 1700000000);
        INSERT INTO songs (id, uuid, text, title, updated_at) VALUES (1, '5d1c3f0a-1c52-4a43-8f55-0a8d2f6f3a01', 'Hello', 'Alpha', 1700000001);
        INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (1, 0, 'C');
        INSERT INTO song_chord_link (song_id, character_num, chord) VALUES (2, 0, '(1:C/E)');
        PRAGMA user_version = \(version);
        """)
}

func exec(_ db: OpaquePointer, _ sql: String) throws {
    var error: UnsafeMutablePointer<CChar>?
    if sqlite3_exec(db, sql, nil, nil, &error) != SQLITE_OK {
        let message = error.map { String(cString: $0) } ?? "Could not write the test songbook."
        sqlite3_free(error)
        throw SongbookError.queryFailed(message)
    }
}

struct LyricChordMoveTests {
    private func chord(_ index: Int) -> SongChord {
        SongChord(
            characterNum: index, noteId: index % 12, chordTypeId: 0, bassNoteId: -1, marker: "",
            inParentheses: false)
    }

    private func indices(_ chords: [SongChord]) -> [Int] {
        chords.map(\.characterNum)
    }

    @Test func deletingOneOfTwoRepeatedLettersKeepsOneChordPerLetter() {
        let all = (0..<5).map(chord)
        let moved = SongLyricChords.moved(all, from: "Hello", to: "Helo")
        #expect(indices(moved) == [0, 1, 2, 3])
        #expect(moved.map(\.noteId) == [0, 1, 2, 4])

        let aab = SongLyricChords.moved((0..<3).map(chord), from: "aab", to: "ab")
        #expect(indices(aab) == [0, 1])
        #expect(aab.map(\.noteId) == [0, 2])
    }

    @Test func typingARepeatedLetterKeepsEveryChord() {
        #expect(indices(SongLyricChords.moved((0..<2).map(chord), from: "aa", to: "aaa")) == [0, 1])
        #expect(indices(SongLyricChords.moved((0..<5).map(chord), from: "Hello", to: "Helllo")) == [0, 1, 2, 3, 5])
    }

    @Test func sharedLyricChordVectors() throws {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("tests/lyric_chord_vectors.json")
        let root = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let cases = try #require(root["cases"] as? [[String: Any]])
        #expect(cases.count > 30)
        for item in cases {
            let name = item["name"] as? String ?? ""
            let old = item["old"] as? String ?? ""
            let new = item["new"] as? String ?? ""
            let chordsIn = item["chords_in"] as? [Int] ?? []
            let kept = item["kept"] as? [Int] ?? []
            let expected = item["chords_out"] as? [Int] ?? []
            let moved = SongLyricChords.moved(chordsIn.map(chord), from: old, to: new)
            #expect(indices(moved) == expected, "\(name)")
            // The chord that is kept is the one that was on that letter.
            #expect(moved.map(\.noteId) == kept.map { $0 % 12 }, "\(name)")
        }
    }

    @Test func randomEditsKeepTheRules() {
        var generator = SeededGenerator(seed: 20261028)
        let alphabet: [Character] = ["a", "b", "\n", "Ж", "😀", " "]
        func randomText(_ count: Int) -> String {
            String((0..<count).map { _ in alphabet.randomElement(using: &generator)! })
        }
        for _ in 0..<1000 {
            let old = randomText(Int.random(in: 0...9, using: &generator))
            let oldScalars = Array(old.unicodeScalars)
            let start = Int.random(in: 0...oldScalars.count, using: &generator)
            let end = Int.random(in: start...oldScalars.count, using: &generator)
            var scalars = oldScalars
            scalars.replaceSubrange(start..<end, with: Array(randomText(Int.random(in: 0...4, using: &generator)).unicodeScalars))
            var view = String.UnicodeScalarView()
            view.append(contentsOf: scalars)
            let new = String(view)
            let newScalars = Array(new.unicodeScalars)
            let moved = SongLyricChords.moved((0..<oldScalars.count).map(chord), from: old, to: new)
            let targets = indices(moved)
            #expect(Set(targets).count == targets.count, "\(old) -> \(new)")
            #expect(targets == targets.sorted(), "\(old) -> \(new)")
            for chord in moved {
                // Old text is at most 9 letters, so the note id is the old index.
                #expect(chord.characterNum < newScalars.count, "\(old) -> \(new)")
                #expect(oldScalars[chord.noteId] == newScalars[chord.characterNum], "\(old) -> \(new)")
            }
            #expect(moved.count >= oldScalars.count - (end - start), "\(old) -> \(new)")
        }
    }
}

struct ChordJumpTests {
    private func chord(_ index: Int, note: Int = 0) -> SongChord {
        SongChord(
            characterNum: index, noteId: note, chordTypeId: 0, bassNoteId: -1, marker: "", inParentheses: false)
    }

    private func vectors() throws -> [String: Any] {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("tests/chord_move_vectors.json")
        return try #require(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
    }

    @Test func sharedJumpVectors() throws {
        let cases = try #require(vectors()["jumps"] as? [[String: Any]])
        #expect(cases.count > 20)
        for item in cases {
            let name = item["name"] as? String ?? ""
            let landing = SongLyricChords.nextFreeCharacter(
                in: item["text"] as? String ?? "",
                target: item["target"] as? Int ?? 0,
                direction: item["direction"] as? Int ?? 1,
                occupied: Set(item["occupied"] as? [Int] ?? []),
                allowOtherDirection: item["allow_other_direction"] as? Bool ?? false)
            #expect(landing == item["expected"] as? Int, "\(name)")
        }
    }

    @Test func sharedDirectionVectors() throws {
        let cases = try #require(vectors()["directions"] as? [[String: Any]])
        #expect(cases.count > 5)
        for item in cases {
            let name = item["name"] as? String ?? ""
            let direction = SongLyricChords.dragDirection(
                in: item["text"] as? String ?? "",
                chord: item["chord"] as? Int ?? 0,
                previous: item["previous"] as? Int ?? 0,
                target: item["target"] as? Int ?? 0)
            #expect(direction == item["expected"] as? Int, "\(name)")
        }
    }

    @Test func aJumpLandsOnAFreeLetterOfTheSameLine() {
        var generator = SeededGenerator(seed: 20261028)
        for _ in 0..<1000 {
            let letters = (0..<Int.random(in: 0...9, using: &generator)).map { _ in
                ["a", "b", "\n"].randomElement(using: &generator)!
            }
            let text = letters.joined()
            let occupied = Set((0..<letters.count).filter { _ in Bool.random(using: &generator) })
            let target = Int.random(in: -1...letters.count, using: &generator)
            let direction = Bool.random(using: &generator) ? 1 : -1
            let other = Bool.random(using: &generator)
            guard let landing = SongLyricChords.nextFreeCharacter(
                in: text, target: target, direction: direction, occupied: occupied, allowOtherDirection: other)
            else {
                continue
            }
            #expect(!occupied.contains(landing), "\(text)")
            #expect(letters[landing] != "\n", "\(text)")
            let low = min(landing, target)
            let high = max(landing, target)
            #expect(!letters[low..<high].contains("\n"), "\(text)")
        }
    }

    @Test func aMovedChordNeverSharesALetterOrLosesAChord() {
        let chords = [chord(1, note: 1), chord(2, note: 2), chord(4, note: 4)]
        let landing = SongLyricChords.nextFreeCharacter(
            in: "0123456789", target: 2, direction: 1, occupied: [2, 4], allowOtherDirection: true)
        #expect(landing == 3)
        let moved = SongLyricChords.reattached(chords, from: 1, to: landing ?? 1)
        #expect(moved.map(\.characterNum) == [3, 2, 4])
        #expect(moved.map(\.noteId) == [1, 2, 4])
        // The first letter of a full line cannot take another chord.
        let full = [chord(0), chord(1), chord(2)]
        #expect(SongLyricChords.reattached(full, from: 0, to: 2) == full)
    }

    @Test func draggingOverSeveralChordsAndBackFollowsTheFinger() {
        // The page drives a drag like this: the finger is over a letter, the chord
        // lands on the next free letter, and the finger stays on the occupied one.
        // draggedChord is the rule the page's moveSelectedChord uses.
        let text = "0123456789"
        var chords = [chord(1, note: 1), chord(2, note: 2), chord(3, note: 3)]
        var chordAt = 1
        var finger = 1
        func drag(to target: Int) {
            guard let step = SongLyricChords.draggedChord(
                chords, in: text, chordAt: chordAt, finger: finger, target: target) else {
                return
            }
            finger = step.finger
            chordAt = step.chordAt
            chords = step.chords
        }
        drag(to: 2)
        #expect(chordAt == 4)
        drag(to: 2)
        #expect(chordAt == 4)
        drag(to: 3)
        #expect(chordAt == 4)
        drag(to: 5)
        #expect(chordAt == 5)
        drag(to: 3)
        #expect(chordAt == 1)
        #expect(chords.map(\.characterNum).sorted() == [1, 2, 3])
        #expect(Set(chords.map(\.noteId)) == [1, 2, 3])
    }
}

/// tests/chord_room_vectors.json: the room right of a line. The same cases are run
/// by test_song.py TestChordRoomVectors and chord_edit.test.js.
struct ChordRoomVectorTests {
    private func chords(_ value: Any?) -> [SongChord] {
        (value as? [Int] ?? []).enumerated().map { item in
            SongChord(
                characterNum: item.element, noteId: item.offset % 12, chordTypeId: 0, bassNoteId: -1,
                marker: "", inParentheses: false)
        }
    }

    private func vectors() throws -> [String: Any] {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("tests/chord_room_vectors.json")
        return try #require(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
    }

    @Test func sharedRoomVectors() throws {
        let cases = try #require(vectors()["rooms"] as? [[String: Any]])
        #expect(cases.count > 10)
        for item in cases {
            let name = item["name"] as? String ?? ""
            let room = SongLyricChords.withRoom(
                chords(item["chords"]), in: item["text"] as? String ?? "", at: item["index"] as? Int ?? 0)
            #expect(room.text == item["expected_text"] as? String, "\(name)")
            #expect(room.chords.map(\.characterNum).sorted() == item["expected_chords"] as? [Int], "\(name)")
        }
    }

    @Test func sharedTidyVectors() throws {
        let cases = try #require(vectors()["tidies"] as? [[String: Any]])
        #expect(cases.count > 10)
        for item in cases {
            let name = item["name"] as? String ?? ""
            let tidy = SongLyricChords.tidied(
                chords(item["chords"]), in: item["text"] as? String ?? "",
                touched: item["touched"] as? [Int] ?? [])
            #expect(tidy.text == item["expected_text"] as? String, "\(name)")
            #expect(tidy.chords.map(\.characterNum).sorted() == item["expected_chords"] as? [Int], "\(name)")
            let index = (item["index"] as? Int).map { tidy.moved($0) }
            #expect(index == item["expected_index"] as? Int, "\(name)")
        }
    }

    /// The hardware Left and Right arrows (SongLyricChords.nudgedWithRoom), pressed in turn.
    @Test func sharedArrowKeyVectors() throws {
        let cases = try #require(vectors()["nudges"] as? [[String: Any]])
        #expect(cases.count > 5)
        for item in cases {
            let name = item["name"] as? String ?? ""
            var text = item["text"] as? String ?? ""
            var current = chords(item["chords"])
            var selected = item["selected"] as? Int ?? 0
            let keys = item["keys"] as? [Int] ?? []
            let expected = item["expected"] as? [Any] ?? []
            #expect(keys.count == expected.count, "\(name)")
            for (step, key) in keys.enumerated() where step < expected.count {
                let next = SongLyricChords.nudgedWithRoom(current, in: text, from: selected, direction: key)
                guard let want = expected[step] as? [String: Any] else {
                    #expect(next == nil, "\(name) (key \(step))")
                    continue
                }
                guard let next else {
                    #expect(Bool(false), "\(name) (key \(step)): the chord did not move")
                    break
                }
                #expect(next.tidy.text == want["text"] as? String, "\(name) (key \(step))")
                #expect(
                    next.tidy.chords.map(\.characterNum).sorted() == want["chords"] as? [Int],
                    "\(name) (key \(step))")
                #expect(next.chordAt == want["selected"] as? Int, "\(name) (key \(step))")
                text = next.tidy.text
                current = next.tidy.chords
                selected = next.chordAt
            }
        }
    }
}

/// A random generator that gives the same numbers every run (SplitMix64), so a
/// failing random test can be run again. Change the seed to try other cases.
struct SeededGenerator: RandomNumberGenerator {
    private var state: UInt64

    init(seed: UInt64) {
        state = seed
    }

    mutating func next() -> UInt64 {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return z ^ (z >> 31)
    }
}
