// Run with a fresh 17+ page picture-only sample so OCR cannot use a cached map.
import { chromium } from "playwright";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const origin = process.env.MOA_URL || "http://localhost:14300";
const buffer = readFileSync(process.argv[2]);
const name = "그림속도검수-" + crypto.randomUUID() + ".pptx";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const ctx = await browser.newContext({
  viewport: { width: 1360, height: 880 },
  locale: "ko-KR",
});
const page = await ctx.newPage();
page.setDefaultTimeout(150000);
const button = (name) => page.getByRole("button", { name, exact: true });
const slide = page.locator(".ink-slide img");
let doc;
const calls = new Set();
const sample = join(tmpdir(), name);
writeFileSync(sample, buffer, { flag: "wx", mode: 0o600 });
page.on("request", (r) => {
  const index = /\/(?:picture|recognition\/slide)\/(\d+)/.exec(r.url())?.[1];
  if (index) calls.add(index);
});
try {
  await page.goto(origin);
  const upload = page.waitForResponse(
    (r) => r.url() === origin + "/api/files" && r.request().method() === "POST",
  );
  const start = Date.now();
  await page.locator("input[type=file]").setInputFiles(sample);
  const response = await upload;
  await response.finished();
  assert(response.ok());
  // Large file responses can be evicted from Chrome's inspector cache.
  const docs = await (await ctx.request.get(origin + "/api/files")).json();
  doc = docs.find((d) => d.name === name);
  assert.equal(doc.name, name);
  const url = origin + "/api/files/" + doc.id;
  console.log("upload_ms", Date.now() - start);
  await page.waitForFunction(
    () => document.querySelector(".ink-slide img")?.naturalWidth > 0,
  );
  console.log("first_image_ms", Date.now() - start);
  const early = await button("저장").isDisabled();
  if (early) await button("2번 슬라이드").click();
  await page.waitForFunction(
    () =>
      document.querySelector(".ink-target") &&
      !document.querySelector('[aria-label="저장"]').disabled,
  );
  console.log("editable_ms", Date.now() - start);
  const count = await page.locator(".ink-rail button").count();
  assert(early, "First slide should be visible before OCR completes");
  await page.waitForFunction(
    () => document.querySelector(".ink-slide img")?.naturalWidth > 0,
  );
  assert.equal(await slide.getAttribute("alt"), "2번 슬라이드 원본");
  assert(
    calls.size < count,
    "loading the first screen must not fetch the entire presentation",
  );
  console.log("visible slides fetched", calls.size, "of", count);
  const first = page.locator(".ink-rail button").first();
  await page.waitForFunction(
    () => document.querySelector(".ink-rail canvas")?.width > 0,
  );
  assert(await first.locator("canvas").evaluate((c) => c.width <= 400));
  await first.click();
  await page.locator(".ink-target").first().click();
  const field = page.getByLabel("선택한 글자 수정");
  await field.fill("첫 입력");
  await field.fill("최종 수정 완료");
  const time = Date.now();
  await button("저장").click();
  await page.locator(".filename small").filter({ hasText: "저장됨" }).waitFor();
  console.log("manual_ms", Date.now() - time);
  assert(
    (await (await ctx.request.get(url + "/download?rev=0")).body()).equals(
      buffer,
    ),
  );
  await button("문서 목록").click();
  const reopen = Date.now();
  await page.goto(origin + "/?edit=" + doc.id);
  await page.waitForFunction(
    () => document.querySelector(".ink-slide img")?.naturalWidth > 0,
  );
  console.log("reopen_ms", Date.now() - reopen);
  await page.locator(".ink-target").first().click();
  assert.equal(await field.inputValue(), "최종 수정 완료");
  for (let i = 0; i < 3; i++) {
    await button(count + "번 슬라이드").click();
    await page.waitForFunction(
      () => document.querySelector(".ink-slide img")?.naturalWidth > 0,
    );
    await first.click();
  }
  await button("문서 목록").click();
  console.log(
    "OK: early preview, navigation, thumbnails, save, original, reopen",
  );
} finally {
  unlinkSync(sample);
  await page.close();
  if (doc?.name === name && /^[0-9a-f]{28}$/.test(doc.id)) {
    const url = origin + "/api/files/" + doc.id;
    const info = await (await ctx.request.get(url)).json();
    assert.equal(info.name, name);
    assert(
      (
        await ctx.request.delete(url, {
          headers: { Origin: origin, "X-Moa": "1" },
        })
      ).ok(),
    );
  }
  await browser.close();
}
