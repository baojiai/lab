import { reactive } from 'vue';
import { api } from './api.js';
export const state = reactive({
  user: null,
  balances: [],
  records: [],
  ready: false,
  bootError: '',
  viewRevision: 0,
  message: '',
});
let boot, toastTimer;
export function toast(message) {
  state.message = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (state.message = ''), 4500);
}
export async function initialize() {
  if (state.ready) return;
  if (!boot)
    boot = (async () => {
      try {
        state.user = await api('/me');
        state.bootError = '';
      } catch (e) {
        if (e.status !== 401) state.bootError = e.message;
        state.user = null;
      } finally {
        state.ready = true;
      }
    })();
  await boot;
}
export async function refreshBusiness() {
  if (!state.user || state.user.role === 'admin') {
    state.balances = [];
    state.records = [];
    return;
  }
  const user = state.user,
    [balances, records] = await Promise.all([api('/balances'), api('/records?summary=true')]);
  if (state.user !== user) return;
  state.balances = balances;
  state.records = records;
}
export function clearSession() {
  state.user = null;
  state.balances = [];
  state.records = [];
  state.message = '';
}
export const roles = { admin: '管理员', operator: '检验人员', reviewer: '复核人员' };
const recordAnalysisPending = (record) => record.status === 'analyzing' || record.analysis_pending;
export const recordConclusion = (record) => (recordAnalysisPending(record) ? '待判定' : record.conclusion);
export const recordNeedsAttention = (record) =>
  !recordAnalysisPending(record) && record.conclusion !== '校验有效';
export const statuses = {
  天平异常: '不合格',
  过程无效: '过程不合格',
  identity_pending: '待核对身份',
  confirming: '待确认',
  analyzing: '分析中',
  pending: '待复核',
  reviewed: '已复核',
  returned: '已退回',
  failed: '分析失败',
};
