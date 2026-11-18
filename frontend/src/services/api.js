export async function api(path, method = 'GET', body, options = {}) {
  const init = { method, credentials: 'same-origin', ...options };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { 'Content-Type': 'application/json', ...init.headers };
  }
  const response = await fetch('/api' + path, init);
  if (!response.ok) {
    const data = await response.json().catch(() => ({ detail: '请求失败，请检查服务连接' }));
    const error = new Error(typeof data.detail === 'string' ? data.detail : '请检查填写内容');
    error.status = response.status;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}
export async function download(path) {
  const response = await fetch('/api' + path, { credentials: 'same-origin' });
  if (!response.ok) {
    const data = await response.json().catch(() => ({ detail: '报告下载失败' }));
    throw Error(data.detail);
  }
  const disposition = response.headers.get('content-disposition') || '';
  const filename = disposition.includes("filename*=utf-8''")
    ? decodeURIComponent(disposition.split("filename*=utf-8''")[1].split(';')[0])
    : disposition.match(/filename="?([^";]+)"?/)?.[1] || '校验报告.pdf';
  const url = URL.createObjectURL(await response.blob()),
    anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
