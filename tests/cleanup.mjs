// Only remove synthetic uploads made by these tests, including copies.
import fs from "node:fs";
const origin = "http://localhost:4300";
const ids = new Set(
  fs.readFileSync(".cache/browser-ids", "utf8").trim().split("\n"),
);
const docs = await (await fetch(origin + "/api/files")).json();
let count = 0;
for (const d of docs) {
  if (
    !ids.has(d.id) ||
    !/^모아검수-\d+(_사본)?\.(hwp|hwpx|docx?|pptx?)$/.test(d.name)
  )
    continue;
  const r = await fetch(origin + "/api/files/" + d.id, {
    method: "DELETE",
    headers: { Origin: origin, "X-Moa": "1" },
  });
  if (r.ok) count++;
}
console.log("Cleaned browser tests:", count);
