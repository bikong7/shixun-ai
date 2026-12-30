<script setup lang="ts">
import { ref, computed, watch, onBeforeUnmount } from "vue";
import {
  ArrowLeft,
  Save,
  Send,
  Plus,
  ImagePlus,
  Trash2,
  ExternalLink,
  ScanText,
  FileDown,
  PenLine,
  Smartphone,
} from "@lucide/vue";
import { api, blank, tell, cats, domain } from "./api";
const props = defineProps<{ draft: any; conn: any; articles: any[] }>();
const emit = defineEmits(["saved", "back", "setup-model"]);
const a = ref<ReturnType<typeof blank>>(props.draft.article);
const num = ref(props.draft.id || 0),
  version = ref(props.draft.version || 0);
const baseline = ref(JSON.stringify(a.value));
const dirty = computed(() => baseline.value !== JSON.stringify(a.value));
const model = ref(props.conn.models[0] || ""),
  account = ref(props.conn.accounts[0] || "");
watch(
  () => props.conn.models,
  (values) => {
    model.value = values[0] || "";
  },
);
const preview = ref<any>({ html: "", errors: [], warnings: [] }),
  cover = ref(""),
  busy = ref(""),
  mobilePreview = ref(false);
const synced = computed(() =>
  props.articles
    .find((x) => x.id === num.value)
    ?.syncs.find((s: any) => s.account === account.value),
);

let timer = 0,
  seq = 0;
watch(
  () => {
    const { verified, ...rest } = a.value;
    return JSON.stringify(rest);
  },
  () => {
    a.value.verified = false;
  },
  { flush: "sync" },
);
watch(
  a,
  () => {
    const id = ++seq;
    clearTimeout(timer);
    timer = window.setTimeout(async () => {
      try {
        const res = await api("/preview", a.value);
        if (id === seq) preview.value = res;
      } catch (e: any) {
        if (id === seq) tell(e.message);
      }
    }, 280);
  },
  { deep: true, immediate: true },
);
let coverTimer = 0,
  cs = 0;
