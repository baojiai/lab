<script setup>
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { state, refreshBusiness } from '../services/state.js';
import { navigate } from '../services/navigation.js';
import { minuteTime } from '../../record-time.js';
import PageHeading from '../components/PageHeading.vue';
import TaskState from '../components/TaskState.vue';
const route = useRoute(),
  router = useRouter(),
  balance = ref(''),
  record = ref(route.query.record || ''),
  loading = ref(true),
  error = ref('');
const records = computed(() =>
  state.records.filter((r) => !balance.value || r.balance.code === balance.value)
);
const selected = computed(() => state.records.find((r) => r.id === record.value));
const charts = computed(() =>
  selected.value
    ? selected.value.balance.rules.map((rule, i) => {
        const points = Array.from({ length: rule.repeats || 3 }, (_, j) =>
            selected.value.readings.find((x) => x.rule_index === i && x.repeat === j + 1)
          ),
          vals = points.filter(Boolean).map((x) => Number(x.value) / (x.unit === 'mg' ? 1000 : 1)),
          n = +rule.nominal,
          lo = Math.min(n * 0.998, +rule.lower, ...vals),
          hi = Math.max(n * 1.002, +rule.upper, ...vals),
          y = (v) => 205 - ((v - lo) / (hi - lo)) * 155,
          x = (j) => 80 + (j * 200) / Math.max(1, points.length - 1);
        return { rule, lo, hi, points, y, x, ticks: [lo, n, hi] };
      })
    : []
);
async function load() {
  loading.value = true;
  error.value = '';
  try {
    await refreshBusiness();
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
async function evidence(p) {
  await router.push({
    name: 'detail',
    params: { id: selected.value.id },
    query: { time: p.timestamp },
  });
}
const grams = (p) => Number(p.value) / (p.unit === 'mg' ? 1000 : 1);
onMounted(load);
</script>
<template>
  <PageHeading title="单次校验趋势" /><TaskState :loading="loading" :error="error" @retry="load"
    ><div class="toolbar">
      <div>
        <label for="tb">天平</label
        ><select id="tb" v-model="balance" @change="record = ''">
          <option value="">全部天平</option>
          <option v-for="b in state.balances" :key="b.code" :value="b.code">{{ b.code }}</option>
        </select>
      </div>
      <div class="trend-record-choice">
        <label for="tr">校验记录</label
        ><select id="tr" v-model="record">
          <option value="">选择一条校验记录</option>
          <option v-for="r in records" :key="r.id" :value="r.id">
            {{ r.record_no || r.id }} · {{ r.balance.code }} · {{ minuteTime(r.calibration_time) }}
          </option>
        </select>
      </div>
    </div>
    <div v-if="!selected" class="view-state">请选择校验记录</div>
    <div v-else class="charts">
      <section v-for="c in charts" :key="c.rule.nominal" class="chart">
        <h2>{{ c.rule.nominal }} g</h2>
        <p class="muted">允许范围 {{ c.rule.lower }} ~ {{ c.rule.upper }} g</p>
        <svg viewBox="0 0 330 260" role="img" :aria-label="c.rule.nominal + 'g 称量趋势'">
          <rect
            x="58"
            :y="c.y(+c.rule.upper)"
            width="245"
            :height="c.y(+c.rule.lower) - c.y(+c.rule.upper)"
            fill="#e6f3ed"
          />
          <g v-for="t in c.ticks" :key="t">
            <line x1="58" x2="303" :y1="c.y(t)" :y2="c.y(t)" stroke="#e1e8ec" />
            <text x="53" :y="c.y(t) + 3" text-anchor="end">{{ t.toFixed(5) }}</text>
          </g>
          <template v-for="(p, j) in c.points" :key="j">
            <text :x="c.x(j)" y="235" text-anchor="middle">第{{ j + 1 }}次</text>
            <line
              v-if="p && j && c.points[j - 1]"
              :x1="c.x(j - 1)"
              :x2="c.x(j)"
              :y1="c.y(grams(c.points[j - 1]))"
              :y2="c.y(grams(p))"
              stroke="#285f89"
              stroke-width="2"
            />
            <g
              v-if="p"
              class="chart-point"
              tabindex="0"
              role="button"
              :aria-label="'查看第' + (j + 1) + '次视频证据'"
              @click="evidence(p)"
              @keydown.enter="evidence(p)"
            >
              <circle
                :cx="c.x(j)"
                :cy="c.y(grams(p))"
                r="5"
                :fill="grams(p) < +c.rule.lower || grams(p) > +c.rule.upper ? '#c3454f' : '#18795e'"
              />
              <text :x="c.x(j)" :y="c.y(grams(p)) - 12" text-anchor="middle">
                {{ grams(p).toFixed(5) }}
              </text>
            </g>
            <text v-else :x="c.x(j)" y="180" text-anchor="middle">缺失</text>
          </template>
        </svg>
      </section>
    </div></TaskState
  >
</template>
