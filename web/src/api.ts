import { ref } from "vue";
export const notice = ref("");
let reset = 0;
export function tell(message: string) {
  notice.value = message;
  window.clearTimeout(reset);
  reset = window.setTimeout(() => (notice.value = ""), 5200);
}
export async function api(
  path: string,
  data?: unknown,
  method?: string,
): Promise<any> {
  const file = data instanceof FormData;
  const r = await fetch("/api" + path, {
    method: method || (data === undefined ? "GET" : "POST"),
    headers: {
      "X-Publisher": "1",
      ...(!file && data !== undefined
        ? { "Content-Type": "application/json" }
        : {}),
    },
    body: file ? data : JSON.stringify(data),
  });
  if (!r.ok) {
    const d = (await r.json().catch(() => ({}))).detail;
    throw Error(
      typeof d == "string" ? d : d?.[0]?.msg || "请求未成功，请检查输入与网络",
    );
  }
  return r.headers.get("Content-Type")?.includes("image/")
    ? r.blob()
    : r.json();
}
export const dt = (n: number) =>
  n
    ? new Date(n * 1000).toLocaleString("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "暂无";
export const pickCats = [
  "实战教程",
  "实用软件",
  "Skill / 插件",
  "GitHub 项目",
  "免费 VPS",
  "免费资源",
  "收费 VPS",
  "AI 资讯",
  "免费 AI 资讯",
  "AI 硬件",
];
export const cats = [...pickCats, "限时福利", "AI 工具", "开源项目"];
export const blank = (defaults: any = {}) => ({
  title: "",
  text: "",
  category: "AI 资讯",
  author: defaults.author || "",
  digest: "",
  theme: "松石",
  style: "朋友分享",
  note: "",
  refs: [] as any[],
  titles: [] as string[],
  verified: false,
  assisted: false,
  topic: 0,
  cover: "",
  footer: defaults.footer || "",
});
export const domain = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};
