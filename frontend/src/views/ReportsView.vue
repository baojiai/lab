<script setup>
import { onMounted, onBeforeUnmount, reactive, ref, watch, computed } from 'vue';
import { state, refreshBusiness, toast } from '../services/state.js';
import { api, download } from '../services/api.js';
import { rememberTemplateChoice, preferredTemplate } from '../../report-template-choice.js';
import PageHeading from '../components/PageHeading.vue';
import Panel from '../components/Panel.vue';
import TaskState from '../components/TaskState.vue';
const form = reactive({
    kind: 'daily',
    balance: '',
    start: '',
    end: '',
    template_id: '',
    conclusion: '',
  }),
  templates = ref([]),
  loading = ref(true),
  error = ref(''),
  previewError = ref(''),
  previewBusy = ref(false),
  exporting = ref(false),
  source = ref('');
let sequence = 0,
  alive = true,
  initialized = false;
const available = computed(() => templates.value.filter((t) => t.active && t.kind === form.kind));
function invalidate() {
  sequence++;
  source.value = '';
  previewError.value = '';
  previewBusy.value = false;
}
watch(form, invalidate);
watch(
  () => form.kind,
  (kind) => {
    if (initialized) form.template_id = preferredTemplate(state.user.code, kind, templates.value);
  }
);
watch(
  () => form.template_id,
  (code) => {
    if (initialized) rememberTemplateChoice(state.user.code, form.kind, code);
  }
);
async function load() {
  loading.value = true;
  error.value = '';
  try {
    await refreshBusiness();
    templates.value = await api('/templates');
    form.template_id = preferredTemplate(state.user.code, form.kind, templates.value);
    initialized = true;
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
function query() {
  if (form.start && form.end && form.start > form.end) throw Error('开始日期不能晚于结束日期');
  const params = new URLSearchParams(form),
    template = templates.value.find((t) => t.code === form.template_id);
  if (template) params.set('template_version', template.version);
  return params;
}
async function preview() {
  const version = ++sequence;
  previewBusy.value = true;
  previewError.value = '';
  source.value = '';
  try {
    const params = query();
    await api('/reports?preview=true&' + params);
    if (alive && version === sequence) source.value = '/api/reports?render_preview=true&' + params;
  } catch (e) {
    if (alive && version === sequence) previewError.value = e.message;
  } finally {
    if (alive && version === sequence) previewBusy.value = false;
  }
}
async function generate() {
  exporting.value = true;
  try {
    await download('/reports?' + query());
    toast('报告已生成');
  } catch (e) {
    previewError.value = e.message;
  } finally {
    exporting.value = false;
  }
}
onMounted(load);
onBeforeUnmount(() => {
  alive = false;
  sequence++;
});
</script>
<template>
  <PageHeading title="报告导出" /><TaskState :loading="loading" :error="error" @retry="load"
    ><div class="report-workspace">
      <Panel title="导出范围"
        ><form id="export" class="panel-body" @submit.prevent="generate">
          <div class="field">
            <label for="export-kind">记录类型</label
            ><select id="export-kind" name="kind" v-model="form.kind">
              <option value="daily">单日天平校验记录</option>
              <option value="range">日期范围校验统计记录</option>
              <option value="inventory">天平清单</option>
            </select>
          </div>
          <div class="field">
            <label for="export-balance">天平编号</label
            ><select id="export-balance" name="balance" v-model="form.balance">
              <option value="">全部天平</option>
              <option v-for="b in state.balances" :key="b.code" :value="b.code">
                {{ b.code }} · {{ b.unique }}
              </option>
            </select>
          </div>
          <div class="grid2">
            <div class="field">
              <label for="export-start">{{ form.kind === 'range' ? '拍摄开始日期' : '开始日期' }}</label
              ><input id="export-start" name="start" v-model="form.start" type="date" />
            </div>
            <div class="field">
              <label for="export-end">{{ form.kind === 'range' ? '拍摄结束日期' : '结束日期' }}</label
              ><input id="export-end" name="end" v-model="form.end" type="date" />
            </div>
          </div>
          <div class="field">
            <label for="report-template">报告模板</label
            ><select id="report-template" name="template_id" v-model="form.template_id">
              <option value="">{{ form.kind === 'daily' ? '记录原模板' : '系统默认模板' }}</option>
              <option v-for="t in available" :key="t.code" :value="t.code">
                {{ t.name }} · V{{ t.version }}
              </option>
            </select>
          </div>
          <div class="field">
            <label for="export-conclusion">校验结论</label
            ><select id="export-conclusion" name="conclusion" v-model="form.conclusion">
              <option value="">全部已复核结论</option>
              <option>校验有效</option>
              <option>天平异常</option>
              <option>过程无效</option>
            </select>
          </div>
          <div class="actions">
            <button id="preview" type="button" :disabled="previewBusy" @click="preview">
              {{ previewBusy ? '正在生成预览…' : '预览报告' }}</button><button
              class="primary"
              :disabled="exporting"
            >
              {{ exporting ? '正在生成报告…' : '生成并导出' }}
            </button>
          </div>
        </form>
        <div class="export-signature">
          <strong>{{ state.user.name }}</strong><span>签名：</span
          ><img
            class="signature"
            :src="'/api/signature-preview'"
            alt="尚未绑定电子签名"
          /></div></Panel
      ><Panel title="导出预览"
        ><div id="export-preview" class="pdf-preview-body">
          <div v-if="previewBusy" class="view-state" role="status">正在生成预览…</div>
          <div v-else-if="previewError" class="view-state state-error" role="alert">
            {{ previewError }}
          </div>
          <iframe v-else-if="source" :src="source" title="报告内容预览" />
          <div v-else class="view-state">暂无预览</div>
        </div></Panel
      >
    </div></TaskState
  >
</template>
