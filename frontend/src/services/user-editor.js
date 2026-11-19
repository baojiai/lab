import { roles as roleLabels } from './state.js';
export function userEditor(user, ui) {
  const { formModal, field, esc, api, navigate } = ui;
  formModal(
    user ? '编辑人员' : '新增人员',
    field(
      '人员编号',
      `<input name="code" value="${esc(user?.code || '')}" ${user ? 'readonly' : ''} pattern="[A-Za-z0-9_-]{2,30}" required>`
    ) +
      field('姓名', `<input name="name" value="${esc(user?.name || '')}" required>`) +
      field(
        '角色',
        `<select name="role">${Object.entries(roleLabels)
          .map(
            ([value, label]) =>
              `<option value="${value}" ${user?.role === value ? 'selected' : ''}>${label}</option>`
          )
          .join('')}</select>`
      ) +
      field(
        user ? '设置密码' : '初始密码 至少10位',
        `<input name="password" type="password" minlength="10" ${user ? '' : 'required'} autocomplete="new-password">`
      ) +
      `<label><input name="active" type="checkbox" ${!user || user.active ? 'checked' : ''}>启用账号</label>`,
    async (fd) => {
      const body = Object.fromEntries(fd);
      body.active = fd.has('active');
      if (!body.password) delete body.password;
      if (!body.active && !confirm('确认停用该人员？')) throw Error('已取消停用');
      if (user) await api('/users/' + encodeURIComponent(user.code), 'PATCH', body);
      else await api('/users', 'POST', body);
      await navigate('people');
    }
  );
}
