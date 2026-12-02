<script setup>
import { computed, onMounted, onBeforeUnmount, ref, reactive, watch } from 'vue';
import { state, refreshBusiness, toast } from '../services/state.js';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import { formModal, field, esc } from '../services/forms.js';
import { openBalanceBasics, hasPlan } from '../../balance-editor.js';
import { suggestDevice } from '../../device-preview.js';
import PageHeading from '../components/PageHeading.vue';
import Panel from '../components/Panel.vue';
import TaskState from '../components/TaskState.vue';
const templates = ref([]),
  file = ref(null),
  fileInput = ref(),
  loading = ref(true),
  error = ref(''),
  loadError = ref(''),
  busy = ref(false),
  detecting = ref(false),
  status = ref(''),
  form = reactive({ balance: '', template_id: '', confirmed: false });
let alive = true,
  selection = 0;
const balance = computed(() =>
  state.balances.find((b) => b.code === form.balance.trim().toUpperCase())
);
watch(balance, () => { form.confirmed = false; });
const balancesOpen = ref(false),
  combo = ref(null),
  activeBalances = computed(() =>
    state.balances.filter((b) => b.active).slice().sort((a, b) => a.code.localeCompare(b.code))
  );
function pickBalance(code) {
  form.balance = code;
  balancesOpen.value = false;
}
function closeBalances(event) {
  if (combo.value && !combo.value.contains(event.target)) balancesOpen.value = false;
}
async function load() {
  loading.value = true;
  loadError.value = '';
  try {
    const result = await Promise.all([api('/templates'), refreshBusiness()]);
    if (alive) templates.value = result[0];
  } catch (e) {
    if (alive) loadError.value = e.message;
  } finally {
    if (alive) loading.value = false;
  }
}
function register() {
  openBalanceBasics(
    null,
    {
      code: form.balance.trim().toUpperCase(),
      onSaved: async (b) => {
        await refreshBusiness();
        form.balance = b.code;
        toast('天平基本资料已保存');
      },
    },
    { api, formModal, field, esc, navigate }
  );
}
async function choose(f) {
  if (!f) return;
  form.confirmed = false;
  file.value = f;
  const version = ++selection,
    previous = form.balance;
  detecting.value = true;
  status.value = '';
  try {
    const code = await suggestDevice(f, {
      api,
      balances: state.balances,
      currentFile: () => (alive && selection === version ? file.value : null),
      status: (text) => {
        if (alive && selection === version) status.value = text;
      },
    });
    if (
      code &&
      alive &&
      selection === version &&
      (form.balance === previous || form.balance === code)
    )
      form.balance = code;
  } catch (e) {
    if (alive && selection === version) status.value = e.message;
  } finally {
    if (alive && selection === version) detecting.value = false;
  }
}
async function submit() {
  error.value = '';
  if (!file.value) {
    error.value = '请选择校验视频';
    return;
  }
  if (!balance.value) {
    register();
    return;
  }
  if (!balance.value.active) {
    error.value = '此天平已停用';
    return;
  }
  if (!hasPlan(balance.value)) {
    error.value = '该天平尚未配置校验方案，请在基础资料中关联';
    return;
  }
  busy.value = true;
  status.value = '正在上传…';
  try {
    const payload = new FormData();
    payload.set('file', file.value);
    payload.set('balance', balance.value.code);
    payload.set('template_id', form.template_id);
    const result = await api('/records', 'POST', payload);
    if (alive) await navigate('detail', result.id);
  } catch (e) {
    if (alive) error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(load);
onMounted(() => document.addEventListener('pointerdown', closeBalances));
onBeforeUnmount(() => {
  alive = false;
  selection++;
  document.removeEventListener('pointerdown', closeBalances);
});
</script>
<template>
  <PageHeading title="上传校验视频" /><TaskState :loading="loading" :error="loadError" @retry="load"
    ><details class="shooting-guide">
      <summary>拍摄要求</summary>
      <ol>
        <li>
          <strong>展示人员与天平编号</strong
          ><span>开头展示 PERSON、BALANCE 卡片，每张约 3 秒。</span>
        </li>
        <li>
          <strong>完整记录称量</strong
          ><span>每次示值稳定至少 3 秒，取下砝码后回零，再进行下一次。</span>
        </li>
        <li>
          <strong>显示屏清晰可见</strong><span>固定机位，保留显示单位和量程，避免反光与遮挡。</span>
        </li>
      </ol>
    </details>
    <Panel title="新建视频校验"
      ><form id="upload-form" class="panel-body upload-form" @submit.prevent="submit">
        <div
          id="drop"
          class="upload-zone"
          @dragover.prevent
          @drop.prevent="choose($event.dataTransfer.files[0])"
        >
          <label for="file"
            ><strong id="file-name">{{ file ? file.name : '拖放视频到这里，或点击选择' }}</strong
            ><small>MP4 · 最大 2GB · 不超过 2 小时</small></label
          ><input
            id="file"
            ref="fileInput"
            type="file"
            accept="video/mp4"
            @change="choose($event.target.files[0])"
          />
        </div>
        <div class="upload-fields">
          <div class="field">
            <label for="upload-balance">天平编号</label>
            <div class="inline-control">
              <div ref="combo" class="combo">
                <input
                  id="upload-balance"
                  v-model="form.balance"
                  list="balance-list"
                  pattern="[A-Za-z0-9_-]{2,30}"
                  maxlength="30"
                  required
                  aria-haspopup="listbox"
                  :aria-expanded="balancesOpen"
                  @blur="form.balance = form.balance.trim().toUpperCase()"
                  @keydown.esc="balancesOpen = false"
                /><button
                  class="combo-toggle"
                  type="button"
                  aria-label="选择天平编号"
                  :aria-expanded="balancesOpen"
                  @click="balancesOpen = !balancesOpen"
                >
                  <svg viewBox="0 0 12 8" aria-hidden="true">
                    <path d="M1 1l5 5 5-5" />
                  </svg>
                </button>
                <div v-if="balancesOpen" class="combo-menu" role="listbox">
                  <button
                    v-for="b in activeBalances"
                    :key="b.code"
                    type="button"
                    role="option"
                    :aria-selected="b.code === form.balance.trim().toUpperCase()"
                    @click="pickBalance(b.code)"
                  >
                    <strong>{{ b.code }}</strong><small>{{ b.unique }}</small>
                  </button>
                  <p v-if="!activeBalances.length" class="combo-empty">暂无启用天平</p>
                </div>
              </div>
              <button id="register-balance" type="button" @click="register">录入新天平</button>
            </div>
            <datalist id="balance-list">
              <option
                v-for="b in state.balances.filter((b) => b.active)"
                :key="b.code"
                :value="b.code"
              >
                {{ b.unique }}
              </option></datalist
            ><small v-if="balance" id="balance-status"
              >{{ balance.unique }} ·
              {{ hasPlan(balance) ? '方案已配置' : '待关联校验方案' }}</small
            >
          </div>
          <div class="field">
            <label for="upload-template">本次报告模板</label
            ><select id="upload-template" v-model="form.template_id">
              <option value="">默认日常校验模板</option>
              <option
                v-for="t in templates.filter((t) => t.active && t.kind === 'daily')"
                :key="t.code"
                :value="t.code"
              >
                {{ t.name }} · V{{ t.version }}
              </option>
            </select>
          </div>
          <div class="field">
            <label for="upload-operator">当前检验人员</label
            ><input
              id="upload-operator"
              disabled
              :value="state.user.name + ' / ' + state.user.code"
            />
          </div>
        </div>
        <p v-if="balance && hasPlan(balance)">
          设备唯一号 {{ balance.unique }} · 砝码 {{ balance.rules.map(r => r.nominal + ' g × ' + (r.repeats || 3)).join('、') }}
          · {{ balance.stability_indicator === 'unit_visible' ? '显示单位后判稳' : '忙碌圆圈消失后判稳' }}
        </p>
        <label class="check-line"
          ><input
            v-model="form.confirmed"
            type="checkbox"
            required
          />已核对视频中的设备、砝码方案与当前登录人员</label
        >
        <div v-if="error" class="login-error" role="alert">{{ error }}</div>
        <p v-if="status" id="device-preview-status" role="status">{{ status }}</p>
        <div class="actions">
          <button id="upload-button" class="primary" :disabled="busy || detecting">
            {{ busy ? '正在上传…' : detecting ? '正在识别天平…' : '开始分析' }}
          </button>
        </div>
      </form></Panel
    ></TaskState
  >
</template>
