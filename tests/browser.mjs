import { chromium } from "playwright";
import { readFileSync, appendFileSync } from "node:fs";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const origin = "http://localhost:4300";
const test = async (ext) => {
  const page = await browser.newPage({
    viewport: { width: 1260, height: 880 },
    locale: "ko-KR",
  });
  page.setDefaultTimeout(30000);
  const log = (...m) => console.log(ext, ...m);
  let id;
  page.on("pageerror", (e) => log("page error", e.message.slice(0, 150)));
  page.on("console", (e) => {
    if (e.type() === "error")
      log(e.type(), e.text().split("?")[0].slice(0, 180));
  });
  page.on("request", (r) => {
    if (r.url().startsWith("http") && !r.url().startsWith("http://localhost:"))
      log("external", new URL(r.url()).hostname);
  });
  page.on("response", async (r) => {
    if (r.status() >= 400)
      log("response", r.status(), r.url().split("?")[0].slice(0, 110));
    if (
      r.url() === origin + "/api/files" &&
      r.request().method() === "POST" &&
      r.status() === 200
    ) {
      id = (await r.json()).id;
      appendFileSync(".cache/browser-ids", id + "\n");
    }
  });
  const shot = (name) =>
    page.screenshot({ path: ".cache/" + name + ".png", timeout: 7000 });
  try {
    await page.goto(origin);
    await page.waitForTimeout(1000);
    if (ext === "home") {
      await shot("desktop");
      await page.setViewportSize({ width: 390, height: 844 });
      await shot("phone");
      return;
    }
    const file = {
      name: "모아검수-" + Date.now() + "." + ext,
      mimeType: "application/octet-stream",
      buffer: readFileSync(".cache/fixtures/test." + ext),
    };
    await page.locator("input[type=file]").setInputFiles(file);
    if (["doc", "ppt"].includes(ext))
      await page.getByText("변환 후 열기").click();
    await page.locator(".editor").waitFor();
    await page.waitForFunction(
      () =>
        !document.querySelector(".docbar .primary").disabled ||
        document.querySelector(".warning"),
      null,
      { timeout: 42000 },
    );
    await page.waitForTimeout(1000);
    await shot(ext);
    log(
      "ready",
      await page.locator(".docbar").innerText(),
      await page.locator(".warning").allTextContents(),
    );
    if (await page.locator(".warning").count()) throw Error("editor error");
    const frame = page
      .frames()
      .find((f) => /\/rhwp\/|index\.html/.test(f.url()));
    if (!frame) throw Error("frame missing");
    log(
      "frame",
      frame.url().split("?")[0],
      await frame.locator("canvas").count(),
    );
    if (ext.startsWith("p")) {
      await page.mouse.dblclick(700, 429);
    } else if (ext.startsWith("d")) {
      await page.mouse.click(468, 361);
    } else {
      await page.mouse.click(495, 374);
    }
    await page.keyboard.press("End");
    await page.keyboard.insertText("편집확인");
    await page.waitForTimeout(2100);
    await shot(ext + "-edited");
    log("changed", await page.locator(".docbar").innerText());
    await page.getByRole("button", { name: "저장", exact: true }).click();
    await page.waitForFunction(
      () => !document.querySelector(".docbar .primary").disabled,
      null,
      { timeout: 50000 },
    );
    log(
      "saved",
      await page.locator(".docbar").innerText(),
      await page.locator(".warning").allTextContents(),
    );
    const resp = await page.request.get(
      origin + "/api/files/" + id + "/versions",
    );
    log(
      "versions",
      (await resp.json()).map((v) => [v.rev, v.size]),
    );
    const download = page
      .waitForEvent("download", { timeout: 15000 })
      .catch(() => null);
    await page.getByRole("button", { name: "사본 다운로드" }).click();
    const x = await download;
    if (x) await x.saveAs(".cache/out." + ext);
    log("download", !!x);
  } catch (e) {
    process.exitCode = 1;
    log(e.message.slice(0, 300));
    await shot(ext + "-failure").catch(() => {});
  } finally {
    await page.close();
  }
};
for (const e of process.argv.slice(2).length
  ? process.argv.slice(2)
  : ["home", "docx", "pptx", "hwp", "hwpx"])
  await test(e);
await browser.close();
