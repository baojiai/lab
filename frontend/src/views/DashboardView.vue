<script setup>
import { computed, onMounted, ref } from 'vue';
import { state, refreshBusiness, recordNeedsAttention } from '../services/state.js';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import PageHeading from '../components/PageHeading.vue';
import Panel from '../components/Panel.vue';
import TaskState from '../components/TaskState.vue';
import RecordTable from '../components/RecordTable.vue';
const loading = ref(true),
  error = ref(''),
  users = ref([]),
  logs = ref([]),
  admin = computed(() => state.user.role === 'admin');
async function load() {
  loading.value = true;
  error.value = '';
  try {
    if (admin.value) [users.value, logs.value] = await Promise.all([api('/users'), api('/audit')]);
    else await refreshBusiness();
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
const stats = computed(() =>
  admin.value
    ? [
        ['系统用户总数', users.value.length, 'people'],
        ['检验人员', users.value.filter((u) => u.role === 'operator').length, 'people'],
        ['复核人员', users.value.filter((u) => u.role === 'reviewer').length, 'people'],
        ['启用账号', users.value.filter((u) => u.active).length, 'people'],
      ]
    : state.user.role === 'operator'
      ? [
          [
            '待确认',
            state.records.filter((r) => r.status === 'confirming').length,
            'records',
            'status:confirming',
          ],
          [
            '已退回',
            state.records.filter((r) => r.status === 'returned').length,
            'records',
            'status:returned',
          ],
          [
            '已复核',
            state.records.filter((r) => r.status === 'reviewed').length,
            'records',
            'status:reviewed',
          ],
        ]
      : [
          ['待复核', state.records.filter((r) => r.status === 'pending').length, 'pending'],
          [
            '需关注',
            state.records.filter(recordNeedsAttention).length,
            'records',
            'attention',
          ],
          [
            '已复核',
            state.records.filter((r) => r.status === 'reviewed').length,
            'records',
            'status:reviewed',
          ],
        ]
);
onMounted(load);
</script>
<template>
  <PageHeading :title="admin ? '系统工作台' : '校验工作台'"
    ><template v-if="state.user.role === 'operator'" #actions
      ><button class="primary" @click="navigate('upload')">＋ 上传新视频</button></template
    ></PageHeading
  ><TaskState :loading="loading" :error="error" @retry="load"
    ><div class="cards workflow-stats" :class="{ 'admin-stats': admin }">
      <button
        v-for="[label, count, name, id] in stats"
        :key="label"
        class="stat"
        @click="navigate(name, id)"
      >
        <span>{{ label }}</span><strong class="num"
          >{{ count }}<small>{{ admin ? '人' : '条' }}</small></strong
        >
      </button>
    </div>
    <Panel v-if="admin" title="最近流程动态"
      ><template #actions><button @click="navigate('audit')">全部日志</button></template>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>流程动态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in logs.slice(0, 8)" :key="row.id">
              <td>{{ row.at?.slice(0, 19).replace('T', ' ') }}</td>
              <td>{{ row.summary }}</td>
            </tr>
            <tr v-if="!logs.length">
              <td colspan="2" class="empty">暂无流程记录</td>
            </tr>
          </tbody>
        </table>
      </div></Panel
    ><Panel v-else title="最近校验记录"
      ><template #actions><button @click="navigate('records')">全部记录 →</button></template
      ><RecordTable v-if="state.records.length" :rows="state.records.slice(0, 6)" /><TaskState
        v-else
        empty /></Panel
  ></TaskState>
</template>
