<script setup lang="ts">
import { ref, computed, nextTick, onMounted, onUnmounted, watch } from "vue";
import {
  Radio,
  Newspaper,
  FolderHeart,
  ChartColumn,
  Settings2,
  History,
  RefreshCw,
  Plus,
  Search,
  Bookmark,
  ChevronRight,
  ArrowUpRight,
  PenLine,
  Check,
  Trash2,
  Menu,
  X,
  ArrowLeft,
  Activity,
  BookOpen,
  SlidersHorizontal,
  Flame,
  Layers,
  Sun,
  Inbox,
  EyeOff,
  LoaderCircle,
  Send,
  CloudDownload,
} from "@lucide/vue";
import { api, notice, tell, dt, pickCats, blank, domain } from "./api";
import Editor from "./Editor.vue";
import ModelSetup from "./ModelSetup.vue";
import "./main.css";
const pages = [
  "选题广场",
  "文章库",
  "资源跟踪",
  "运营数据",
  "采集记录",
  "工作台设置",
  "创作中心",
];
const icons = [
  Radio,
  Newspaper,
  FolderHeart,
  ChartColumn,
  History,
  Settings2,
  PenLine,
];
const pageSizes = [10, 20, 30, 0];
const savedSize = Number(localStorage.getItem("topicPageSize") ?? 20);
const pageSize = ref(pageSizes.includes(savedSize) ? savedSize : 20);
const page = ref(1);
const topicList = ref<HTMLElement>();
const topicDetail = ref<HTMLElement>();
const active = ref(0),
  menu = ref(false),
  ready = ref(false),
  q = ref(""),
  category = ref("全部"),
  list = ref("本轮全部"),
  sort = ref("默认"),
  selected = ref(0);
const topics = ref<any[]>([]),
  remaining = ref<any[]>([]),
  marked = ref<any[]>([]),
  showModels = ref(false),
  articles = ref<any[]>([]),
  resources = ref<any[]>([]),
  metrics = ref<any[]>([]),
  total = ref(0);
const runs = ref<any>({ running: false, rows: [] }),
  cfg = ref<any>({}),
  conn = ref<any>({ models: [], accounts: [] }),
  feeds = ref<any>({});
const social = ref<string[]>([]);
const sourceLimit = ref<number>();
const collectionHint = computed(() =>
  sourceLimit.value
    ? `每个平台每轮最多采集 ${sourceLimit.value} 条。合并各搜索词的结果并按链接去重后，按热度从高到低选取。没有热度数据时，优先选取命中搜索词更多、来源排名更靠前的内容。`
    : "重启工作台服务后即可按平台采集热门内容。",
);
const pickMode = ref("score");
const heatRanked = computed(
  () => pickMode.value === "heat" && list.value === "推荐",
);
const busy = ref(""),
  draft = ref<any>(null),
  editor = ref<any>(),
  back = ref(0),
  extraName = ref(""),
  extraURL = ref(""),
  keyword = ref(""),
  source = ref("全部来源");
const modal = ref(false),
  resource = ref<any>({}),
  importText = ref(""),
  notes = ref(localStorage.getItem("notices") === "yes");
