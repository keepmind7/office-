export type Doc = {
  id: string;
  editableId?: string;
  name: string;
  source: string;
  ext: string;
  size: number;
  updated: number;
  current: number;
  summary: string[];
  pinned: number;
  state: string;
};
export type Rev = {
  rev: number;
  stamp: number;
  size: number;
  label: string;
  ext: string;
};
export type Field = { id: string; text: string; location: string };
export type Health = { office: boolean; han: boolean; busy: number };
export const url = (item: Doc) => "/api/files/" + item.id;
export const download = (item: Doc, rev?: number) =>
  url(item) + "/download" + (rev === undefined ? "" : "?rev=" + rev);
export const han = (item: Doc) => item.ext.startsWith("hw");
export const group = (s: string) => s.slice(0, 3);
export const bytes = (n: number) =>
  n < 1048576 ? Math.ceil(n / 1024) + " KB" : (n / 1048576).toFixed(1) + " MB";
export const date = (stamp: number) =>
  new Date(stamp * 1000).toLocaleString("ko-KR", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
export const wait = (ms: number) =>
  new Promise<void>((resolve) => setTimeout(resolve, ms));
export async function request<T = Doc>(
  path: string,
  method = "GET",
  body?: FormData | Record<string, string> | string[][],
): Promise<T> {
  const json = body && !(body instanceof FormData);
  const resp = await fetch(path, {
    method,
    headers: {
      "X-Moa": "1",
      ...(json ? { "Content-Type": "application/json" } : {}),
    },
    body: json ? JSON.stringify(body) : body,
  });
  if (resp.status === 413)
    throw Error(
      "한 번에 전송할 수 있는 크기를 넘었습니다. 파일이나 편집할 표의 크기를 줄여 주세요.",
    );
  const data = await resp.json().catch(() => null);
  if (!resp.ok || !data)
    throw Error(
      typeof data?.detail === "string"
        ? data.detail
        : "요청을 처리할 수 없습니다. 로컬 서버 상태를 확인하세요.",
    );
  return data;
}
export function form(file: File) {
  const b = new FormData();
  b.append("file", file);
  return b;
}
export function retrieve(href: string) {
  const a = document.createElement("a");
  a.href = href;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
}
