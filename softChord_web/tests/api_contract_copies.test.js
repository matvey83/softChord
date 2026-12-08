// The login API contract is kept as four copies, one per app that tests
// against it. They must be byte-identical. When the contract changes, edit
// server/api-contract.json first and copy it to the other three places, then
// update the two pinned hashes (src/softchord_test.py and
// SoftChord/SoftChordTests/AuthTests.swift) and src/fixtures/api-contract.sha.
// This test only reports a forgotten copy; it does not change any file.

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

const ROOT = path.join(__dirname, "..", "..");

// The first entry is the source of truth.
const COPIES = [
  "server/api-contract.json",
  "softChord_web/tests/api-contract.json",
  "src/fixtures/api-contract.json",
  "SoftChord/SoftChordTests/api-contract.json",
];

function sha256(bytes) {
  return crypto.createHash("sha256").update(bytes).digest("hex");
}

test("the four api-contract.json copies are byte-identical", () => {
  const source = fs.readFileSync(path.join(ROOT, COPIES[0]));
  const different = [];
  for (const copy of COPIES.slice(1)) {
    const bytes = fs.readFileSync(path.join(ROOT, copy));
    if (!bytes.equals(source)) {
      different.push(copy + " (sha256 " + sha256(bytes) + ", " + bytes.length + " bytes)");
    }
  }
  assert.deepEqual(
    different,
    [],
    "These copies differ from " + COPIES[0] + " (sha256 " + sha256(source) + ", " +
      source.length + " bytes): " + different.join("; ") +
      ". Copy " + COPIES[0] + " over them."
  );
});
