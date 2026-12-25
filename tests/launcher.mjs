import { chromium } from "playwright";
import fs from "node:fs";
import assert from "node:assert/strict";
const origin = "http://localhost:4300";
const response = await fetch(origin + "/api/health");
assert(response.ok);
assert.deepEqual(await response.json(), { office: true, han: true, busy: 0 });
if (process.argv[2] === "before") {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    for (const width of [1440, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 860 } });
      await page.goto(origin);
      const [fileChooser] = await Promise.all([
        page.waitForEvent("filechooser", { timeout: 4000 }),
        page.getByRole("button", { name: "파일 선택" }).click(),
      ]);
      assert(fileChooser.isMultiple());
      console.log("native file chooser OK", width);
      await page.close();
    }
  } finally {
    await browser.close();
  }
  const docs = await (await fetch(origin + "/api/files")).json();
  if (docs.length > 0)
    throw Error("Document library in use. Skipping restart test.");
  const form = new FormData();
  fs.copyFileSync(".cache/fixtures/test.docx", ".cache/restart-original.docx");
  form.append(
    "file",
    new File(
      [fs.readFileSync(".cache/restart-original.docx")],
      "모아검수-" + Date.now() + ".docx",
    ),
  );
  const saved = await fetch(origin + "/api/files", {
    method: "POST",
    headers: { Origin: origin, "X-Moa": "1" },
    body: form,
  });
  assert(saved.ok);
  const { id } = await saved.json();
  fs.writeFileSync(".cache/restart-id", id);
  fs.appendFileSync(".cache/browser-ids", id + "\n");
} else {
  const id = fs.readFileSync(".cache/restart-id", "utf8");
  const r = await fetch(origin + "/api/files/" + id + "/download");
  assert(r.ok);
  assert(
    fs
      .readFileSync(".cache/restart-original.docx")
      .equals(Buffer.from(await r.arrayBuffer())),
  );
  console.log("Restart persistence passed");
}
