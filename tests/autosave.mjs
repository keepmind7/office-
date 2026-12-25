import { chromium } from "playwright";
import fs from "node:fs";
import assert from "node:assert/strict";
const origin = "http://localhost:4300";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const test = async (ext) => {
  const page = await browser.newPage({
    viewport: { width: 1260, height: 880 },
    locale: "ko-KR",
  });
  await page.goto(origin);
  const [r] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url() === origin + "/api/files" && r.request().method() === "POST",
    ),
    page.locator("input[type=file]").setInputFiles({
      name: "모아검수-" + Date.now() + "." + ext,
      mimeType: "application/octet-stream",
      buffer: fs.readFileSync(".cache/fixtures/test." + ext),
    }),
  ]);
  const { id } = await r.json();
  fs.appendFileSync(".cache/browser-ids", id + "\n");
  await page.waitForSelector(".docbar .primary:enabled", { timeout: 60000 });
  await page.waitForTimeout(1200);
  await page.mouse.click(423, 353);
  await page.keyboard.press("End");
  await page.keyboard.insertText("자동저장검수");
  await page.getByText("수정 중", { exact: true }).waitFor({ timeout: 10000 });
  console.log(ext, "dirty");
  await page
    .getByText("버전 1 저장됨", { exact: true })
    .waitFor({ timeout: 68000 });
  const saved = await page.request.get(
    origin + "/api/files/" + id + "/download?rev=1",
  );
  assert.equal(saved.status(), 200);
  fs.writeFileSync(".cache/automatic." + ext, await saved.body());
  console.log(ext, "saved");
  await page.close();
};
try {
  const results = await Promise.allSettled(["hwp", "docx"].map(test));
  for (const r of results)
    if (r.status === "rejected") {
      console.error(r.reason.message.slice(0, 500));
      process.exitCode = 1;
    }
} finally {
  await browser.close();
}
