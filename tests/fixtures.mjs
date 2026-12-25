import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import init, { HwpDocument } from "@rhwp/core";
mkdirSync(".cache/fixtures", { recursive: true });
await init({
  module_or_path: readFileSync("node_modules/@rhwp/core/rhwp_bg.wasm"),
});
const h = HwpDocument.createEmpty();
h.createBlankDocument();
h.insertText(0, 0, 0, "모아 편집 테스트");
for (const ext of ["hwp", "hwpx"]) {
  const data = ext === "hwp" ? h.exportHwp() : h.exportHwpx();
  writeFileSync(".cache/fixtures/test." + ext, data);
  console.log(ext, data.length, new HwpDocument(data).pageCount());
}

const table = HwpDocument.createEmpty();
table.createBlankDocument();
const { controlIdx } = JSON.parse(table.createTable(0, 0, 0, 3, 2));
table.mergeTableCells(0, 0, controlIdx, 0, 0, 0, 1);
for (const [idx, t] of [
  "활동 신청서",
  "이름",
  "가나다",
  "동아리",
  "모아",
].entries())
  table.insertTextInCell(0, 0, controlIdx, idx, 0, 0, t);
for (const ext of ["hwp", "hwpx"]) {
  const b = ext === "hwp" ? table.exportHwp() : table.exportHwpx();
  writeFileSync(".cache/fixtures/table." + ext, b);
  const check = new HwpDocument(b);
  console.log(
    check.getTableDimensions(0, 0, controlIdx).slice(0, 300),
    check.getTextFileText().slice(0, 90),
  );
}
