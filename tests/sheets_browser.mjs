import { chromium } from "playwright";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
const origin = process.env.MOA_URL || "http://localhost:14300";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const dir = ".cache/sheets";
mkdirSync(dir, { recursive: true });
async function test(ext) {
  const ctx = await browser.newContext({
    viewport: { width: 1320, height: 850 },
    locale: "ko-KR",
  });
  const page = await ctx.newPage();
  const name = "표검수-" + crypto.randomUUID() + "." + ext;
  const source = readFileSync(".cache/fixtures/grid." + ext);
  const shot = (label) =>
    page.screenshot({ path: dir + "/" + ext + "-" + label + ".png" });
  const button = (name) => page.getByRole("button", { name, exact: true });
  let doc;
  page.setDefaultTimeout(45000);
  page.on("pageerror", (e) =>
    console.log(ext, "error", e.message.slice(0, 120)),
  );
  page.on("response", (r) => {
    if (r.status() >= 400)
      console.log(ext, r.status(), new URL(r.url()).pathname.slice(0, 100));
  });
  try {
    if (ext === "csv") await page.clock.install();
    await page.goto(origin);
    const picker = page.locator('input[type="file"]');
    assert(
      (await picker.getAttribute("accept")).split(",").includes("." + ext),
      "file picker supports " + ext,
    );
    const uploaded = page.waitForResponse(
      (r) =>
        r.url() === origin + "/api/files" && r.request().method() === "POST",
    );
    if (ext === "csv") {
      const data = await page.evaluateHandle(
        ({ bytes, name }) => {
          const d = new DataTransfer();
          d.items.add(new File([Uint8Array.from(bytes)], name));
          return d;
        },
        { bytes: [...source], name },
      );
      await page.locator(".drop").dispatchEvent("drop", { dataTransfer: data });
    } else
      await picker.setInputFiles({
        name,
        mimeType: "application/octet-stream",
        buffer: source,
      });
    doc = await (await uploaded).json();
    assert.equal(doc.name, name);
    const url = origin + "/api/files/" + doc.id;
    const ready = async () => {
      await page.waitForFunction(
        () =>
          document.querySelector(".docbar .primary")?.disabled === false ||
          document.querySelector(".warning"),
      );
      if (await page.locator(".warning").count())
        throw Error(await page.locator(".warning").innerText());
    };
    await ready();
    const rev = ext === "xls" ? 2 : 1;
    const saved = async (n) =>
      page
        .locator(".filename small")
        .filter({ hasText: "버전 " + n + " 저장됨" })
        .waitFor();
    if (ext === "csv") {
      const cell = (label) => page.getByLabel(label, { exact: true });
      await shot("grid");
      assert.equal(await cell("A2").inputValue(), "00123");
      assert.equal(await cell("C3").inputValue(), "서울\n부산");
      await cell("A5").focus();
      await cell("A5").evaluate((el) => {
        const data = new DataTransfer();
        data.setData("text/plain", '007\t"첫째\n둘째"\r\n012\t"""둘"""\r\n');
        el.dispatchEvent(
          new ClipboardEvent("paste", {
            clipboardData: data,
            bubbles: true,
            cancelable: true,
          }),
        );
      });
      assert.equal(await cell("B5").inputValue(), "첫째\n둘째");
      assert.equal(await cell("A6").inputValue(), "012");
      assert.equal(await cell("B6").inputValue(), '"둘"');
      await button("실행 취소").click();
      await cell("B2").fill("첫 수정");
      await cell("B2").fill("최종 수정");
      await cell("B2").press("Tab");
      assert(await cell("C2").evaluate((el) => el === document.activeElement));
      await cell("C2").fill('서울, "한강"');
      let release;
      const blocked = new Promise((resolve) => {
        release = resolve;
      });
      await page.route(
        url + "/csv?base=0",
        async (route) => {
          await blocked;
          await route.continue();
        },
        { times: 1 },
      );
      const saving = page.waitForRequest(url + "/csv?base=0");
      await page.clock.fastForward(46000);
      await saving;
      await cell("C2").fill('서울, "한강" 공원');
      const posted = page.waitForResponse(url + "/csv?base=0");
      release();
      assert.equal((await (await posted).json()).current, 1);
      await page
        .locator(".filename small")
        .filter({ hasText: "수정 중" })
        .waitFor();
      await button("행 추가").click();
      await button("열 추가").click();
      await cell("D3").fill("편집");
      await cell("D3").press("Enter");
      await button("실행 취소").click();
      assert.equal(await cell("D3").inputValue(), "");
      await button("다시 실행").click();
      assert.equal(await cell("D3").inputValue(), "편집");
      await button("열 삭제").click();
      assert.equal(await cell("D3").inputValue(), "");
      await button("실행 취소").click();
      await button("행 삭제").click();
      await button("실행 취소").click();
      await button("저장").click();
      await saved(2);
      await page.setViewportSize({ width: 390, height: 844 });
      await shot("mobile");
      assert(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
      await page.setViewportSize({ width: 1320, height: 850 });
    } else {
      await page.waitForTimeout(1100);
      await shot("grid");
      const frame = page
        .frames()
        .find((f) => f.url().includes("spreadsheeteditor"));
      assert(frame, "Excel editor expected");
      await frame.locator("canvas").first().waitFor({ state: "attached" });
      await page.keyboard.press("Control+Home");
      await page.keyboard.type("Revenue2026", { delay: 65 });
      await page.keyboard.press("Enter");
      await page.keyboard.press("ArrowRight");
      await page.keyboard.type("5");
      await page.keyboard.press("Enter");
      await page.waitForTimeout(1800);
      await shot("edited");
      console.log(
        ext,
        "edited",
        await page.locator(".filename small").textContent(),
      );
      await button("저장").click();
      await saved(rev);
    }
    assert(
      source.equals(
        await (await ctx.request.get(url + "/download?rev=0")).body(),
      ),
    );
    const dl = page.waitForEvent("download");
    await button("사본 다운로드").click();
    const file = await dl;
    const output = ext === "csv" ? "csv" : "xlsx";
    assert(file.suggestedFilename().endsWith("." + output));
    await file.saveAs(dir + "/" + ext + "-edited." + output);
    await button("문서 목록").click();
    await page.locator(".editor").waitFor({ state: "detached" });
    await page
      .getByLabel("파일 형식")
      .selectOption(ext === "csv" ? "csv" : "xls");
    await page.locator(".doc-name").filter({ hasText: name }).click();
    await ready();
    if (ext === "csv") {
      assert.equal(
        await page.getByLabel("B2", { exact: true }).inputValue(),
        "최종 수정",
      );
      assert.equal(
        await page.getByLabel("D3", { exact: true }).inputValue(),
        "편집",
      );
    }
    await shot("reopen");
    console.log(ext, "OK, opened, edited, saved, downloaded and reopened");
  } catch (e) {
    await shot("error").catch(() => {});
    throw e;
  } finally {
    await page.close();
    if (doc?.name === name && /^[0-9a-f]{28}$/.test(doc.id)) {
      const path = origin + "/api/files/" + doc.id;
      let removed = false;
      for (let i = 0; i < 60; i++) {
        const info = await (await ctx.request.get(path)).json();
        assert.equal(info.name, name);
        if (!["saving", "preparing", "editing"].includes(info.state)) {
          assert(
            (
              await ctx.request.delete(path, {
                headers: { Origin: origin, "X-Moa": "1" },
              })
            ).ok(),
          );
          removed = true;
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
      assert(removed, "검수 파일 정리 실패");
    }
    await ctx.close();
  }
}
try {
  const which = process.argv.slice(2);
  for (const ext of which.length ? which : ["csv", "xlsx", "xls"]) {
    try {
      await test(ext);
    } catch (e) {
      console.error(ext, e.message.slice(0, 400));
      process.exitCode = 1;
    }
  }
} finally {
  await browser.close();
}