const last = computed(() => runs.value.rows[0]);
const count = computed(
  () =>
    last.value?.result.reduce((n: number, x: any) => n + (x.added || 0), 0) ||
    0,
);
const syncCount = computed(
  () =>
    articles.value.filter((a) =>
      a.syncs.some((x: any) => x.status === "done" && x.version === a.version),
    ).length,
);
const batchTopics = computed(() => [...topics.value, ...remaining.value]);
const pool = computed(() => {
  if (list.value === "本轮全部") return batchTopics.value;
  if (list.value === "推荐") return topics.value;
  return marked.value.filter(
    (t) => t.mark === (list.value === "已收藏" ? "saved" : "ignored"),
  );
});
const categories = computed(() => [
  ...new Set(pool.value.map((t) => t.category)),
]);
const rows = computed(() => {
  let value = pool.value.filter(
    (t) =>
      (category.value === "全部" || category.value === t.category) &&
      (!q.value ||
        t.headline?.toLowerCase().includes(q.value.trim().toLowerCase()) ||
        t.title.toLowerCase().includes(q.value.trim().toLowerCase()) ||
        t.items.some((x: any) =>
          (x.title + " " + x.excerpt)
            .toLowerCase()
            .includes(q.value.trim().toLowerCase()),
        )) &&
      (source.value === "全部来源" ||
        t.items.some((x: any) => x.source === source.value)),
  );
  if (sort.value === "最新发布") value.sort((a, b) => b.newest - a.newest);
  else if (list.value !== "推荐")
    value.sort(
      (a, b) => b.score - a.score || b.newest - a.newest || b.id - a.id,
    );
  return value;
});
const pageCount = computed(() =>
  pageSize.value
    ? Math.max(1, Math.ceil(rows.value.length / pageSize.value))
    : 1,
);
const offset = computed(() => (page.value - 1) * pageSize.value);
const visibleRows = computed(() =>
  pageSize.value
    ? rows.value.slice(offset.value, offset.value + pageSize.value)
    : rows.value,
);
const picked = computed(
  () =>
    visibleRows.value.find((t) => t.id === selected.value) ||
    visibleRows.value[0],
);
const pickedArticle = computed(() => picked.value?.items[0]);
async function selectTopic(id: number) {
  selected.value = id;
  await nextTick();
  const detail = topicDetail.value;
  if (!detail) return;
  detail.scrollTop = 0;
  if (window.matchMedia("(max-width: 970px)").matches) {
    detail.focus({ preventScroll: true });
    detail.scrollIntoView({ block: "start" });
  }
}
function returnToTopic() {
  const card = topicList.value?.querySelector<HTMLElement>(".topic.current");
  card?.focus({ preventScroll: true });
  card?.scrollIntoView({ block: "center" });
}
async function changePage(number: number) {
  page.value = Math.min(pageCount.value, Math.max(1, number));
  selected.value = 0;
  await nextTick();
  topicList.value?.scrollIntoView({ block: "start" });
}
const sources = computed(() =>
  Array.from(
    new Set(
      pool.value.flatMap((t) => t.items.map((i: any) => String(i.source))),
    ),
  ),
);
const resourceAlert = (x: any) =>
  (x.status.includes("变化") && !x.verified) ||
  (x.end &&
    new Date(x.end + "T23:59:59").getTime() < Date.now() + 3 * 86400000);
const alerts = computed(() => resources.value.filter(resourceAlert).length);
const running = computed(() => runs.value.running || busy.value === "采集");
const name = (id: number) =>
  articles.value.find((x) => x.id === id)?.title || "未命名稿件";
const totalM = (key: string) => metrics.value.reduce((s, x) => s + x[key], 0);
watch(pageSize, (size) => localStorage.setItem("topicPageSize", String(size)));
watch(pageCount, (pages) => {
  if (page.value > pages) page.value = pages;
});
watch([q, category, sort, list, source, pageSize], () => {
  page.value = 1;
  selected.value = 0;
});
watch(list, () => {
  q.value = "";
  category.value = "全部";
  source.value = "全部来源";
});
function modelsSaved(models: string[]) {
  conn.value.models = models;
  showModels.value = false;
  tell("写作模型已加密保存，立即生效");
}
function nav(i: number) {
  if (active.value === 6 && !editor.value?.allowLeave()) return;
  active.value = i;
  menu.value = false;
  window.scrollTo(0, 0);
}
async function safe(label: string, fn: () => Promise<unknown>) {
  if (busy.value) {
    tell("操作正在进行中");
    return;
  }
  busy.value = label;
  try {
    await fn();
  } catch (e: any) {
    tell(e.message);
  } finally {
    busy.value = "";
  }
}
async function loadTopics() {
  const res = await api("/topics?shortlist=true");
  topics.value = res.rows;
  remaining.value = res.remaining ?? [];
  marked.value = res.marked;
  if (source.value !== "全部来源" && !sources.value.includes(source.value))
    source.value = "全部来源";
  total.value = res.total;
}
async function loadArticles() {
  articles.value = await api("/articles");
}
async function loadResources() {
  resources.value = await api("/resources");
}
async function loadSettings() {
  const data = await api("/settings");
  cfg.value = data.config;
  if (pickMode.value !== cfg.value.pick_mode) sort.value = "默认";
  pickMode.value = cfg.value.pick_mode;
  feeds.value = data.feeds;
  sourceLimit.value = data.source_limit;
  social.value = data.social;
  keyword.value = cfg.value.keywords.join("，");
  conn.value = await api("/connection");
}
async function init() {
  await Promise.all([
    loadTopics(),
    loadArticles(),
    loadResources(),
    loadSettings(),
    api("/metrics").then((x) => (metrics.value = x)),
    api("/runs").then((x) => (runs.value = x)),
  ]);
  ready.value = true;
}
let timer = 0,
  loops = 0;
