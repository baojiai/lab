import { state } from './state.js';
let router;
export function setRouter(value) {
  router = value;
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
