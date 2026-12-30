<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { RefreshCw, X, Check } from "@lucide/vue";
import { api } from "./api";

const props = defineProps<{ models: string[] }>();
const emit = defineEmits<{ close: []; saved: [models: string[]] }>();
const dialog = ref<HTMLDialogElement>();
const base = ref(""),
  key = ref(""),
  model = ref("");
const choices = ref<string[]>([]);
const busy = ref("加载"),
  error = ref(""),
  available = ref(false),
  stored = ref(false);
const manual = ref(true);

watch(
  [base, key],
  () => {
    choices.value = [];
    model.value = "";
    error.value = "";
    manual.value = true;
  },
  { flush: "sync" },
);

onMounted(async () => {
  dialog.value?.showModal();
  try {
    const config = await api("/model/setup");
    available.value = config.available;
    if (!available.value) return;
    base.value = config.base;
    stored.value = config.has_key;
    model.value = props.models[0] || "";
    choices.value = [...props.models];
    manual.value = !choices.value.length;
  } catch (e: any) {
    error.value = e.message;
  } finally {
    busy.value = "";
  }
});

async function run(save: boolean) {
  if (busy.value) return;
  busy.value = save ? "保存" : "获取";
  error.value = "";
  try {
    const values = { base: base.value.trim(), key: key.value.trim() };
    if (save) {
      const result = await api("/model/save", {
        ...values,
        model: model.value.trim(),
        others: choices.value,
      });
      emit("saved", [
        result.model,
        ...choices.value.filter((x) => x !== result.model),
      ]);
    } else {
      const result = await api("/model/list", values);
      choices.value = result.models;
      model.value = choices.value.includes(props.models[0])
        ? props.models[0]
        : choices.value[0];
      manual.value = false;
    }
  } catch (e: any) {
    error.value = e.message;
    if (!save) manual.value = true;
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <dialog
    ref="dialog"
    class="panel dialog pad model-dialog"
    aria-labelledby="model-title"
    @cancel.prevent="!busy && emit('close')"
  >
    <div class="row">
      <h2 id="model-title">配置大模型</h2>
      <span class="grow"></span>
      <button
        aria-label="关闭"
        :disabled="busy === '保存'"
        @click="emit('close')"
      >
        <X />
      </button>
    </div>
    <p v-if="busy === '加载'">正在读取配置…</p>
    <p v-else-if="!available">
      {{
        error ||
        "请在运行拾讯的 Windows 电脑上，通过控制台打开本机工作台配置模型。"
      }}
    </p>
    <fieldset v-else :disabled="!!busy" class="stack">
      <small
        >使用兼容 Chat Completions
        的接口。获取列表时，密钥将发送到所填地址，请先核对服务商域名。</small
      >
      <label
        >接口地址
        <input
          v-model="base"
          type="url"
          autocomplete="off"
          spellcheck="false"
          maxlength="2048"
          placeholder="https://example.com/v1"
        />
      </label>
      <label
        >接口密钥
        <input
          type="password"
          v-model="key"
          autocomplete="off"
          spellcheck="false"
          :placeholder="
            stored
              ? '已加密保存，重新配置时请再次输入'
              : '填写服务商密钥，本机免密模型可留空'
          "
        />
      </label>
      <button :disabled="!base.trim()" @click="run(false)">
        <RefreshCw :class="{ spin: busy === '获取' }" />{{
          busy === "获取" ? "正在获取…" : "获取模型列表"
        }}
      </button>
      <div class="row">
        <b>默认写作模型</b><span class="grow"></span>
        <button
          class="link"
          v-if="choices.length"
          @click="
            manual = !manual;
            model = manual ? '' : choices[0];
          "
        >
          {{ manual ? "从列表选择" : "手动输入" }}
        </button>
      </div>
      <input
        v-if="manual"
        v-model="model"
        maxlength="256"
        placeholder="接口不支持获取列表时，可手动填写模型 ID"
        aria-label="手动填写模型 ID"
      />
      <select v-else v-model="model" aria-label="默认写作模型">
        <option v-for="item in choices" :key="item" :value="item">
          {{ item }}
        </option>
      </select>
      <small v-if="choices.length"
        >共
        {{ choices.length }}
        个模型，请选择支持对话的模型。调用写作服务可能产生费用。</small
      >
      <p v-if="error" role="alert" class="issue">{{ error }}</p>
      <button
        class="primary"
        :disabled="!model.trim() || !base.trim()"
        @click="run(true)"
      >
        <Check />{{ busy === "保存" ? "正在保存…" : "加密保存并启用" }}
      </button>
    </fieldset>
  </dialog>
</template>
