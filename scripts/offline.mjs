// Apply local paths only to the verified build output. Source files stay intact.
import {
  readdirSync,
  readFileSync,
  writeFileSync,
  copyFileSync,
  cpSync,
} from "node:fs";
import { createHash } from "node:crypto";
const root = "dist/rhwp/";
for (const [p, digest] of Object.entries(
  JSON.parse(readFileSync("scripts/studio.lock.json")),
)) {
  const bytes = readFileSync(root + p);
  if (createHash("sha256").update(bytes).digest("hex") !== digest)
    throw Error("Studio asset mismatch: " + p);
}
for (const asset of readdirSync(root + "assets").filter((s) =>
  s.endsWith(".js"),
)) {
  const file = root + "assets/" + asset;
  let s = readFileSync(file, "utf8");
  s = s.replaceAll(
    /\/rhwp\/assets\/rhwp_bg-[A-Za-z0-9_-]+\.wasm/g,
    "/rhwp/rhwp_bg.wasm",
  );
  s = s
    .replaceAll(
      "https://cdn.jsdelivr.net/gh/projectnoonnu/noonfonts_four@1.0/HCRDotum.woff",
      "/rhwp/fonts/NotoSansKR-Regular.woff2",
    )
    .replaceAll(
      "https://cdn.jsdelivr.net/gh/projectnoonnu/noonfonts_2104@1.0/HANBatang.woff",
      "/rhwp/fonts/NotoSerifKR-Regular.woff2",
    );
  writeFileSync(file, s);
}
copyFileSync("node_modules/@rhwp/core/LICENSE", "dist/rhwp/LICENSE.txt");
cpSync("node_modules/@rhwp/core/notices", "dist/notices", { recursive: true });
