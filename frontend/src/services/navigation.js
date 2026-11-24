import { state } from './state.js';
let router;
let pendingDetailEntry;
export function setRouter(value) {
  router = value;
  router.afterEach((to, from, failure) => {
    if (failure) return;
    if (to.name !== 'detail') pendingDetailEntry = undefined;
    else if (from.name !== 'detail' || from.params.id !== to.params.id)
      pendingDetailEntry = to.params.id;
  });
}
export function takeDetailEntry(id) {
  if (pendingDetailEntry !== id) return false;
  pendingDetailEntry = undefined;
  return true;
}
export function destination(name, id) {
  if (name === 'detail') return { name, params: { id } };
  if (name === 'template-editor') return { name, params: id ? { code: id } : {} };
  if (name === 'trends') return { name, query: id ? { record: id } : {} };
  if (name === 'records' || name === 'pending')
    return {
      name,
      query:
        id === 'attention'
          ? { attention: 'true' }
          : id?.startsWith('status:')
            ? { status: id.slice(7) }
            : {},
    };
  return { name };
}
export async function navigate(name, id) {
  const target = destination(name, id);
  if (router.resolve(target).fullPath === router.currentRoute.value.fullPath) state.viewRevision++;
  else await router.push(target);
}
