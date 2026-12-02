import assert from "node:assert/strict";
import { test } from "node:test";

import { handleExample } from "../src/modules/_template.ts";

test("handleExample normaliza o id", () => {
  assert.deepEqual(handleExample({ id: " a " }), { id: "a" });
});

test("handleExample rejeita id vazio", () => {
  assert.throws(() => handleExample({ id: "  " }), /id obrigatorio/);
});