watch(
  () => [
    a.value.theme,
    a.value.title,
    a.value.author,
    a.value.cover,
    a.value.category,
  ],
  () => {
    clearTimeout(coverTimer);
    const id = ++cs;
    coverTimer = window.setTimeout(async () => {
      try {
        const img = await api("/cover", a.value);
        if (id === cs) {
          URL.revokeObjectURL(cover.value);
          cover.value = URL.createObjectURL(img);
        }
      } catch (e: any) {
        tell(e.message);
      }
    }, 360);
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  clearTimeout(timer);
  clearTimeout(coverTimer);
  URL.revokeObjectURL(cover.value);
  window.removeEventListener("beforeunload", warn);
});
function warn(e: BeforeUnloadEvent) {
  if (dirty.value) {
    e.preventDefault();
    e.returnValue = "";
  }
}
window.addEventListener("beforeunload", warn);
function allowLeave() {
  return (
    !busy.value && (!dirty.value || confirm("有未保存的改动，确定离开吗？"))
  );
}
defineExpose({ allowLeave });
async function act(name: string, f: () => Promise<any>) {
  if (busy.value) return;
  busy.value = name;
  try {
    await f();
  } catch (e: any) {
    tell(e.message);
  } finally {
    busy.value = "";
  }
}
async function save() {
  const snapshot = JSON.stringify(a.value);
  const result = await api(
    "/articles?num=" + num.value + "&version=" + version.value,
    a.value,
  );
  num.value = result.id;
  version.value = result.version;
  baseline.value = snapshot;
  emit("saved");
}
async function generate(mode: string) {
  if (
    a.value.text &&
    !confirm("继续将先保存现稿为历史版本，再生成新内容。确定继续？")
  )
    return;
  if (a.value.text) await save();
  const result = await api("/generate", {
    article: a.value,
    mode,
    model: model.value,
  });
  a.value.text = result.text;
  a.value.titles = result.titles;
  a.value.assisted = a.value.assisted || result.assisted;
  if (result.digest) a.value.digest = result.digest;
  if (result.titles.length && mode === "draft")
    a.value.title = result.titles[0];
  tell(
    result.assisted
      ? "生成完成，请核对文稿和资料" +
          (result.tokens ? " · " + result.tokens + " tokens" : "")
      : "本地提纲已生成，请补充内容",
  );
}
async function sync() {
  const check = await api("/preview", a.value);
  if (check.errors.length) throw Error(check.errors.join(" · "));
  if (!account.value) throw Error("请在启动器中配置公众号并重启");
  let absent = false;
  if (synced.value?.status === "unknown" && !synced.value.media) {
    absent = confirm(
      "上次写入结果未知。请先打开微信草稿箱核实。仅在确认草稿不存在时点击确定。",
    );
    if (!absent) return;
  }
  if (
    !confirm(
      (synced.value?.media
        ? "将覆盖该公众号草稿中的远程修改"
        : "将上传图片并新增微信草稿") +
        "，确认同步到 " +
        account.value +
        "？",
    )
  )
    return;
  await save();
  try {
    const res = await api(
      "/articles/" +
        num.value +
        "/sync?account=" +
        encodeURIComponent(account.value) +
        "&version=" +
        version.value +
        "&confirmed_absent=" +
        absent,
      {},
    );
    tell(res.message);
  } finally {
    emit("saved");
  }
}
async function restore(e: Event) {
  const s = e.target as HTMLSelectElement,
    v = s.value;
  s.value = "";
  if (!v || !confirm("将载入历史版本替换编辑区，保存后生效。继续？")) return;
  a.value = (await api("/articles/" + num.value + "?version=" + v)).article;
}
async function upload(e: Event, asCover = false) {
  const el = e.target as HTMLInputElement,
    file = el.files?.[0];
  if (!file) return;
  const data = new FormData();
  data.append("file", file);
  el.value = "";
  const { key } = await api("/images", data);
  if (asCover) a.value.cover = key;
  else a.value.text += "\n\n![配图](/api/images/" + key + ")\n\n";
}
async function exportDoc() {
  const res = await api("/preview", a.value);
  const node = document.createElement("div");
  node.innerHTML = res.html;
  const h = document.createElement("h1");
  h.textContent = a.value.title;
  node.prepend(h);
  for (const image of node.querySelectorAll("img")) {
    const data = await fetch(image.src).then((r) => r.blob());
    image.src = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsDataURL(data);
    });
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob(
      [
        '<!doctype html><meta charset="utf-8"><body style="margin:36px auto;max-width:680px;padding:16px">' +
          node.innerHTML +
          "</body>",
      ],
      { type: "text/html;charset=utf-8" },
    ),
  );
  link.download = (a.value.title || "文章") + ".html";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 3000);
}
</script>
<template>
  <div class="row wrap heading editorbar">
    <button @click="emit('back')"><ArrowLeft />返回</button
    ><b>{{ num ? "编辑稿件" : "新建稿件" }}</b
    ><span class="muted">{{
      dirty ? "未保存" : version ? "已保存 · v" + version : "尚未保存"
    }}</span>
    <select
      v-if="version > 1"
      @change="(event: Event) => act('载入', () => restore(event))"
    >
      <option value="">历史版本</option>
      <option v-for="i in version" :value="version + 1 - i" :key="i">
        v{{ version + 1 - i }}
      </option>
    </select>
    <span class="grow"></span>
    <button @click="act('导出', exportDoc)"><FileDown />导出</button>
    <button
      :disabled="!!busy"
      @click="
        act('保存', async () => {
          await save();
          tell('已保存到文章库');
        })
      "
    >
      <Save />保存
    </button>
    <button class="primary" :disabled="!!busy" @click="act('同步', sync)">
      <Send />{{ synced?.media ? "更新微信草稿" : "同步微信草稿" }}
    </button>
    <button class="mobile" @click="mobilePreview = !mobilePreview">
      <Smartphone />{{ mobilePreview ? "编辑" : "预览" }}
    </button>
  </div>
  <div v-if="busy" class="banner">{{ busy }}中，请稍候…</div>
  <div class="split edit" :class="{ showpreview: mobilePreview }">
    <fieldset class="stack" :disabled="!!busy">
      <section class="panel pad stack">
        <div class="row">
          <h3>创作资料</h3>
          <span class="grow"></span
          ><button
            class="link"
            :disabled="a.refs.length >= 12"
            @click="a.refs.push({ title: '', url: '', excerpt: '' })"
          >
            <Plus />添加来源
          </button>
        </div>
        <details v-for="(r, i) in a.refs" :key="i" :open="!r.url">
          <summary>
            {{ i + 1 }} · {{ r.title || domain(r.url) || "新增参考资料" }}
          </summary>
          <div class="stack tight">
            <input v-model="r.title" placeholder="资料名称" /><input
              v-model="r.url"
              placeholder="https://..."
            />
            <textarea
              rows="3"
              v-model="r.excerpt"
              placeholder="摘录、数据与限制条件"
              maxlength="3000"
            ></textarea>
            <div class="row wrap">
              <a
                v-if="/^https?:\/\//.test(r.url)"
                :href="r.url"
                target="_blank"
                rel="noopener"
                ><ExternalLink />查看原文</a
              ><button
                @click="
                  act('读取', async () => {
                    r.excerpt = (await api('/reference', r)).excerpt;
                  })
                "
              >
                <ScanText />提取摘录</button
              ><span class="grow"></span
              ><button title="移除" @click="a.refs.splice(i, 1)">
                <Trash2 />
              </button>
            </div>
          </div>
        </details>
        <div class="plan" v-if="draft.plan">
          <b>建议实测步骤</b>
          <ol>
            <li v-for="step in draft.plan">{{ step }}</li>
          </ol>
        </div>
        <label
          >我的观点与实测记录<textarea
            v-model="a.note"
            rows="3"
            maxlength="4000"
            placeholder="这条消息对读者意味着什么？补充你核实过的条件和体验。"
          ></textarea>
        </label>
        <div class="row wrap">
          <select v-model="a.style">
            <option
              v-for="s in [
                '朋友分享',
                '技术博主',
                '新闻解读',
                '资源合集',
                '产品测评',
              ]"
            >
              {{ s }}
            </option>
          </select>
          <select v-model="model" aria-label="写作模型">
            <option value="">本地提纲</option>
            <option v-for="m in conn.models">{{ m }}</option>
          </select>
          <button class="link" @click="emit('setup-model')">配置大模型</button>
          <span class="grow"></span
          ><button @click="act('生成提纲', () => generate('outline'))">
            生成提纲
          </button>
          <button
            v-if="model"
            class="primary"
            @click="act('辅助写作', () => generate('draft'))"
          >
            <PenLine />起草
          </button>
          <button
            v-if="model && a.text"
            @click="act('润色', () => generate('polish'))"
          >
            润色
          </button>
        </div>
        <small>{{
          model
            ? "生成时将把资料、观点和正文发送给所选模型服务。"
            : "选择已配置的模型后，可生成完整初稿和润色。"
        }}</small>
      </section>
      <section class="panel pad stack">
        <input class="headline" v-model="a.title" placeholder="输入文章标题" />
        <div v-if="a.titles.length" class="stack tight">
          <button v-for="t of a.titles" @click="a.title = t">{{ t }}</button>
        </div>
        <div class="row wrap">
          <select v-model="a.category">
            <option v-for="c in cats">{{ c }}</option></select
          ><input
            v-model="a.author"
            placeholder="作者"
            class="grow"
            maxlength="16"
          />
        </div>
        <textarea
          v-model="a.digest"
          rows="2"
          placeholder="摘要，最多 120 字"
        ></textarea>
        <div class="row wrap">
          <b>正文</b><small>Markdown · {{ a.text.length }} 字符</small
          ><span class="grow"></span
          ><label class="button"
            ><ImagePlus />插入配图<input
              type="file"
              hidden
              accept="image/*"
              @change="(event: Event) => act('上传', () => upload(event))"
          /></label>
        </div>
        <textarea
          class="bodytext"
          rows="18"
          v-model="a.text"
          placeholder="在此撰写，使用 ## 小标题、**加粗**、> 引用…"
        ></textarea>
        <input v-model="a.footer" placeholder="文末签名" />
      </section>
    </fieldset>
    <aside class="stack preview">
      <section class="panel pad stack">
        <div class="row wrap">
          <h3>微信预览</h3>
          <span class="grow"></span
          ><select v-model="a.theme">
            <option>松石</option>
            <option>海蓝</option>
            <option>琥珀</option>
          </select>
          <label class="button"
            >换封面<input
              type="file"
              hidden
              accept="image/*"
              @change="
                (event: Event) => act('上传', () => upload(event, true))
              "
          /></label>
        </div>
        <img class="cover" v-if="cover" :src="cover" alt="封面" />
        <div class="row">
          <a :href="cover" download="封面.jpg">下载封面</a
          ><button class="link" v-if="a.cover" @click="a.cover = ''">
            恢复自动封面
          </button>
        </div>
        <h2>{{ a.title || "文章标题" }}</h2>
        <small>{{ a.author }} · {{ a.title.length }} / 32 字</small>
        <div class="prose" v-html="preview.html"></div>
      </section>
      <section class="panel pad stack">
        <h3>同步前检查</h3>
        <div
          class="issue"
          v-for="i in [...preview.errors, ...preview.warnings]"
        >
          {{ i }}
        </div>
        <label class="row"
          ><input
            type="checkbox"
            v-model="a.verified"
          />我已核对事实、来源和素材使用权限</label
        >
        <select v-if="account" v-model="account">
          <option v-for="id in conn.accounts">{{ id }}</option></select
        ><small v-else>请在启动器中配置公众号</small>
        <small v-if="synced?.media"
          >已关联微信草稿 · v{{ synced.version }}</small
        >
      </section>
    </aside>
  </div>
</template>
