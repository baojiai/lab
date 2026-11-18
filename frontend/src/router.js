import { createRouter, createWebHashHistory } from 'vue-router';
import { state, initialize, toast } from './services/state.js';
import { setRouter } from './services/navigation.js';
const business = ['operator', 'reviewer'];
const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/record=:id', redirect: (to) => ({ name: 'detail', params: { id: to.params.id } }) },
    { path: '/', redirect: '/dashboard' },
    {
      path: '/login',
      name: 'login',
      component: () => import('./views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('./views/RegisterView.vue'),
      meta: { public: true },
    },
    { path: '/dashboard', name: 'dashboard', component: () => import('./views/DashboardView.vue') },
    {
      path: '/records',
      name: 'records',
      component: () => import('./views/RecordsView.vue'),
      meta: { roles: business },
    },
    {
      path: '/pending',
      name: 'pending',
      component: () => import('./views/RecordsView.vue'),
      meta: { roles: ['reviewer'] },
    },
    {
      path: '/records/:id',
      name: 'detail',
      component: () => import('./views/DetailView.vue'),
      meta: { roles: business },
    },
    {
      path: '/upload',
      name: 'upload',
      component: () => import('./views/UploadView.vue'),
      meta: { roles: ['operator'] },
    },
    {
      path: '/trends',
      name: 'trends',
      component: () => import('./views/TrendsView.vue'),
      meta: { roles: business },
    },
    {
      path: '/reports',
      name: 'reports',
      component: () => import('./views/ReportsView.vue'),
      meta: { roles: ['reviewer'] },
    },
    {
      path: '/settings',
      name: 'settings',
      component: () => import('./views/SettingsView.vue'),
      meta: { roles: ['reviewer'] },
    },
    {
      path: '/template-editor/:code?',
      name: 'template-editor',
      component: () => import('./views/TemplateEditorView.vue'),
      meta: { roles: ['reviewer'] },
    },
    {
      path: '/people',
      name: 'people',
      component: () => import('./views/PeopleView.vue'),
      meta: { roles: ['admin'] },
    },
    {
      path: '/permissions',
      name: 'permissions',
      component: () => import('./views/PermissionsView.vue'),
      meta: { roles: ['admin'] },
    },
    {
      path: '/audit',
      name: 'audit',
      component: () => import('./views/AuditView.vue'),
      meta: { roles: ['admin', 'reviewer'] },
    },
    { path: '/forbidden', name: 'forbidden', component: () => import('./views/ForbiddenView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
});
router.beforeEach(async (to) => {
  await initialize();
  if (!state.user && !to.meta.public) return { name: 'login', query: { redirect: to.fullPath } };
  if (state.user && to.meta.public) return { name: 'dashboard' };
  if (to.meta.roles && !to.meta.roles.includes(state.user?.role)) {
    toast('当前账号无权访问该页面');
    return { name: 'forbidden' };
  }
});
setRouter(router);
export default router;
