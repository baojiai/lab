<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue';
import { state, refreshBusiness } from '../services/state.js';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import { $, on, formModal, field, panel, esc } from '../services/forms.js';
import { openBalanceBasics, assignPlan, renderPlans, hasPlan } from '../../balance-editor.js';
import { renderCatalog } from '../../catalog.js';
import PageHeading from '../components/PageHeading.vue';
import Panel from '../components/Panel.vue';
import TaskState from '../components/TaskState.vue';
import StatusTag from '../components/StatusTag.vue';
const root = ref(),
  loading = ref(true),
  error = ref('');
let alive = true;
const ui = { api, formModal, field, esc, navigate: (...args) => alive && navigate(...args) };
function basics(b) {
  return openBalanceBasics(b, {}, ui);
}
async function load() {
  loading.value = true;
  error.value = '';
  try {
    await refreshBusiness();
    if (!alive) return;
    const target = root.value;
    target.replaceChildren();
    const scoped = (selector) =>
        selector === '#content' ? target : target.querySelector(selector) || $(selector),
      isCurrent = () => alive;
    await renderCatalog({
      $: scoped,
      on,
      api,
      formModal,
      field,
      panel,
      esc,
      navigate: ui.navigate,
      modal: $('#modal'),
      me: state.user,
      isCurrent,
    });
    if (alive)
      await renderPlans({
        $: scoped,
        api,
        panel,
        esc,
        on,
        formModal,
        field,
        navigate: ui.navigate,
        isCurrent,
      });
  } catch (e) {
    if (alive) error.value = e.message;
  } finally {
    if (alive) loading.value = false;
  }
}
onMounted(load);
onBeforeUnmount(() => (alive = false));
</script>
<template>
  <PageHeading title="基础资料"
    ><template #actions
      ><button class="primary" data-action="new-balance" @click="basics(null)">
        新增天平
      </button></template
    ></PageHeading
  ><Panel title="天平基本资料"
    ><TaskState
      :loading="loading"
      :error="error"
      :empty="!state.balances.length"
      empty-text="暂无天平资料"
      @retry="load"
      ><div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>天平编号 / 唯一号</th>
              <th>量程 g / 分度值 mg</th>
              <th>校验方案</th>
              <th>标准砝码 g</th>
              <th>状态</th>
              <th />
            </tr>
          </thead>
          <tbody>
            <tr v-for="b in state.balances" :key="b.code">
              <td>
                <strong>{{ b.code }}</strong><small class="cell-secondary">{{ b.unique }}</small
                ><small class="cell-secondary">{{
                  [b.brand, b.model].filter(Boolean).join(' ')
                }}</small>
              </td>
              <td>{{ b.maximum }} / {{ b.division }}</td>
              <td>
                {{ hasPlan(b) ? b.plan_id || '原有方案' : '待配置' }}
                <small v-if="b.plan_version" class="cell-secondary">
                  方案 V{{ b.plan_version }} · 砝码组 {{ b.weight_group }}
                  <template v-if="b.weight_group_version != null"
                    >V{{ b.weight_group_version }}</template
                  >
                </small>
              </td>
              <td>{{ b.rules.map((r) => r.nominal).join(' / ') || '—' }}</td>
              <td><StatusTag :value="b.active ? '启用' : '停用'" /></td>
              <td>
                <div class="admin-row-actions">
                  <button :data-balance="b.code" @click="basics(b)">编辑基本资料</button
                  ><button :data-plan="b.code" @click="assignPlan(b, ui)">关联校验方案</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div></TaskState
    ></Panel
  >
  <div ref="root" class="catalog-components" />
</template>
