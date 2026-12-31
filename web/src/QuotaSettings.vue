<script setup lang="ts">
import { computed } from "vue";
import { Plus, Trash2 } from "@lucide/vue";

type Rule = { group: string; minimum: number; maximum: number | null };
const props = defineProps<{ groups: string[] }>();
const mode = defineModel<"quota" | "heat">("mode", { required: true });
const limit = defineModel<number>("limit", { required: true });
const rules = defineModel<Rule[]>({ required: true });
const available = computed(() =>
  props.groups.filter((g) => !rules.value.some((r) => r.group === g)),
);
const reserved = computed(() =>
  rules.value.reduce((total, r) => total + r.minimum, 0),
);
const validLimit = computed(
  () => Number.isSafeInteger(limit.value) && limit.value > 0,
);
const valid = (n: number) => Number.isSafeInteger(n) && n >= 0;
const error = computed(() => {
  if (!validLimit.value) return "每轮最多选题数必须是正整数";
  for (const r of rules.value) {
    if (!valid(r.minimum) || (r.maximum !== null && !valid(r.maximum)))
      return `${r.group} 的配额必须是非负整数`;
    if (r.maximum !== null && r.minimum > r.maximum)
      return `${r.group} 的最少篇数不能超过最多篇数`;
    if (mode.value === "quota" && r.maximum !== null && r.maximum > limit.value)
      return `${r.group} 的最多篇数不能超过 ${limit.value} 篇`;
  }
  return mode.value === "quota" && reserved.value > limit.value
    ? `保底总数不能超过 ${limit.value} 篇`
    : "";
});
defineExpose({ error });

function add() {
  rules.value.push({
    group: available.value[0],
    minimum: 0,
    maximum: null,
  });
}
function setMaximum(rule: Rule, event: Event) {
  const input = event.target as HTMLInputElement;
  rule.maximum =
    input.value === "" && !input.validity.badInput ? null : input.valueAsNumber;
}
function percent(n: number) {
  return validLimit.value && valid(n) && n <= limit.value
    ? `${Math.round((1000 * n) / limit.value) / 10}%`
    : "—";
}
</script>

<template>
  <section class="panel pad stack quotas" aria-label="选题规则">
    <div class="row">
      <h3 class="grow">选题规则</h3>
      <button v-if="mode === 'quota' && available.length" @click="add">
        <Plus />添加规则
      </button>
    </div>
    <label class="row">
      <span class="grow">规则模式</span>
      <select v-model="mode">
        <option value="quota">按类型配额</option>
        <option value="heat">按热度排序</option>
      </select>
    </label>
    <label class="row">
      <span class="grow">每轮最多选题数</span>
      <input
        v-model.number="limit"
        type="number"
        min="1"
        aria-label="每轮最多选题数"
      />
      篇
    </label>
    <div class="stack tight" v-if="mode === 'quota' && rules.length">
      <div class="rule muted">
        <small>分类</small><small>最少篇数</small><small>最多篇数</small>
        <small class="share">占比范围</small>
      </div>
      <div class="rule" v-for="(rule, i) in rules" :key="i">
        <select v-model="rule.group" :aria-label="`规则 ${i + 1} 分类`">
          <option
            v-for="g in groups"
            :key="g"
            :disabled="g !== rule.group && !available.includes(g)"
          >
            {{ g }}
          </option>
        </select>
        <input
          v-model.number="rule.minimum"
          type="number"
          min="0"
          :max="limit"
          :aria-label="`${rule.group} 最少篇数`"
        />
        <input
          :value="rule.maximum"
          @input="setMaximum(rule, $event)"
          type="number"
          min="0"
          :max="limit"
          placeholder="不限"
          :aria-label="`${rule.group} 最多篇数`"
        />
        <small class="share"
          >{{ percent(rule.minimum) }} –
          {{ percent(rule.maximum ?? limit) }}</small
        >
        <button
          class="link"
          :aria-label="`删除 ${rule.group} 规则`"
          title="删除规则"
          @click="rules.splice(i, 1)"
        >
          <Trash2 />
        </button>
      </div>
    </div>
    <div class="stack tight">
      <span v-if="error" role="alert" class="issue">{{ error }}</span>
      <span v-else-if="mode === 'heat'" class="accent"
        >按热度从高到低选取前 {{ limit }} 篇</span
      >
      <span v-else class="accent"
        >每轮最多 {{ limit }} 篇 · 保底 {{ reserved }} 篇 · 其余
        {{ limit - reserved }} 篇按评分补齐</span
      >
      <small v-if="mode === 'heat'"
        >热度分相同时，先看综合评分，再看发布时间。此模式不使用分类配额，切回后保留原规则。</small
      >
      <small v-else
        >最多篇数留空表示该类不限，设为 0 则不推荐。删除规则只取消限制。GitHub
        按主来源统计，VPS 包含免费和收费两类。</small
      >
      <small>保存后立即重新筛选本轮选题，后续采集也会沿用。</small>
    </div>
  </section>
</template>

<style scoped>
.quotas {
  container-type: inline-size;
}
.quotas label input {
  width: 96px;
}
.rule {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 70px 70px 102px 32px;
  gap: 8px;
  align-items: center;
  text-align: center;
}
.rule small:first-child {
  text-align: left;
}
.rule input {
  padding: 6px;
  text-align: center;
}
.rule button:hover {
  color: #b43d37;
}
@container (max-width: 440px) {
  .rule {
    grid-template-columns: minmax(0, 1fr) 52px 52px 30px;
    gap: 4px;
  }
  .muted .share {
    display: none;
  }
  .share {
    grid-row: 2;
    grid-column: 1 / -1;
    text-align: left;
  }
}
</style>
