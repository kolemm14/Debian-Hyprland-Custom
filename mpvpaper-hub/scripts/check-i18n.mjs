import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import ts from "typescript";

const source = await readFile(new URL("../lib/i18n.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
}).outputText;
const moduleUrl = `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`;
const i18n = await import(moduleUrl);

assert.equal(i18n.translateHub("1. Découverte", "en"), "1. Explore");
assert.equal(i18n.translateHub("1. Découverte", "fr"), "1. Découverte");
assert.equal(i18n.translateHub("Playlist « Soir » créée.", "en"), "Playlist ‘Soir’ created.");
assert.equal(i18n.translateHub("Un message futur", "en"), "Un message futur");

const entries = new Set(Object.keys(i18n.HUB_TRANSLATIONS));
const missing = new Set();
function visit(node) {
  if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === "t"
      && ts.isStringLiteral(node.arguments[0]) && /[À-ÿ]/.test(node.arguments[0].text)
      && !entries.has(node.arguments[0].text)) {
    missing.add(node.arguments[0].text);
  }
  ts.forEachChild(node, visit);
}
for (const relativePath of ["../app/page.tsx", "../components/engine-connection.tsx"]) {
  const page = await readFile(new URL(relativePath, import.meta.url), "utf8");
  const sourceFile = ts.createSourceFile(relativePath, page, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  visit(sourceFile);
}
assert.deepEqual([...missing], [], `Untranslated static French UI strings: ${[...missing].join(" | ")}`);
console.log(`Hub i18n verified: ${entries.size} catalog entries; all static French UI strings are mapped.`);
