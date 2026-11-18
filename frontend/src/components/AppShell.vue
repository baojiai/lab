<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { state, roles, clearSession, toast } from '../services/state.js';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import { formModal, field } from '../services/forms.js';
const route = useRoute();
const main = ref(null);
watch(
  () => route.fullPath,
  async () => {
    await nextTick();
    main.value?.scrollTo({ top: 0, left: 0 });
  }
);
const names = {
  dashboard: '工作台',
  upload: '视频校验',
  records: '校验记录',
  pending: '待复核',
  trends: '趋势分析',
  reports: '报告导出',
  settings: '基础资料',
  audit: '操作记录',
  people: '人员管理',
  permissions: '角色与权限',
  detail: '记录详情',
  'template-editor': '报告模板',
  forbidden: '访问受限',
};
const entries = computed(() =>
  state.user.role === 'admin'
    ? ['dashboard', 'people', 'permissions', 'audit']
    : [
        ...(state.user.role === 'reviewer' ? ['settings'] : []),
        'dashboard',
        ...(state.user.role === 'operator' ? ['upload'] : []),
        'records',
        ...(state.user.role === 'reviewer' ? ['pending'] : []),
        'trends',
        ...(state.user.role === 'reviewer' ? ['reports', 'audit'] : []),
      ]
);
const title = (name) =>
  state.user.role === 'admin'
    ? { dashboard: '系统工作台', audit: '操作日志' }[name] || names[name]
    : names[name];
const paths = {
  dashboard: 'M3 11 12 3l9 8M5 10v11h5v-7h4v7h5V10',
  records: 'M6 3h12v18H6zM9 7h6M9 11h6M9 15h4',
  upload: 'M3 6h13v12H3zM16 10l5-3v10l-5-3',
  settings: 'M4 5h16v14H4zM8 9h8M8 13h5',
  pending: 'M8 3h8v4H8zM6 5H4v16h16V5h-2M8 13l3 3 5-6',
  trends: 'M3 20h18M5 16l5-6 4 3 6-9',
  reports: 'M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h6',
  audit: 'M8 3h12v18H8M4 7h8M4 12h8M4 17h8',
  people:
    'M16 21v-3a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v3M9 10a4 4 0 1 0 0-8 4 4 0 0 0 0 8M17 3a4 4 0 0 1 0 8M22 21v-3a4 4 0 0 0-3-4',
  permissions: 'M12 2l9 4v6c0 5-9 10-9 10S3 17 3 12V6zM8 12l3 3 5-6',
};
function password() {
  formModal(
    '修改登录密码',
    field(
      '当前密码',
      '<input name="old" type="password" autocomplete="current-password" required>'
    ) +
      field(
        '新密码 至少10位',
        '<input name="new" type="password" autocomplete="new-password" minlength="10" required>'
      ),
    async (fd) => {
      await api('/password', 'POST', Object.fromEntries(fd));
      clearSession();
      await navigate('login');
      toast('密码已修改，请重新登录');
    }
  );
}
async function logout() {
  try {
    await api('/logout', 'POST');
    clearSession();
    await navigate('login');
  } catch (e) {
    if (e.status === 401) {
      clearSession();
      await navigate('login');
    } else toast(e.message);
  }
}
</script>
<template>
  <div class="shell">
    <aside class="sidebar" id="main-sidebar">
      <div class="brand"><strong>天平校验系统</strong></div>
      <nav class="nav" id="main-navigation" aria-label="主导航">
        <button
          v-for="name in entries"
          :key="name"
          :data-route="name"
          :aria-label="title(name)"
          :aria-current="
            route.name === name || (name === 'records' && route.name === 'detail')
              ? 'page'
              : 'false'
          "
          :class="{
            active: route.name === name || (name === 'records' && route.name === 'detail'),
          }"
          @click="navigate(name)"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="paths[name]" /></svg
          ><span class="nav-text">{{ title(name) }}</span>
        </button>
      </nav>
    </aside>
    <main ref="main" class="main">
      <header class="topbar">
        <div class="breadcrumb">
          {{ state.user.role === 'admin' ? '系统管理' : '校验管理'
          }}<span class="breadcrumb-divider">/</span><strong>{{ title(route.name) }}</strong>
        </div>
        <div class="user">
          <span
            >{{ state.user.name }}<small> / {{ roles[state.user.role] }}</small></span
          ><button id="password" @click="password">修改密码</button
          ><button id="logout" @click="logout">退出</button>
        </div>
      </header>
      <div class="content"><slot /></div>
    </main>
  </div>
</template>
