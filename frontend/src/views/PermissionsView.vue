<script setup>
import { useTask } from '../composables/useTask.js';
import { onMounted, ref } from 'vue';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import { roles } from '../services/state.js';
import PageHeading from '../components/PageHeading.vue';
import Panel from '../components/Panel.vue';
import TaskState from '../components/TaskState.vue';
const users = ref([]);
const { loading, error, run } = useTask();
const duties = [
  ['admin', '账号维护、角色分配、复核签名绑定、流程日志'],
  ['operator', '视频上传、示值核对、仪器确认、提交复核'],
  ['reviewer', '校验复核、退回修改、报告导出、基础资料维护'],
];
async function load() {
  await run(async (current) => {
    const result = await api('/users');
    if (current()) users.value = result;
  });
}
onMounted(load);
</script>
<template>
  <PageHeading title="角色与权限"
    ><template #actions
      ><button class="primary" @click="navigate('people')">调整人员角色</button></template
    ></PageHeading
  ><TaskState :loading="loading" :error="error" @retry="load"
    ><Panel title="内置角色"
      ><div class="table-wrap">
        <table class="role-definitions-table">
          <thead>
            <tr>
              <th>角色</th>
              <th>账号数</th>
              <th>工作职责</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="[role, duty] in duties" :key="role">
              <td>
                <strong>{{ roles[role] }}</strong>
              </td>
              <td>{{ users.filter((u) => u.role === role).length }}</td>
              <td class="role-duties">{{ duty }}</td>
            </tr>
          </tbody>
        </table>
      </div></Panel
    ><Panel title="当前角色分配"
      ><div class="table-wrap">
        <table class="role-assignments-table">
          <thead>
            <tr>
              <th>人员编号</th>
              <th>姓名</th>
              <th>角色</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="u in users" :key="u.code">
              <td>{{ u.code }}</td>
              <td>{{ u.name }}</td>
              <td>{{ roles[u.role] }}</td>
              <td>{{ u.active ? '启用' : '停用' }}</td>
            </tr>
          </tbody>
        </table>
      </div></Panel
    ></TaskState
  >
</template>