function notify(s: string) {
  tell(s);
  if (
    notes.value &&
    "Notification" in window &&
    Notification.permission === "granted"
  )
    new Notification("拾讯", { body: s });
}
async function poll() {
  try {
    const before = last.value?.id;
    const finished = last.value?.finished;
    const res = await api("/runs");
    runs.value = res;
    if (last.value?.finished && (last.value.id !== before || !finished)) {
      await loadTopics();
      page.value = 1;
      selected.value = 0;
      notify(
        last.value.result.every((x: any) => x.error)
          ? "采集失败，保留上次结果，请查看采集记录"
          : "采集完成，新增 " +
              count.value +
              " 条线索，本轮共 " +
              batchTopics.value.length +
              " 个选题",
      );
    }
    if (++loops % 12 === 0) {
      const prev = alerts.value;
      await loadResources();
      if (alerts.value > prev) notify("有新的资源需要复核");
    }
  } catch {
  } finally {
    timer = window.setTimeout(poll, running.value ? 1800 : 9000);
  }
}
onMounted(async () => {
  await safe("初始化", init);
  if (
    ready.value &&
    new URLSearchParams(location.search).get("setup") === "model"
  ) {
    showModels.value = true;
    window.history.replaceState(null, "", location.pathname);
  }
  timer = window.setTimeout(poll, 2300);
});
onUnmounted(() => clearTimeout(timer));
async function collect() {
  await api("/collect", {});
  runs.value.running = true;
  tell("采集已开始，可在采集记录查看进度");
}
async function mark(t: any, m: string) {
  const next = t.mark === m ? "" : m;
  await api("/topics/" + t.id + "?mark=" + next, {}, "PUT");
  await loadTopics();
}
function open(payload: any) {
  if (active.value === 6 && !editor.value?.allowLeave()) return;
  if (active.value !== 6) back.value = active.value;
  draft.value = { ...payload, uid: Date.now() };
  active.value = 6;
  menu.value = false;
  window.scrollTo(0, 0);
}
function start(t?: any) {
  const a = blank(cfg.value);
  if (t) {
    a.title = t.headline || t.title;
    a.category = t.category;
    a.topic = t.id;
    a.refs = t.items
      .slice(0, 6)
      .map((x: any) => ({ url: x.url, title: x.title, excerpt: x.excerpt }));
  }
  open({ article: a, plan: t?.plan });
}
function addResource(t?: any) {
  resource.value =
    t?.id && t.url
      ? { ...t }
      : {
          name: t?.title?.slice(0, 200) || "",
          url: t?.items?.[0]?.url || "",
          kind: "待确认",
          card: "待确认",
          end: "",
          note: "",
          verified: false,
        };
  modal.value = true;
}
async function saveResource() {
  await api("/resources", resource.value);
  modal.value = false;
  await loadResources();
  tell("已保存资源");
}
async function deleteResource(x: any) {
  if (confirm("取消跟踪并删除本条记录？")) {
    await api("/resources/" + x.id, undefined, "DELETE");
    await loadResources();
  }
}
async function checkResource(x: any) {
  const r = await api("/resources/" + x.id + "/check", {});
  await loadResources();
  tell(r.status);
}
function addSource() {
  const n = extraName.value.trim();
  if (
    !n ||
    !extraURL.value.startsWith("https://") ||
    n in { ...feeds.value, ...cfg.value.extra }
  )
    return tell("请填写未使用的名称和 HTTPS 订阅地址");
  cfg.value.extra[n] = extraURL.value.trim();
  cfg.value.enabled.push(n);
  extraName.value = extraURL.value = "";
}
async function saveConfig() {
  cfg.value.keywords = keyword.value.split(/[,，\n]/);
  await api("/settings", cfg.value, "PUT");
  await Promise.all([loadSettings(), loadTopics()]);
  tell("设置已保存");
}
async function notifications() {
  if (!("Notification" in window))
    return tell("此浏览器或网络地址不支持桌面通知");
  notes.value =
    !notes.value && (await Notification.requestPermission()) === "granted";
  localStorage.setItem("notices", notes.value ? "yes" : "no");
  tell(notes.value ? "本浏览器已开启通知" : "通知未开启");
}
async function importM() {
  const entries = importText.value
    .trim()
    .split("\n")
    .map((s) => {
      const values = s.split(/[,，\t]/);
      if (values.length !== 5 || values.some((x) => !/^\d+$/.test(x.trim())))
        throw Error("每行填写五个整数，使用逗号或制表符分隔");
      const [article, reads, likes, shares, saves] = values.map(Number);
      return { article, reads, likes, shares, saves };
    });
  await api("/metrics", entries);
  metrics.value = await api("/metrics");
  importText.value = "";
  tell("数据已更新");
}
</script>
<template>
  <div class="shell">
    <div class="shade" v-if="menu" @click="menu = false"></div>
    <nav :class="{ open: menu }">
      <div class="brand">
        <span class="logo"><Layers :size="23" /></span>拾讯 <small>AI</small>
      </div>
      <button class="primary create" @click="start()"><Plus />新建文章</button>
      <template v-for="(n, i) in pages.slice(0, 6)" :key="n">
        <small class="group" v-if="i === 0 || i === 4">{{
          i ? "系统" : "工作空间"
        }}</small>
        <button class="navitem" :class="{ here: active === i }" @click="nav(i)">
          <component :is="icons[i]" />{{ n }}<span class="grow"></span
          ><em v-if="i === 1 && articles.length">{{ articles.length }}</em
          ><em v-if="i === 2 && alerts">{{ alerts }}</em>
        </button>
      </template>
      <div class="grow"></div>
      <div class="navfoot">
        <div class="row">
          <span class="dot" :class="{ off: !cfg.scheduled }"></span
          >{{ cfg.scheduled ? "自动采集已开启" : "自动采集已关闭" }}
        </div>
        <small>{{ cfg.scheduled ? "每天 07:00 采集 · " : "" }}Windows 版</small>
      </div>
    </nav>
    <main>
      <header class="row">
        <button class="mobile" @click="menu = true"><Menu /></button
        ><span class="muted">内容工作台</span><ChevronRight :size="15" /><b>{{
          pages[active]
        }}</b>
        <span class="grow"></span
        ><span class="muted desktop">{{
          last?.finished ? "最近采集 " + dt(last.finished) : "等待采集"
        }}</span>
        <button :disabled="running" @click="safe('采集', collect)">
          <RefreshCw :class="{ spin: running }" />{{
            running ? "采集中" : "立即采集"
          }}
        </button>
      </header>
      <div class="content" v-if="ready">
        <template v-if="active !== 6">
          <div class="row heading wrap">
            <div>
              <h1>{{ pages[active] }}</h1>
              <p class="muted">
                {{
                  [
                    "每个来源最多采集 10 条，合并去重后全部保存。每页条数只影响显示。",
                    "管理本地稿件、修订历史和微信草稿同步状态。",
                    "记录免费额度和使用条件，关注官方页面变化。",
                    "用文章编号录入后台数据，比较已发布内容的表现。",
                    collectionHint,
                    "配置订阅渠道、搜索词和创作偏好。",
                  ][active]
                }}
              </p>
            </div>
            <span class="grow"></span>
            <button
              v-if="active === 0"
              :class="{ primary: !conn.models.length }"
              @click="showModels = true"
            >
              <Settings2 />配置大模型
            </button>
            <button class="primary" v-if="active === 2" @click="addResource()">
              <Plus />新增资源
            </button>
            <button
              class="primary"
              v-if="active === 5"
              @click="safe('保存', saveConfig)"
            >
              <Check />保存设置
            </button>
          </div>
        </template>
        <template v-if="active === 0">
          <div class="stats">
            <article
              v-for="(s, i) in [
                ['累计线索', total, Layers],
                ['本轮选题', batchTopics.length, Activity],
                [
                  '已收藏',
                  marked.filter((x) => x.mark === 'saved').length,
                  Bookmark,
                ],
                ['微信已同步', syncCount, Send],
              ]"
              :key="i"
            >
              <span class="icon"><component :is="s[2]" /></span>
              <div>
                <small>{{ s[0] }}</small><strong>{{ s[1] }}</strong>
              </div>
            </article>
          </div>
          <div class="toolbar row wrap">
            <div class="switch">
              <button
                v-for="t in ['本轮全部', '推荐', '已收藏', '已忽略']"
                :class="{ on: list === t }"
                @click="list = t"
              >
                {{ t }}
              </button>
            </div>
            <span class="grow"></span>
            <div class="search row">
              <Search /><input placeholder="搜索选题或摘录" v-model="q" />
            </div>
            <select v-model="source">
              <option>全部来源</option>
              <option v-for="s in sources">{{ s }}</option>
            </select>
            <select v-model="sort">
              <option value="默认">
                {{ heatRanked ? "按热度排序" : "综合评分" }}
              </option>
              <option>最新发布</option>
            </select>
          </div>
          <div class="split">
            <section class="panel topiclist" ref="topicList">
              <div class="page-options row wrap">
                <div
                  class="page-size row"
                  role="radiogroup"
                  aria-label="每页显示条数"
                >
                  <span>每页显示</span>
                  <label v-for="size in pageSizes" :key="size">
                    <input
                      type="radio"
                      name="topic-page-size"
                      v-model="pageSize"
                      :value="size"
                    />
                    {{ size || "全部" }}
                  </label>
                </div>
                <small aria-live="polite">共 {{ rows.length }} 条</small>
              </div>
              <div class="cats">
                <button
                  v-for="s in ['全部', ...categories]"
                  :class="{ chosen: category === s }"
                  @click="category = s"
                >
                  {{ s }}
                </button>
              </div>
              <article
                v-for="(t, index) in visibleRows"
                :key="t.id"
                class="topic"
                tabindex="0"
                :class="{ current: picked?.id === t.id }"
                :aria-current="picked?.id === t.id || undefined"
                @keydown.enter.self="selectTopic(t.id)"
                @keydown.space.self.prevent="selectTopic(t.id)"
                @click="selectTopic(t.id)"
              >
                <div class="row meta wrap">
                  <b
                    class="rank"
                    v-if="list === '本轮全部' || list === '推荐'"
                    >{{ String(offset + index + 1).padStart(2, "0") }}</b
                  >
                  <span
                    class="tag"
                    :class="'tag' + pickCats.indexOf(t.category)"
                    >{{ t.category }}</span><small>{{
                    t.items[0].source
                  }}</small
                  ><small>·</small><small>{{ dt(t.newest) }}</small
                  ><span class="grow"></span
                  ><b class="score"
                    ><Flame />{{
                      heatRanked ? `热度 ${t.detail.热度}` : t.score
                    }}</b
                  >
                </div>
                <h3>{{ t.headline || t.title }}</h3>
                <div v-if="t.stars" class="row wrap repo-info">
                  <small v-if="t.hot" class="accent">热门项目</small>
                  <small>★ {{ t.stars.toLocaleString() }} 累计</small>
                  <small v-if="t.growth != null"
                    >较 {{ dt(t.since) }} {{ t.growth >= 0 ? "+" : ""
                    }}{{ t.growth }} 星</small
                  >
                </div>
                <div class="row wrap">
                  <small>{{ t.items.length }} 条资料</small
                  ><button
                    class="link"
                    title="收藏"
                    :class="{ saved: t.mark === 'saved' }"
                    @click.stop="safe('收藏', () => mark(t, 'saved'))"
                  >
                    <Bookmark />{{
                      t.mark === "saved" ? "已收藏" : "收藏"
                    }}</button
                  ><button
                    class="link"
                    @click.stop="safe('忽略', () => mark(t, 'ignored'))"
                  >
                    {{ t.mark === "ignored" ? "恢复" : "忽略" }}</button
                  ><span class="grow"></span>
                  <a
                    class="link action"
                    :href="t.items[0].url"
                    target="_blank"
                    rel="noopener noreferrer"
                    @click.stop
                  >
                    查看原文<ArrowUpRight />
                  </a>
                  <button class="link action" @click.stop="start(t)">
                    开始创作<ChevronRight />
                  </button>
                </div>
              </article>
              <div v-if="!rows.length" class="empty">
                <Inbox />
                <h3>
                  {{
                    total
                      ? "没有符合条件的选题"
                      : running
                        ? "正在搜集 AI 线索"
                        : "开始第一次采集"
                  }}
                </h3>
                <small>{{
                  total
                    ? list === "推荐" && !topics.length
                      ? "本轮没有合适的实用选题，可调整搜索词或重新采集。"
                      : "试试其他筛选条件。"
                    : "从公开来源发现教程、实用工具、开源项目和免费资源。"
                }}</small><button
                  v-if="!total"
                  class="primary"
                  :disabled="running"
                  @click="safe('采集', collect)"
                >
                  立即采集
                </button>
              </div>
              <div
                v-if="pageCount > 1"
                class="pagination row"
                aria-label="选题分页"
              >
                <button :disabled="page === 1" @click="changePage(page - 1)">
                  上一页
                </button>
                <span aria-live="polite"
                  >第 {{ page }} / {{ pageCount }} 页</span
                >
                <button
                  :disabled="page === pageCount"
                  @click="changePage(page + 1)"
                >
                  下一页
                </button>
              </div>
            </section>
            <aside
              v-if="picked"
              ref="topicDetail"
              class="stack side"
              tabindex="-1"
            >
              <section class="panel pad stack">
                <div class="row">
                  <BookOpen />
                  <h3>选题详情</h3>
                  <span class="grow"></span><small>#{{ picked.id }}</small>
                  <button class="mobile link" @click="returnToTopic">
                    <ArrowLeft />返回列表
                  </button>
                </div>
                <h2>{{ picked.headline || picked.title }}</h2>
                <section
                  v-if="pickedArticle"
                  class="topic-overview stack tight"
                  aria-labelledby="topic-overview-title"
                  aria-live="polite"
                >
                  <h3 id="topic-overview-title">文章概要</h3>
                  <b
                    v-if="
                      pickedArticle.title !== (picked.headline || picked.title)
                    "
                  >
                    {{ pickedArticle.title }}
                  </b>
                  <div class="row wrap">
                    <small>{{ pickedArticle.source }}</small>
                    <small v-if="pickedArticle.published">
                      发布于 {{ dt(pickedArticle.published) }}
                    </small>
                  </div>
                  <p class="excerpt">
                    {{ pickedArticle.excerpt?.trim() || "该来源未提供摘要。" }}
                  </p>
                  <a
                    :href="pickedArticle.url"
                    target="_blank"
                    rel="noopener noreferrer"
                    >查看原文<ArrowUpRight />
                  </a>
                </section>
                <div class="plan" v-if="picked.plan">
                  <b>建议实测步骤</b>
                  <ol>
                    <li v-for="step in picked.plan">{{ step }}</li>
                  </ol>
                </div>
                <div class="row">
                  <b>推荐评分</b><span class="grow"></span
                  ><strong class="accent"
                    >{{ picked.score }} <small>/ 100</small></strong
                  >
                </div>
                <div class="bars">
                  <div v-for="(v, k, i) of picked.detail">
                    <div class="row">
                      <small>{{ k }}</small><span class="grow"></span>{{ v }}
                    </div>
                    <div class="track">
                      <div
                        :style="{
                          width:
                            (Number(v) /
                              (picked.plan
                                ? [30, 25, 20, 15, 10]
                                : [25, 25, 15, 15, 10, 10])[Number(i)]) *
                              100 +
                            '%',
                        }"
                      ></div>
                    </div>
                  </div>
                </div>
                <small
                  >评分仅供选题参考，请核验操作步骤和免费条件。<template
                    v-if="picked.stars"
                    >热门指 30 天内创建且累计达千星，或一周内两次采集间新增至少
                    100 星。</template
                  ></small
                >
                <div class="row wrap">
                  <button class="primary grow" @click="start(picked)">
                    <PenLine />开始创作</button
                  ><button @click="addResource(picked)">跟踪资源</button>
                </div>
                <hr />
                <h3>参考来源</h3>
                <div
                  v-for="item of picked.items"
                  :key="item.id"
                  class="stack tight"
                >
                  <a
                    class="row"
                    :href="item.url"
                    target="_blank"
                    rel="noopener noreferrer"
                    >{{ item.source }} · {{ domain(item.url) }}<ArrowUpRight
                  /></a>
                  <b>{{ item.title }}</b>
                  <p
                    v-if="item.id !== pickedArticle?.id && item.excerpt"
                    class="excerpt"
                  >
                    {{ item.excerpt }}
                  </p>
                </div>
              </section>
            </aside>
          </div>
        </template>
        <template v-if="active === 1">
          <div v-if="!articles.length" class="empty panel">
            <Newspaper />
            <h3>还没有稿件</h3>
            <button @click="nav(0)">去选题广场</button>
          </div>
          <div class="panel pad row wrap record" v-for="a in articles">
            <div class="grow">
              <small
                >#{{ a.id }} · {{ a.category }} · v{{ a.version }} ·
                {{ dt(a.updated) }}</small
              >
              <h3>{{ a.title || "未命名稿件" }}</h3>
              <p class="muted">{{ a.digest }}</p>
              <small v-for="s in a.syncs"
                >{{ s.account }} ·
                {{
                  s.status === "done"
                    ? s.version === a.version
                      ? "已同步"
                      : "有新改动"
                    : s.status === "unknown"
                      ? "结果未知，请核对草稿箱"
                      : s.status === "failed"
                        ? "同步失败"
                        : "处理中"
                }}</small
              >
            </div>
            <span class="tag">{{
              a.verified ? "已审核" : "待审核"
            }}</span><button
              @click="
                safe('打开', async () => open(await api('/articles/' + a.id)))
              "
            >
              编辑<ChevronRight />
            </button>
          </div>
        </template>
        <template v-if="active === 2">
          <div v-if="!resources.length" class="empty panel">
            <FolderHeart />
            <h3>关注免费资源的变化</h3>
            <small>添加官方价格或活动页面，启动期间每天比对一次。</small
            ><button @click="addResource()">跟踪第一个资源</button>
          </div>
          <div v-for="r in resources" class="panel pad stack record">
            <div class="row wrap">
              <a :href="r.url" target="_blank" rel="noopener"
                >{{ r.name }} <ArrowUpRight /></a
              ><span class="grow"></span
              ><span class="tag" :class="{ tag1: resourceAlert(r) }"
                >{{ r.verified ? "人工已确认" : "待核验" }} ·
                {{ r.status }}</span
              >
            </div>
            <p>
              {{ r.kind }} · 绑卡 {{ r.card }} ·
              {{ r.end ? "截止 " + r.end : "截止日期未填" }}　{{ r.note }}
            </p>
            <div class="row wrap">
              <small>上次检查 {{ dt(r.checked) }}</small
              ><span class="grow"></span
              ><button
                @click="safe('检查', () => checkResource(r))"
                :disabled="!!busy"
              >
                检查网页</button
              ><button @click="addResource(r)">编辑</button
              ><button @click="safe('移除', () => deleteResource(r))">
                <Trash2 />
              </button>
            </div>
            <details v-if="r.history.length">
              <summary>变更记录</summary>
              <p v-for="log in r.history">
                {{ dt(log.at) }} · {{ log.note }} {{ log.info?.kind }}
                {{ log.info?.note }}
              </p>
            </details>
          </div>
        </template>
        <template v-if="active === 3">
          <div class="stats">
            <article v-for="(key, i) in ['reads', 'likes', 'shares', 'saves']">
              <div>
                <small>{{
                  ["阅读", "点赞", "分享", "收藏"][i]
                }}</small><strong>{{ totalM(key) }}</strong>
              </div>
            </article>
          </div>
          <div class="split">
            <section class="panel pad stack">
              <h3>按阅读量排行</h3>
              <small v-if="!metrics.length">还没有导入运营数据</small>
              <article v-for="m in metrics">
                <b>#{{ m.article }}　{{ name(m.article) }}</b>
                <div class="track">
                  <div
                    :style="{
                      width:
                        (m.reads / Math.max(1, metrics[0].reads)) * 100 + '%',
                    }"
                  ></div>
                </div>
                <small
                  >阅读 {{ m.reads }} · 点赞 {{ m.likes }} · 分享
                  {{ m.shares }} · 收藏 {{ m.saves }}</small
                >
              </article>
            </section>
            <section class="panel pad stack">
              <h3>批量录入</h3>
              <small
                >每行依次填写文章编号、阅读、点赞、分享、收藏。重复编号覆盖原值，支持直接粘贴表格。</small
              ><textarea
                v-model="importText"
                rows="6"
                placeholder="1,1200,52,28,60"
              ></textarea
              ><button class="primary" @click="safe('导入', importM)">
                导入数据
              </button>
            </section>
          </div>
        </template>
        <template v-if="active === 4">
          <div class="panel pad" v-if="!last">
            尚未运行，请点击右上角立即采集。
          </div>
          <details
            v-for="(r, i) in runs.rows"
            class="panel pad record"
            :open="i === 0"
            :key="r.id"
          >
            <summary>
              {{ dt(r.started) }} ·
              {{
                r.finished
                  ? "耗时 " + (r.finished - r.started) + " 秒"
                  : "采集中…"
              }}
              · {{ r.result.filter((x: any) => x.error).length }} 项异常
            </summary>
            <div class="row log" v-for="v in r.result">
              <b>{{ v.source }}</b>
              <small class="log-info">{{
                [v.ranking, v.keyword].filter(Boolean).join(" · ")
              }}</small>
              <span v-if="v.error" class="issue">{{ v.error }}</span><span
                v-else-if="social.includes(v.source) && !v.count"
                >暂无匹配结果</span
              >
              <span v-else>{{ v.count }} 条 · 新增 {{ v.added }}</span>
            </div>
          </details>
        </template>
        <template v-if="active === 5">
          <section class="panel pad row wrap record">
            <div class="grow">
              <h3>写作大模型</h3>
              <p>
                {{
                  conn.models.length
                    ? "默认模型 · " + conn.models[0]
                    : "未配置 · 当前可用本地提纲"
                }}
              </p>
              <small
                >填写兼容接口地址和密钥，自动获取模型列表。模型单独加密保存。</small
              >
            </div>
            <button class="primary" @click="showModels = true">
              <Settings2 />配置大模型
            </button>
          </section>
          <div class="split">
            <div class="stack">
              <section class="panel pad stack">
                <h3>推荐排序</h3>
                <label class="row">
                  <span class="grow">推荐选题的默认顺序</span>
                  <select v-model="cfg.pick_mode">
                    <option value="score">综合评分</option>
                    <option value="heat">按热度排序</option>
                  </select>
                </label>
                <small
                  >排序只影响“推荐”列表。所有合并后的选题都可在“本轮全部”中查看。</small
                >
              </section>
              <section class="panel pad stack">
                <h3>订阅来源</h3>
                <small>{{ collectionHint }}</small>
                <label
                  class="row log"
                  v-for="(u, n) in { ...feeds, ...cfg.extra }"
                  ><input type="checkbox" v-model="cfg.enabled" :value="n" />{{
                    n
                  }}<span class="grow"></span
                  ><small>{{ domain(String(u)) }}</small
                  ><button
                    v-if="!(n in feeds)"
                    @click.prevent="delete cfg.extra[n]"
                  >
                    <Trash2 /></button
                ></label>
                <div class="row wrap">
                  <input placeholder="来源名称" v-model="extraName" /><input
                    placeholder="https://… RSS 或 Atom"
                    class="grow"
                    v-model="extraURL"
                  /><button @click="addSource">添加</button>
                </div>
                <details>
                  <summary>微信公众号、小红书、抖音 · 订阅设置</summary>
                  <div class="stack tight">
                    <small
                      >默认从公开索引检索“开源”“AI
                      教程”和轮换的主动搜索词。收录可能不完整。填写自有或获授权的公开
                      RSS 地址后，该平台改用订阅。请勿填写含密钥的地址。</small
                    >
                    <label v-for="platform in social" :key="platform"
                      >{{ platform }} RSS
                      <input
                        v-model="cfg.social_feeds[platform]"
                        placeholder="留空使用公开索引"
                        type="url"
                      />
                    </label>
                  </div>
                </details>
                <label
                  >主动搜索词<textarea
                    rows="3"
                    v-model="keyword"
                    placeholder="使用逗号分隔，最多 12 个"
                  ></textarea>
                </label>
                <small
                  >Google 资讯逐词检索，Hacker News
                  额外检索前两条英文关键词。</small
                >
              </section>
              <section class="panel pad stack">
                <h3>创作偏好</h3>
                <input
                  v-model="cfg.author"
                  maxlength="16"
                  placeholder="默认作者"
                /><textarea
                  v-model="cfg.style"
                  placeholder="写作风格和读者偏好"
                  rows="4"
                ></textarea
                ><input v-model="cfg.footer" placeholder="默认文末签名" />
              </section>
            </div>
            <aside class="stack">
              <section class="panel pad stack">
                <h3>定时任务</h3>
                <label class="row"
                  ><input
                    type="checkbox"
                    v-model="cfg.scheduled"
                  />启用定时采集与资源检查</label
                >
                <small
                  >每天
                  07:00（本机时间）自动采集一次，请保持程序运行。资源每日检查，浏览器通知需保持页面打开。</small
                ><button @click="notifications">
                  {{ notes ? "关闭" : "开启" }}浏览器通知
                </button>
              </section>
              <section class="panel pad stack">
                <h3>微信公众号</h3>
                <small
                  >密钥在 Windows 启动器的连接设置中配置，重启后生效。</small
                >
                <small v-if="!conn.accounts.length">尚未配置</small>
                <button
                  v-for="id in conn.accounts"
                  @click="
                    safe('测试', async () =>
                      tell(
                        (
                          await api(
                            '/wechat/check?account=' + encodeURIComponent(id),
                            {},
                          )
                        ).message,
                      ),
                    )
                  "
                >
                  测试连接 · {{ id }}
                </button>
              </section>
              <button class="primary" @click="safe('保存', saveConfig)">
                保存全部设置
              </button>
            </aside>
          </div>
        </template>
        <Editor
          v-if="active === 6"
          ref="editor"
          :draft="draft"
          :key="draft.uid"
          :conn="conn"
          :articles="articles"
          @back="nav(back)"
          @saved="loadArticles"
          @setup-model="showModels = true"
        />
      </div>
      <div class="empty" v-else>
        <button @click="safe('加载', init)">
          {{ busy ? "加载中…" : "重试连接" }}
        </button>
      </div>
    </main>
  </div>
  <ModelSetup
    v-if="showModels"
    :models="conn.models"
    @close="showModels = false"
    @saved="modelsSaved"
  />
  <div class="overlay" v-if="modal" @click.self="modal = false">
    <section class="panel pad stack dialog">
      <div class="row">
        <h2>跟踪资源</h2>
        <span class="grow"></span><button @click="modal = false"><X /></button>
      </div>
      <label>名称<input v-model="resource.name" maxlength="200" /></label
      ><label
        >官方详情页<input
          v-model="resource.url"
          placeholder="https://..."
          :disabled="!!resource.id"
      /></label>
      <div class="row wrap">
        <label
          >免费方式<select v-model="resource.kind">
            <option
              v-for="v in [
                '待确认',
                '永久免费',
                '每日额度',
                '每月额度',
                '新用户赠送',
                '限时试用',
                '自部署',
                '已失效',
              ]"
            >
              {{ v }}
            </option>
          </select></label
        >
        <label
          >需要绑卡<select v-model="resource.card">
            <option>待确认</option>
            <option>是</option>
            <option>否</option>
          </select></label
        ><label>截止日期<input type="date" v-model="resource.end" /></label>
      </div>
      <textarea
        v-model="resource.note"
        placeholder="额度、地区、超额收费及其他限制"
        rows="4"
      ></textarea>
      <label class="row"
        ><input
          type="checkbox"
          v-model="resource.verified"
        />我已人工核对</label
      ><button class="primary" @click="safe('保存', saveResource)">
        保存资源
      </button>
    </section>
  </div>
  <div class="toast" v-if="notice" role="status" @click="notice = ''">
    {{ notice }}
  </div>
</template>
