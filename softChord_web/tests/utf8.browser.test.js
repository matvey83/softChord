// The copy buttons of the real viewer page, in headless Chrome, with a song in
// Cyrillic, accented Latin and emoji: Copy song text (both ways it can copy) and
// Copy song as image when the picture is saved as a file. Skipped when Chrome is
// not installed.

const test = require("node:test");
const assert = require("node:assert/strict");
const helper = require("./browser_helper");
const { inEditor, click } = require("./edit_helpers");

const skip = helper.skipUnlessBrowser();

const SAMPLE = "Привет café 🎵";
const SONG = { title: SAMPLE, text: SAMPLE + "\n" + SAMPLE, chords: [[0, "Am"], [7, "C"]] };

// Chords at 0 and 7 put C over the c of café.
const WITH_CHORDS = "Am     C\r\n" + SAMPLE + "\r\n" + SAMPLE;
// SAMPLE's UTF-8 bytes, written out: Привет, space, café, space, 🎵.
const SAMPLE_UTF8 = [
  0xd0, 0x9f, 0xd1, 0x80, 0xd0, 0xb8, 0xd0, 0xb2, 0xd0, 0xb5, 0xd1, 0x82,
  0x20, 0x63, 0x61, 0x66, 0xc3, 0xa9, 0x20, 0xf0, 0x9f, 0x8e, 0xb5,
];
// The page's UTF-8 bytes of a copied string.
const BYTES = "(function (t) { return Array.from(new TextEncoder().encode(t)); })";

test("the page is UTF-8 and Copy song text copies the sample unchanged", { skip: skip }, function () {
  return inEditor([SONG], async function (page) {
    assert.equal(await page.eval("document.characterSet"), "UTF-8");
    await page.eval("window.__copied = []; Object.defineProperty(navigator, 'clipboard', " +
      "{ value: { writeText: function (t) { window.__copied.push(t); return Promise.resolve(); } } })");
    await click(page, "copy-text");
    await page.waitFor("window.__copied.length === 1", "the text copy");
    assert.equal(await page.eval("window.__copied[0]"), SAMPLE + "\r\n" + SAMPLE);
    assert.deepEqual(await page.eval(BYTES + "(window.__copied[0])"),
      SAMPLE_UTF8.concat([0x0d, 0x0a], SAMPLE_UTF8));
    await click(page, "copy-chords");
    await page.waitFor("window.__copied.length === 2", "the copy with chords");
    assert.equal(await page.eval("window.__copied[1]"), WITH_CHORDS);
  });
});

test("the old select-and-copy fallback copies the sample unchanged", { skip: skip }, function () {
  return inEditor([SONG], async function (page) {
    // No async clipboard: the viewer copies a hidden textarea instead.
    await page.eval("window.__copied = []; Object.defineProperty(navigator, 'clipboard', { value: undefined });" +
      "document.execCommand = function (name) {" +
      "  var area = document.activeElement;" +
      "  window.__copied.push(name + ':' + area.value.substring(area.selectionStart, area.selectionEnd));" +
      "  return true; }");
    await click(page, "copy-text");
    await page.waitFor("window.__copied.length === 1", "the text copy");
    // A textarea's value has \n line ends (HTML normalizes \r\n); the letters are the point here.
    assert.equal(await page.eval("window.__copied[0]"), "copy:" + SAMPLE + "\n" + SAMPLE);
    await click(page, "copy-chords");
    await page.waitFor("window.__copied.length === 2", "the copy with chords");
    assert.equal(await page.eval("window.__copied[1]"), "copy:" + WITH_CHORDS.replace(/\r\n/g, "\n"));
  });
});

test("a picture saved as a file is a PNG named after the Unicode title", { skip: skip }, function () {
  return inEditor([SONG], async function (page) {
    // No image clipboard: the picture is downloaded instead.
    await page.eval("window.__saved = []; window.ClipboardItem = undefined;" +
      "URL.createObjectURL = function (blob) { window.__saved.push({ type: blob.type }); return 'blob:x'; };" +
      "HTMLAnchorElement.prototype.click = function () {" +
      "  window.__saved[window.__saved.length - 1].name = this.download; };");
    await click(page, "copy-image");
    await page.waitFor("window.__saved.length === 1 && window.__saved[0].name", "the saved picture");
    assert.deepEqual(await page.eval("window.__saved[0]"), { type: "image/png", name: SAMPLE + ".png" });
    // The notice names the file.
    await page.waitFor("document.getElementById('notice').open", "the notice");
    var notice = await page.eval("document.getElementById('notice').textContent");
    assert.ok(notice.includes(SAMPLE + ".png"), notice);
  });
});
