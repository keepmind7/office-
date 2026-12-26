import { chromium } from "playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import assert from "node:assert/strict";
mkdirSync(".cache/auto", { recursive: true });
const browser = await chromium.launch({ channel: "chrome", headless: true });
const context = await browser.newContext({
  viewport: { width: 1340, height: 900 },
  locale: "ko-KR",
});
const page = await context.newPage();
let stalled = false;
if (process.env.MOA_TEST_STALL === "1") {
  await page.route(
    (url) => /\/presentationeditor\/main\/index\.html$/.test(url.pathname),
    async (route) => {
      stalled = true;
      console.log("Simulating an unresponsive initial Office frame");
      await route.fulfill({
        status: 200,
        contentType: "text/html",
        body: "<html></html>",
      });
    },
    { times: 1 },
  );
}
const origin = process.env.MOA_URL || "http://localhost:14300";
const btn = (name) => page.getByRole("button", { name, exact: true });
const source = readFileSync(".cache/fixtures/mixed.pptx");
page.setDefaultTimeout(80000);
const shot = (name) =>
  page.screenshot({ path: ".cache/auto/" + name + ".png" });
const name = "모아-자동인식검수-" + crypto.randomUUID() + ".pptx";
const outside = new Set();
page.on("request", (r) => {
  if (
    /^https?:/.test(r.url()) &&
    !["localhost", "127.0.0.1"].includes(new URL(r.url()).hostname)
  )
    outside.add(new URL(r.url()).hostname);
});
page.on("pageerror", (e) =>
  console.log(
    e.message.slice(0, 130),
    e.stack
      ?.split("\n")
      .slice(1, 3)
      .map((s) => s.split("?")[0].slice(0, 150)),
  ),
);
page.on("response", (r) => {
  if (r.status() >= 400)
    console.log("HTTP", r.status(), new URL(r.url()).pathname.slice(-80));
});
let doc;
try {
  await page.goto(origin);
  const response = page.waitForResponse(
    (r) => r.url() === origin + "/api/files" && r.request().method() === "POST",
  );
  const drag = await page.evaluateHandle(
    ({ base64, name }) => {
      const data = new DataTransfer();
      data.items.add(
        new File(
          [Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))],
          name,
          { type: "application/octet-stream" },
        ),
      );
      return data;
    },
    { base64: source.toString("base64"), name },
  );
  await page.locator(".drop").dispatchEvent("drop", { dataTransfer: drag });
  doc = await (await response).json();
  const api = origin + "/api/files/" + doc.id;
  const read = async (path) => (await page.request.get(api + path)).json();
  console.log("uploaded", doc.ext, doc.current);
  await page.waitForFunction(
    () =>
      document.querySelector(".docbar .primary")?.disabled === false ||
      !!document.querySelector(".warning"),
  );
  console.log(
    "header",
    await page.locator(".docbar small").innerText(),
    await page.locator(".warning").allTextContents(),
  );
  await page.waitForTimeout(1100);
  await shot("ready");
  const slides = page.locator(".ink-slide");
  await slides.waitFor({ timeout: 20000 });
  const versions = await read("/versions");
  assert.equal(versions.length, 1);
  assert(
    source.equals(await (await page.request.get(api + "/download")).body()),
  );
  const img = slides.locator("img");
  await img.evaluate((el) => el.decode());
  const file = await (
    await page.request.get(await img.evaluate((el) => el.src))
  ).body();
  assert(file.equals(readFileSync(".cache/view-show.png")));
  assert.equal(await slides.locator(".ink-word").count(), 0);
  const target = slides
    .locator(".ink-target")
    .and(page.getByLabel(/여름.*수정/))
    .first();
  await target.click();
  const input = page.getByRole("textbox", { name: "선택한 글자 수정" });
  await input.press("End");
  await page.keyboard.insertText("수정확인");
  assert.equal(await slides.locator(".ink-word").count(), 1);
  await btn("원본 복원").click();
  assert.equal(await slides.locator(".ink-word").count(), 0);
  await btn("실행 취소").click();
  await btn("완료").click();
  await shot("change");
  await btn("저장").click();
  await page.waitForFunction(
    () =>
      document.querySelector(".docbar small")?.textContent.includes("저장됨") ||
      document.querySelector(".warning"),
  );
  assert(
    (await read("/fields?rev=1")).some((f) => f.text.includes("수정확인")),
  );
  await shot("saved");
  writeFileSync(
    ".cache/auto/saved.pptx",
    await (await page.request.get(api + "/download?rev=1")).body(),
  );
  await btn("전체보기").click();
  await page.locator(".preview-tile").first().waitFor();
  await page.getByRole("searchbox").fill("수정확인");
  assert.equal(await page.locator(".preview-tile").count(), 1);
  await btn("편집으로 돌아가기").click();
  await btn("슬라이드 쇼").click();
  await page.waitForFunction(() => !!document.fullscreenElement);
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => !document.fullscreenElement);
  await btn("1번 슬라이드").click();
  await btn("문서 목록").click();
  await page.locator(".editor").waitFor({ state: "detached" });
  await page.locator(".doc-name").filter({ hasText: name }).click();
  await page.locator(".ink-word").first().waitFor();
  assert.equal(await slides.locator(".ink-word").count(), 1);
  await page.setViewportSize({ width: 390, height: 844 });
  await shot("phone");
  await page.setViewportSize({ width: 1340, height: 900 });
  if (process.env.MOA_TEST_OFFICE === "1") {
    await btn("2번 슬라이드").click();
    await btn("이 슬라이드 편집").click();
    await page.locator(".host iframe").waitFor();
    await page.waitForFunction(
      () => document.querySelector(".docbar .primary")?.disabled === false,
    );
    if (process.env.MOA_TEST_STALL === "1") assert(stalled);
    await page.waitForTimeout(1600);
    await shot("native");
  }
  await btn("문서 목록").click();
  await page.locator(".editor").waitFor({ state: "detached" });
  console.log("confirmed typing, saving and preserving original");
  assert.equal(outside.size, 0);
} catch (e) {
  await shot("error");
  throw e;
} finally {
  try {
    await page.close({ runBeforeUnload: false });
    if (doc?.id && doc.name === name) {
      const api = origin + "/api/files/" + doc.id;
      const headers = { Origin: origin, "X-Moa": "1" };
      for (let i = 0; i < 35; i++) {
        const current = await (await context.request.get(api)).json();
        assert.equal(current.name, name);
        if (!["saving", "editing", "preparing"].includes(current.state)) {
          assert((await context.request.delete(api, { headers })).ok());
          console.log("clean");
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
    }
  } finally {
    await browser.close();
  }
}
