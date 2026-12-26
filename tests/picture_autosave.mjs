// Use the isolated test service. Pause one real save to exercise in-flight typing.
import { chromium } from "playwright";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const origin = process.env.MOA_URL || "http://localhost:14300";
const file = process.env.MOA_SAMPLE || ".cache/fixtures/mixed.pptx";
const name = "저장검수-" + crypto.randomUUID() + ".pptx";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const ctx = await browser.newContext({ locale: "ko-KR" });
const page = await ctx.newPage();
const button = (name) => page.getByRole("button", { name, exact: true });
const field = page.getByLabel("선택한 글자 수정");
const line = page.locator(".ink-slide .ink-target").first();
const status = page.locator(".filename small");
let doc, release;
const held = new Promise((resolve) => {
  release = resolve;
});
try {
  page.setDefaultTimeout(55000);
  await page.clock.install();
  await page.goto(origin);
  const upload = page.waitForResponse(
    (r) => r.url() === origin + "/api/files" && r.request().method() === "POST",
  );
  await page.locator("input[type=file]").setInputFiles({
    name,
    mimeType: "application/octet-stream",
    buffer: readFileSync(file),
  });
  doc = await (await upload).json();
  assert.equal(doc.name, name);
  const api = origin + "/api/files/" + doc.id;
  await line.click();
  await field.fill("1차 입력");
  await status.filter({ hasText: "수정 중" }).waitFor();
  await field.fill("최종 입력");
  await field.fill("취소할 입력");
  await button("실행 취소").click();
  assert.equal(await field.inputValue(), "최종 입력");
  await page.route(
    "**/picture?base=0",
    async (route) => {
      await held;
      await route.continue();
    },
    { times: 1 },
  );
  const auto = page.waitForRequest((r) => r.url() === api + "/picture?base=0");
  await page.clock.fastForward(45500);
  assert.deepEqual(Object.values((await auto).postDataJSON()), ["최종 입력"]);
  await field.fill("저장 도중 입력");
  release();
  await button("저장").waitFor();
  await page.waitForFunction(
    () => !document.querySelector('[aria-label="저장"]').disabled,
  );
  assert.equal(await field.inputValue(), "저장 도중 입력");
  assert.match(await status.textContent(), /수정 중/);
  const fields = async (rev) =>
    (await (await ctx.request.get(api + "/fields?rev=" + rev)).json()).map(
      (x) => x.text,
    );
  assert((await fields(1)).includes("최종 입력"));
  await page.clock.fastForward(45500);
  await status.filter({ hasText: "버전 2 저장됨" }).waitFor();
  assert((await fields(2)).includes("저장 도중 입력"));
  await button("문서 목록").click();
  await page.goto(origin + "/?edit=" + doc.id);
  await line.click();
  assert.equal(await field.inputValue(), "저장 도중 입력");
  console.log(
    "OK: latest change, undo, edits during save, next autosave, historical revision and reopen",
  );
} finally {
  release();
  await page.close();
  if (doc?.name === name && /^[0-9a-f]{28}$/.test(doc.id)) {
    const path = origin + "/api/files/" + doc.id;
    const info = await (await ctx.request.get(path)).json();
    assert.equal(info.name, name);
    assert(
      (
        await ctx.request.delete(path, {
          headers: { Origin: origin, "X-Moa": "1" },
        })
      ).ok(),
    );
  }
  await browser.close();
}
