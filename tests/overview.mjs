import { chromium } from "playwright";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const origin = process.env.MOA_URL || "http://localhost:14300";
const browser = await chromium.launch({ channel: "chrome", headless: true });
async function check(kind) {
  const hidden = kind === "hidden";
  const ext = hidden ? "pptx" : kind;
  const name = "모아-전체보기-" + crypto.randomUUID() + "." + ext;
  let created;

  const ctx = await browser.newContext({
    viewport: { width: 1340, height: 900 },
    locale: "ko-KR",
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(45000);
  const button = (name) => page.getByRole("button", { name, exact: true });
  const shot = (name) =>
    page.screenshot({ path: ".cache/view-" + name + ".png", timeout: 7000 });
  const log = (...a) => console.log(ext, ...a);
  page.on("pageerror", (e) => log("error", e.message.slice(0, 120)));
  page.on("response", (r) => {
    if (r.status() >= 400) log(r.status(), r.url().split("?")[0].slice(0, 100));
  });
  const external = new Set();
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (
      /^https?:/.test(u.protocol) &&
      u.hostname !== "localhost" &&
      u.hostname !== "127.0.0.1"
    )
      external.add(u.hostname);
  });
  try {
    await page.goto(origin);
    const base = hidden
      ? "hidden"
      : ext === "docx" || ext === "pptx"
        ? "overview"
        : ext.startsWith("hw")
          ? "table"
          : "test";
    const uploaded = page.waitForResponse(
      (r) =>
        r.url() === origin + "/api/files" && r.request().method() === "POST",
    );
    await page.locator("input[type=file]").setInputFiles({
      name,
      mimeType: "application/octet-stream",
      buffer: readFileSync(".cache/fixtures/" + base + "." + ext),
    });
    created = await (await uploaded).json();
    assert.equal(created.name, name);
    if (["ppt", "doc"].includes(ext)) await button("변환 후 열기").click();
    await page.waitForFunction(
      () =>
        document.querySelector(".open-overview")?.disabled === false ||
        !!document.querySelector(".warning"),
    );
    if (await page.locator(".warning").count())
      throw Error(await page.locator(".warning").innerText());
    await button("전체보기").click();
    await page
      .locator(".preview-tile,.preview-status[role=alert]")
      .first()
      .waitFor();
    if (await page.locator(".preview-status[role=alert]").count())
      throw Error(await page.locator(".preview-status").innerText());
    const tiles = page.locator(".preview-tile");
    await page.waitForFunction(
      () => document.querySelector(".preview-tile img")?.naturalWidth > 0,
    );
    log(
      "pages",
      await tiles.count(),
      "image",
      await tiles
        .first()
        .locator("img")
        .evaluate((x) => [x.naturalWidth, x.naturalHeight]),
    );
    await shot(ext);
    if (hidden) {
      assert.equal(await page.locator(".hidden-sheet").count(), 1);
      await tiles.first().click();
      await page.keyboard.press("ArrowRight");
      assert.equal(await page.locator(".page-position b").textContent(), "3");
      await page.keyboard.press("Escape");
      log("hidden slide skipped");
    } else if (ext === "pptx") {
      assert.equal(await tiles.count(), 12);
      assert.match(await tiles.nth(2).innerText(), /계절에 따른 변화/);
      const input = page.getByRole("searchbox");
      await input.fill("발표자만");
      assert.equal(await tiles.count(), 0);
      await input.fill("계절 에");
      assert.equal(await tiles.count(), 1);
      await page.setViewportSize({ width: 390, height: 844 });
      await shot("mobile");
      assert(
        await page.evaluate(
          () =>
            document.querySelector(".preview-scroll").scrollWidth <= innerWidth,
        ),
      );
      await page.setViewportSize({ width: 1340, height: 900 });
      await input.fill("");
      await button("전체 화면 보기").click();
      await page.waitForFunction(() => !!document.fullscreenElement);
      await page.keyboard.press("ArrowRight");
      await page.waitForFunction(
        () => document.querySelector(".page-position b")?.textContent === "2",
      );
      await shot("present");
      await button("전체 화면 종료").click();
      await page.waitForFunction(() => !document.fullscreenElement);
      await page.keyboard.press("Escape");
      await input.fill("계절");
      await tiles.first().click();
      await shot("large");
      await button("이 슬라이드 편집").click({ timeout: 12000 });
      await page.waitForTimeout(1500);
      await shot("jump");
      const editor = page
        .frames()
        .find((f) => f.url().includes("presentationeditor/main/"));
      const status = (await editor.locator("body").innerText())
        .split("\n")
        .filter((s) => s.includes("12 중"));
      log("jump", status);
      assert.match(status.join(" "), /12 중 3/);
      await page.mouse.dblclick(450, 480);
      await page.keyboard.press("End");
      await page.keyboard.insertText("검증완료");
      await page.waitForFunction(
        () =>
          document.querySelector(".docbar small")?.textContent === "수정 중",
        {},
        { timeout: 6000 },
      );
      await button("전체보기").click();
      await tiles.first().waitFor();
      assert.equal(await tiles.nth(2).getAttribute("aria-current"), "true");
      await input.fill("검증완료");
      assert.equal(await tiles.count(), 1);
      assert.match(await tiles.first().innerText(), /3/);
      await shot("saved");
      log("saved preview OK");
    } else {
      if (ext === "docx") assert.equal(await tiles.count(), 3);
      await tiles.first().click();
      await page.waitForFunction(
        () => document.querySelector(".sheet-stage img")?.naturalWidth > 0,
      );
      if (!ext.startsWith("p")) {
        await button("너비에 맞추기").click();
        await page.locator(".sheet-stage.fit-width").waitFor();
        await shot(ext + "-wide");
        await button("한 쪽 보기").click();
      }
      await page.keyboard.press("End");
      await shot(ext + "-read");
      await page.keyboard.press("Escape");
    }
    await button("편집으로 돌아가기").click();
    await button("전체 화면").click();
    await page.waitForFunction(() => !!document.fullscreenElement);
    await button("전체 화면 종료").click();
    if (!hidden && ext === "pptx") {
      await button("슬라이드 쇼").click();
      await page.waitForFunction(() =>
        document.fullscreenElement?.classList.contains("host"),
      );
      await page.waitForTimeout(1700);
      await shot("show");
      await page.keyboard.press("ArrowRight");
      await page.waitForTimeout(500);
      await shot("show2");
      await page.keyboard.press("Escape");
      await page.waitForFunction(() => !document.fullscreenElement, null, {
        timeout: 6000,
      });
      await page.waitForTimeout(800);
      await shot("show-end");
      log("slideshow OK");
    }
    await button("문서 목록").click();
    await page.locator(".editor").waitFor({ state: "detached" });
    assert.deepEqual([...external], []);
    log("OK");
  } catch (e) {
    log(
      "failed",
      e.message.slice(0, 300),
      await page.locator(".warning,.preview-status").allTextContents(),
    );
    await shot(ext + "-failed").catch(() => {});
    process.exitCode = 1;
  } finally {
    const context = page.context();
    await page.close({ runBeforeUnload: false });
    // Remove only this test's transient upload after the editor shuts down.
    if (created?.id && created.name === name) {
      const path = origin + "/api/files/" + created.id;
      const headers = { Origin: origin, "X-Moa": "1" };
      for (let i = 0; i < 20; i++) {
        const info = await context.request.get(path, { headers });
        if (info.status() === 404) break;
        const doc = await info.json();
        assert.equal(doc.name, name);
        if (!["saving", "editing"].includes(doc.state)) {
          assert((await context.request.delete(path, { headers })).ok());
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
    }
    await context.close();
  }
}
const args = process.argv.slice(2);
try {
  const list = args.length
    ? args
    : ["pptx", "docx", "hwpx", "hwp", "ppt", "doc", "hidden"];
  for (let i = 0; i < list.length; i += 2)
    await Promise.all(list.slice(i, i + 2).map(check));
} finally {
  await browser.close();
}
