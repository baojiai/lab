import { api } from './api.js';
import { toast } from './state.js';
import { navigate } from './navigation.js';
import { installDialogChrome } from '../../dialog-chrome.js';
export const $ = (selector) => document.querySelector(selector);
export const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  );
export const date = (value) => esc(value?.slice(0, 19).replace('T', ' ') || '—');
export const panel = (title, body, right = '') =>
  `<section class="panel"><div class="panel-head"><h2>${title}</h2>${right}</div>${body}</section>`;
export const head = (title, sub = '', action = '') =>
  `<div class="page-head"><div><h1>${title}</h1>${sub ? `<div class="subtitle">${sub}</div>` : ''}</div>${action}</div>`;
export const btn = (label, action, cls = '') =>
  `<button class="${cls}" data-action="${action}">${label}</button>`;
export function on(selector, event, callback) {
  $(selector)?.addEventListener(event, async (e) => {
    try {
      await callback(e);
    } catch (error) {
      toast(error.message);
    }
  });
}
let fieldId = 0;
export function field(label, control) {
  const tag = control.match(/<(?:input|select|textarea)\b[^>]*>/);
  if (!tag) return `<div class="field"><label>${esc(label)}</label>${control}</div>`;
  const existing = tag[0].match(/\bid=["']([^"']+)["']/),
    id = existing ? existing[1] : 'field-' + ++fieldId;
  if (!existing) control = control.replace(tag[0], tag[0].replace(' ', ` id="${id}" `));
  return `<div class="field"><label for="${id}">${esc(label)}</label>${control}</div>`;
}
export function initializeDialogs() {
  const modal = $('#modal');
  installDialogChrome(modal);
  modal.addEventListener('close', () => modal.querySelectorAll('video').forEach((video) => video.pause()));
}
export function formModal(title, html, save, label = '保存') {
  const modal = $('#modal');
  modal.innerHTML = `<h2>${esc(title)}</h2><form id="modal-form">${html}<div id="modal-error" class="login-error" role="alert"></div><div class="dialog-footer"><button class="primary">${esc(label)}</button></div></form>`;
  modal.showModal();
  on('#modal-form', 'submit', async (e) => {
    e.preventDefault();
    const button = e.submitter;
    button.disabled = true;
    $('#modal-error').textContent = '';
    try {
      await save(new FormData(e.target));
      modal.close();
    } catch (error) {
      if ($('#modal-error')) $('#modal-error').textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}
export function formUi(extra = {}) {
  return {
    $,
    api,
    head,
    panel,
    esc,
    date,
    formModal,
    field,
    navigate,
    on,
    btn,
    modal: $('#modal'),
    toast,
    ...extra,
  };
}
