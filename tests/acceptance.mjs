import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs";
import init, { HwpDocument } from "@rhwp/core";
await init({
  module_or_path: fs.readFileSync("node_modules/@rhwp/core/rhwp_bg.wasm"),
});
const origin = "http://localhost:4300";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({
  viewport: { width: 1260, height: 880 },
  locale: "ko-KR",
});
page.setDefaultTimeout(42000);
const offsite = new Set();
page.on("request", (r) => {
  if (/^https?:/.test(r.url()) && !r.url().startsWith("http://localhost:"))
    offsite.add(new URL(r.url()).hostname);
});
page.on("response", async (r) => {
  if (
    r.url().startsWith(origin + "/api/files") &&
    r.request().method() === "POST" &&
    r.status() === 200 &&
    /\/copy\?|\/files$/.test(r.url())
  ) {
    fs.appendFileSync(".cache/browser-ids", (await r.json()).id + "\n");
  }
  if (r.status() >= 400)
    console.log("Failed", r.status(), r.url().split("?")[0].slice(0, 90));
});
page.on("pageerror", (e) => console.log("error", e.message.slice(0, 120)));
const button = (name) => page.getByRole("button", { name, exact: true });
const sleep = (t) => page.waitForTimeout(t);
const ready = async () => {
  await page.locator(".editor").waitFor();
  await page.waitForFunction(
    () =>
      !document.querySelector(".docbar .primary").disabled ||
      document.querySelector(".warning"),
  );
  assert.equal(await page.locator(".warning").count(), 0);
  await sleep(500);
};
const drag = async (file, ext) => {
  const b = fs
    .readFileSync(".cache/fixtures/" + file + "." + ext)
    .toString("base64");
  const name = "모아검수-" + Date.now() + "." + ext;
  const dt = await page.evaluateHandle(
    ([b, n]) => {
      const d = new DataTransfer();
      d.items.add(
        new File([Uint8Array.from(atob(b), (c) => c.charCodeAt(0))], n),
      );
      return d;
    },
    [b, name],
  );
  await page.locator(".drop").dispatchEvent("dragover", { dataTransfer: dt });
  await page.locator(".drop").dispatchEvent("drop", { dataTransfer: dt });
  await ready();
  return name;
};
try {
  await page.goto(origin);
  for (const ext of ["hwp", "hwpx"]) {
    const name = await drag("table", ext);
    await page.screenshot({ path: ".cache/table-" + ext + ".png" });
    await page.mouse.click(680, 388);
    await page.keyboard.press("End");
    await page.keyboard.insertText("수정완료");
    await sleep(2600);
    console.log(
      ext,
      "change indicator",
      await page.locator(".filename small").innerText(),
    );
    await page.screenshot({ path: ".cache/table-" + ext + "-edited.png" });
    const [d] = await Promise.all([
      page.waitForEvent("download"),
      button("사본 다운로드").click(),
    ]);
    const path = ".cache/table-out." + ext;
    await d.saveAs(path);
    const doc = new HwpDocument(fs.readFileSync(path));
    const data = doc.getTextFileText();
    const dims = JSON.parse(doc.getTableDimensions(0, 0, 2));
    console.log(ext, "table", dims, data.slice(0, 105));
    assert.equal(dims.cellCount, 5);
    assert(data.includes("수정완료"));
    doc.free();
    await button("문서 목록").click();
    await page.getByText(name, { exact: true }).waitFor();
    await page.getByText(name, { exact: true }).click();
    await ready();
    await button("문서 목록").click();
    await page.locator(".home").waitFor();
  }
  const name = await drag("test", "docx");
  await button("문서 목록").click();
  const row = page.locator(".file").filter({ hasText: name });
  await row.getByLabel("양식 등록").click();
  await row.getByLabel("양식 해제").waitFor();
  await page.getByRole("button", { name: "내 양식" }).click();
  await row.getByLabel("빠른 입력").click();
  const entries = page.locator(".fields input");
  await entries.first().waitFor();
  for (const input of await entries.all())
    if ((await input.inputValue()) === "가나다") await input.fill("라 마 바");
  await button("사본 열기").click();
  await ready();
  const [copy] = await Promise.all([
    page.waitForEvent("download"),
    button("사본 다운로드").click(),
  ]);
  await copy.saveAs(".cache/quick.docx");
  console.log("Template & quick copy downloaded");
  assert.equal(offsite.size, 0);
  console.log("No external requests");
} catch (e) {
  await page.screenshot({ path: ".cache/acceptance-error.png" });
  console.error(e.message.slice(0, 250));
  process.exitCode = 1;
} finally {
  await browser.close();
}
