import type { RhwpEditor } from "@rhwp/editor";
import { type Doc, url, wait } from "./api";

export type Sheet = {
  index: number;
  title: string;
  text: string;
  hidden: boolean;
  src: string;
};

export async function readPreview(
  doc: Doc,
  studio: RhwpEditor | null,
  signal: AbortSignal,
  imageUrl: (blob: Blob) => string,
  onProgress: (done: number, total: number) => void,
): Promise<Sheet[]> {
  if (studio) {
    const count = await studio.pageCount();
    if (!count || count > 1500)
      throw Error("한글 문서는 1쪽부터 1,500쪽까지 볼 수 있습니다.");
    const result: Sheet[] = [];
    let size = 0;
    for (let index = 0; index < count; index++) {
      signal.throwIfAborted();
      onProgress(index, count);
      const svg = await studio.getPageSvg(index, { profile: "print" });
      signal.throwIfAborted();
      const page = new Blob([svg], { type: "image/svg+xml" });
      size += page.size;
      if (size > 128 * 1024 * 1024)
        throw Error("미리보기 용량이 128MB를 초과했습니다.");
      result.push({
        index,
        title: index + 1 + "쪽",
        text: "",
        hidden: false,
        src: imageUrl(page),
      });
    }
    return result;
  }
  const preview = () =>
    fetch(url(doc) + "/preview?rev=" + doc.current, {
      method: "POST",
      headers: { "X-Moa": "1" },
      signal,
    });
  let resp = await preview();
  // A closed editor can briefly occupy a render slot while the converter finishes.
  for (
    let n = 0;
    n < 15 && resp.status === 503 && resp.headers.get("Retry-After") === "1";
    n++
  ) {
    await resp.body?.cancel();
    await wait(1000);
    signal.throwIfAborted();
    resp = await preview();
  }
  if (!resp.ok) {
    const error = await resp.json().catch(() => null);
    throw Error(
      typeof error?.detail === "string"
        ? error.detail
        : "문서 미리보기를 만들 수 없습니다. 잠시 후 다시 시도해 주세요.",
    );
  }
  const form = await resp.formData();
  signal.throwIfAborted();
  const meta = JSON.parse(String(form.get("pages"))) as Pick<
    Sheet,
    "title" | "text" | "hidden"
  >[];
  const images = form.getAll("image");
  if (!meta.length || meta.length !== images.length)
    throw Error("일부 페이지를 불러오지 못했습니다.");
  return meta.map((sheet, index) => ({
    ...sheet,
    index,
    src: imageUrl(images[index] as Blob),
  }));
}
