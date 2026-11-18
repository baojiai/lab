<script setup>
import { useTask } from '../composables/useTask.js';
import { onMounted, ref } from 'vue';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import { roles } from '../services/state.js';
import { formModal, field, esc } from '../services/forms.js';
import { userEditor } from '../services/user-editor.js';
import PageHeading from '../components/PageHeading.vue';
import Panel from '../components/Panel.vue';
import TaskState from '../components/TaskState.vue';
import StatusTag from '../components/StatusTag.vue';
const users = ref([]);
const { loading, error, run } = useTask();
async function load() {
  await run(async (current) => {
    const result = await api('/users');
    if (current()) users.value = result;
  });
}
const edit = (user) => userEditor(user, { api, formModal, field, esc, navigate });
const sign = (user) =>
  formModal(
    '导入复核人员电子签名',
    field(
      'PNG / JPEG 不超过2MB',
      '<input type="file" name="file" accept="image/png,image/jpeg" required>'
    ),
    async (body) => {
      await api('/users/' + encodeURIComponent(user.code) + '/signature', 'POST', body);
      await load();
    }
  );
onMounted(load);
</script>
<template>
  <PageHeading title="人员管理"
    ><template #actions
      ><button id="admin-add-user" class="primary" @click="edit(null)">新增人员</button></template
    ></PageHeading
  ><Panel title="人员账号"
    ><TaskState
      :loading="loading"
      :error="error"
      :empty="!users.length"
      empty-text="暂无人员账号"
      @retry="load"
      ><div class="table-wrap">
        <table class="people-table">
          <thead>
            <tr>
              <th>人员编号</th>
              <th>姓名</th>
              <th>角色</th>
              <th>状态</th>
              <th>复核签名</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="u in users" :key="u.code">
              <td class="mono" data-label="人员编号">{{ u.code }}</td>
              <td data-label="姓名">{{ u.name }}</td>
              <td data-label="角色">{{ roles[u.role] }}</td>
              <td data-label="状态"><StatusTag :value="u.active ? '启用' : '停用'" /></td>
              <td data-label="复核签名">
                {{ u.role === 'reviewer' ? (u.has_signature ? '已绑定' : '未绑定') : '—' }}
              </td>
              <td class="people-actions">
                <div class="admin-row-actions">
                  <button :data-admin-user="u.code" @click="edit(u)">编辑人员</button
                  ><button v-if="u.role === 'reviewer'" :data-admin-sign="u.code" @click="sign(u)">
                    {{ u.has_signature ? '更换签名' : '导入签名' }}
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div></TaskState
    ></Panel
  >
</template>
