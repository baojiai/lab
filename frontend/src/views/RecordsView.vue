<script setup>
import { computed, onMounted, onBeforeUnmount, reactive, ref } from 'vue';
import { useRoute } from 'vue-router';
import { state, refreshBusiness, statuses, recordNeedsAttention } from '../services/state.js';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import PageHeading from '../components/PageHeading.vue';
import TaskState from '../components/TaskState.vue';
import RecordTable from '../components/RecordTable.vue';
import RecordPreview from '../components/RecordPreview.vue';
const route = useRoute(),
  pending = route.name === 'pending',
  filter = reactive({
    balance: '',
    operator: '',
    start: '',
    end: '',
    conclusion: '',
    status: route.query.status || (pending ? 'pending' : ''),
    attention: route.query.attention === 'true',
  }),
  rows = ref([]),
  total = ref(0),
  offset = ref(0),
  loading = ref(true),
  error = ref(''),
  selected = ref(null),
  previewLoading = ref(false),
  previewError = ref(''),
  previewId = ref('');
const limit = 30;
const filtersExpanded = ref(false);
const filterCount = computed(
  () => Object.values(filter).filter((value) => value !== '' && value !== false).length
);
let request,
  detailRequest,
  alive = true;
const metrics = computed(() =>
  [
    ['待核对身份', 'identity_pending'],
    ['待确认', 'confirming'],
    ['待复核', 'pending'],
    ['已复核', 'reviewed'],
    ['需关注', 'attention'],
  ].map(([label, status]) => ({
    label,
    status,
    count: state.records.filter((r) =>
      status === 'attention' ? recordNeedsAttention(r) : r.status === status
    ).length,
  }))
);
async function preview(id) {
  detailRequest?.abort();
  const current = (detailRequest = new AbortController());
  previewId.value = id;
  previewLoading.value = true;
  previewError.value = '';
  try {
    const result = await api('/records/' + id, 'GET', undefined, { signal: current.signal });
    if (alive && detailRequest === current && previewId.value === id) selected.value = result;
  } catch (e) {
    if (alive && detailRequest === current && e.name !== 'AbortError')
      previewError.value = e.message;
  } finally {
    if (alive && detailRequest === current && previewId.value === id) previewLoading.value = false;
  }
}
async function load() {
  request?.abort();
  const current = (request = new AbortController());
  loading.value = true;
  error.value = '';
  try {
    const params = new URLSearchParams({
      ...filter,
      attention: String(filter.attention),
      paginated: 'true',
      offset: offset.value,
      limit,
    });
    const page = await api('/records?' + params, 'GET', undefined, { signal: current.signal });
    if (!alive || request !== current) return;
    rows.value = page.items;
    total.value = page.total;
    if (page.items.length) await preview(page.items[0].id);
    else {
      detailRequest?.abort();
      selected.value = null;
      previewId.value = '';
      previewLoading.value = false;
    }
  } catch (e) {
    if (alive && request === current && e.name !== 'AbortError') error.value = e.message;
  } finally {
    if (alive && request === current && !current.signal.aborted) loading.value = false;
  }
}
function apply() {
  filtersExpanded.value = false;
  offset.value = 0;
  load();
}
function reset() {
  Object.assign(filter, {
    balance: '',
    operator: '',
    start: '',
    end: '',
    conclusion: '',
    status: '',
    attention: false,
  });
  apply();
}
function metric(status) {
  filter.attention = status === 'attention';
  filter.status = filter.attention ? '' : status;
  apply();
}
onMounted(async () => {
  try {
    await refreshBusiness();
    if (alive) await load();
  } catch (e) {
    error.value = e.message;
    loading.value = false;
  }
});
onBeforeUnmount(() => {
  alive = false;
  request?.abort();
  detailRequest?.abort();
});
</script>
<template>
  <PageHeading :title="pending ? '待复核' : '校验记录'"
    ><template v-if="state.user.role === 'operator'" #actions
      ><button class="primary" @click="navigate('upload')">上传校验视频</button></template
    ></PageHeading
  >
  <div class="record-metrics">
    <button
      v-for="m in metrics"
      :key="m.status"
      :data-record-status="m.status"
      :class="{
        chosen: filter.status === m.status || (filter.attention && m.status === 'attention'),
      }"
      @click="metric(m.status)"
    >
      {{ m.label }}<strong>{{ m.count }}</strong>
    </button>
  </div>
  <div class="record-management">
    <section class="panel record-ledger">
      <button
        id="toggle-record-filters"
        class="mobile-filter-toggle"
        :aria-expanded="filtersExpanded"
        aria-controls="record-filter-form"
        @click="filtersExpanded = !filtersExpanded"
      >
        <span
          >筛选<span v-if="filterCount"> · {{ filterCount }} 项</span></span
        >
        <span>{{ filtersExpanded ? '收起' : '展开' }}</span>
      </button>
      <form
        id="record-filter-form"
        class="toolbar"
        :class="{ 'is-open': filtersExpanded }"
        @submit.prevent="apply"
      >
        <div>
          <label for="fb">天平编号</label
          ><select id="fb" v-model="filter.balance">
            <option value="">全部天平</option>
            <option v-for="b in state.balances" :key="b.code" :value="b.code">
              {{ b.code }} · {{ b.unique }}
            </option>
          </select>
        </div>
        <div>
          <label for="fo">检验人员</label
          ><input id="fo" v-model="filter.operator" placeholder="姓名或编号" />
        </div>
        <div>
          <label for="fs">校验开始日期</label><input id="fs" v-model="filter.start" type="date" />
        </div>
        <div>
          <label for="fe">校验结束日期</label><input id="fe" v-model="filter.end" type="date" />
        </div>
        <div>
          <label for="fc">校验结论</label
          ><select id="fc" v-model="filter.conclusion">
            <option value="">全部结论</option>
            <option v-for="c in ['校验有效', '天平异常', '过程无效', '身份不一致']" :key="c" :value="c">
              {{ c === '天平异常' ? '不合格' : c }}
            </option>
          </select>
        </div>
        <div>
          <label for="fst">处理状态</label
          ><select id="fst" v-model="filter.status">
            <option value="">全部状态</option>
            <option v-for="(label, value) in statuses" :key="value" :value="value">
              {{ label }}
            </option>
          </select>
        </div>
        <button id="filter" class="primary">查询</button>
      </form>
      <div class="ledger-heading">
        <span id="record-count">{{ loading ? '正在查询…' : `共 ${total} 条记录` }}</span><button
          id="reset-filters"
          @click="reset"
        >
          重置筛选
        </button>
      </div>
      <div id="rows" :aria-busy="loading">
        <TaskState
          :loading="loading"
          :error="error"
          :empty="!rows.length"
          empty-text="没有符合条件的记录"
          @retry="load"
          ><RecordTable :rows="rows" selectable :selected="previewId" @select="preview"
        /></TaskState>
      </div>
      <div class="pagination">
        <button
          id="previous-page"
          :disabled="!offset || loading"
          @click="
            offset -= limit;
            load();
          "
        >
          上一页</button
        ><span id="page-status"
          >第 {{ Math.floor(offset / limit) + 1 }} /
          {{ Math.max(1, Math.ceil(total / limit)) }} 页</span
        ><button
          id="next-page"
          :disabled="offset + limit >= total || loading"
          @click="
            offset += limit;
            load();
          "
        >
          下一页
        </button>
      </div>
    </section>
    <aside id="record-preview" class="panel record-preview" aria-label="所选记录摘要">
      <TaskState
        :loading="previewLoading"
        :error="previewError"
        :empty="!selected"
        empty-text="请选择一条记录"
        @retry="preview(previewId)"
        ><RecordPreview :record="selected"
      /></TaskState>
    </aside>
  </div>
</template>
