import assert from "node:assert/strict";
import test from "node:test";

import { sanitizeCell } from "../src/lib/csv.ts";

test("les cellules commençant par une formule sont préfixées d'une apostrophe", () => {
  assert.equal(sanitizeCell("=1+1"), "'=1+1");
  assert.equal(sanitizeCell("+33 6 12 34 56 78"), "'+33 6 12 34 56 78");
  assert.equal(sanitizeCell("-5"), "'-5");
  assert.equal(sanitizeCell("@SUM(A1)"), "'@SUM(A1)");
  assert.equal(sanitizeCell("\tcmd"), "'\tcmd");
});

test("les cellules ordinaires et vides sont inchangées", () => {
  assert.equal(sanitizeCell("Fournisseur A"), "Fournisseur A");
  assert.equal(sanitizeCell("total = 10"), "total = 10");
  assert.equal(sanitizeCell(42), "42");
  assert.equal(sanitizeCell(null), "");
  assert.equal(sanitizeCell(undefined), "");
});
