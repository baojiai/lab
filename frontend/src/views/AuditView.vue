<script setup>
import { useTask } from '../composables/useTask.js';
import { ref, onMounted } from 'vue';
import { api } from '../services/api.js';
import { state } from '../services/state.js';
import PageHeading from '../components/PageHeading.vue';
import Panel from '../components/Panel.vue';
import TaskState from '../components/TaskState.vue';
import LogLinks from '../components/LogLinks.vue';
const rows = ref([]);
const { loading, error, run } = useTask();
async function load() {
  await run(async (current) => {
    const result = await api('/audit');
    if (current()) rows.value = result;
  });
}
onMounted(load);
</script>
<template>
  <PageHeading :title="state.user.role === 'admin' ? '操作日志' : '操作记录'" /><Panel
    :title="state.user.role === 'admin' ? '流程记录' : '复核与导出记录'"
    ><TaskState
      :loading="loading"
      :error="error"
      :empty="!rows.length"
      empty-text="暂无操作记录"
      @retry="load"
      ><div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <template v-if="state.user.role === 'admin'"><th>流程动态</th></template
              ><template v-else
                ><th>操作人</th>
                <th>操作</th>
                <th>对象</th></template
              >
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id">
              <td>{{ row.at?.slice(0, 19).replace('T', ' ') }}</td>
              <td v-if="state.user.role === 'admin'">{{ row.summary }}</td>
              <template v-else
                ><td>{{ row.actor }}</td>
                <td>
                  {{ row.record_no ? row.record_no + ' ' : ''
                  }}{{
                    row.action === '导出PDF' ? (row.report_kind || '报告') + '导出' : row.action
                  }}
                </td>
                <td><LogLinks :row="row" /></td
              ></template>
            </tr>
          </tbody>
        </table></div></TaskState
  ></Panel>
</template>
