//
//  Utf8Tests.swift
//  SoftChordTests
//
//  Copied and exported text is UTF-8. The same sample (Cyrillic, accented
//  Latin, emoji) is used by the desktop (src/test_song.py) and web
//  (softChord_web/tests/utf8.test.js) tests. A source scan in
//  src/test_utf8_guards.py also fails on non-UTF-8 String/Data conversions.
//

import Foundation
import SQLite3
import Testing
import UIKit
import UniformTypeIdentifiers
@testable import SoftChord

/// Shared with the desktop and web tests.
let utf8Sample = "Привет café 🎵"

/// utf8Sample's UTF-8 bytes, written out: Привет, space, café, space, 🎵.
let utf8SampleBytes: [UInt8] = [
    0xD0, 0x9F, 0xD1, 0x80, 0xD0, 0xB8, 0xD0, 0xB2, 0xD0, 0xB5, 0xD1, 0x82,
    0x20, 0x63, 0x61, 0x66, 0xC3, 0xA9, 0x20, 0xF0, 0x9F, 0x8E, 0xB5,
]

/// Byte lines joined with \r\n, the line end copied text uses.
func crlfJoined(_ lines: [[UInt8]]) -> [UInt8] {
    Array(lines.joined(separator: [UInt8(0x0D), UInt8(0x0A)]))
}

@Suite(.serialized)
struct Utf8Tests {

    @MainActor private func sampleSource() -> SongSource {
        SongSource(
            text: utf8Sample + "\n" + utf8Sample,
            chords: [SongChord.from(text: "Am", characterNum: 0)])
    }

    /// Fails if this file is saved in another encoding or é is decomposed.
    @Test func sampleIsTheUTF8BytesWrittenOut() {
        #expect(Array(utf8Sample.utf8) == utf8SampleBytes)
    }

    /// The exact text Copy Song Text renders, with and without chords.
    @Test @MainActor func songTextRendersTheSampleExactly() {
        let source = sampleSource()
        let plain = SongText.render(text: source.text, chords: source.chords, includeChords: false)
        #expect(plain == utf8Sample + "\r\n" + utf8Sample)
        #expect(Array(plain.utf8) == crlfJoined([utf8SampleBytes, utf8SampleBytes]))
        let withChords = SongText.render(text: source.text, chords: source.chords, includeChords: true)
        #expect(withChords == "Am\r\n" + utf8Sample + "\r\n" + utf8Sample)
        #expect(Array(withChords.utf8) == crlfJoined([[0x41, 0x6D], utf8SampleBytes, utf8SampleBytes]))
    }

    /// Copy Song Text (with and without chords) puts UTF-8 plain text on the pasteboard.
    @Test @MainActor func copySongTextIsUTF8OnThePasteboard() throws {
        let pasteboard = try #require(UIPasteboard(name: UIPasteboard.Name(UUID().uuidString), create: true))
        defer { UIPasteboard.remove(withName: pasteboard.name) }
        let cases: [(includeChords: Bool, text: String, bytes: [UInt8])] = [
            (false, utf8Sample + "\r\n" + utf8Sample,
             crlfJoined([utf8SampleBytes, utf8SampleBytes])),
            (true, "Am\r\n" + utf8Sample + "\r\n" + utf8Sample,
             crlfJoined([[0x41, 0x6D], utf8SampleBytes, utf8SampleBytes])),
        ]
        for expected in cases {
            var failure: String?
            let source = sampleSource()
            songShareCopy({ source }, includeChords: expected.includeChords,
                          report: { _, message in failure = message }, pasteboard: pasteboard)
            #expect(failure == nil)
            #expect(pasteboard.string == expected.text)
            let data = try #require(pasteboard.data(forPasteboardType: UTType.utf8PlainText.identifier))
            #expect(Array(data) == expected.bytes)
        }
    }

    /// Song titles and text are read from the songbook as UTF-8 and copy back out unchanged.
    @Test @MainActor func songbookTextIsReadAsUTF8() throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("utf8-\(UUID().uuidString).songbook")
        defer { try? FileManager.default.removeItem(at: url) }
        try writeSongbook(at: url)
        try withTestDatabase(url) { db in
            try exec(db, "UPDATE songs SET title = '\(utf8Sample)', text = '\(utf8Sample)' WHERE id = 1;")
        }
        let titles = try Songbook.titles(in: url)
        #expect(titles.contains { $0.id == 1 && $0.title == utf8Sample })
        let source = try Songbook.source(id: 1, in: url)
        #expect(source.text == utf8Sample)
        let plain = try Songbook.songText(id: 1, includeChords: false, in: url)
        #expect(plain == utf8Sample)
        let withChords = try Songbook.songText(id: 1, includeChords: true, in: url)
        // writeSongbook gives song 1 a C on its first letter.
        #expect(withChords == "C\r\n" + utf8Sample)
        #expect(Array(withChords.utf8) == crlfJoined([[0x43], utf8SampleBytes]))
    }
}
