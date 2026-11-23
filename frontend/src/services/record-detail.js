import { workbench, bindWorkbench } from '../../reference-workbench.js';
import { identityPanel, instrumentChecksPanel, bindIdentityOcr } from '../../identity-status.js';
import { speechPanel, bindSpeech } from '../../speech.js';
import { verificationPanel } from '../../verification.js';
import { openRoiDialog } from '../../roi.js';
import { minuteTime } from '../../record-time.js';
import { statuses } from '../services/state.js';
export function mountRecordDetail(root, id, ui) {
  let active = true,
    route = 'detail',
    selected = id,
    timer;
  const { api, download, on, esc, date, panel, head, field, formModal, btn, toast } = ui,
    me = ui.user,
    modal = document.getElementById('modal');
  const $ = (selector) =>
    selector === '#content'
      ? root
      : root.querySelector(selector) || document.querySelector(selector);
  const navigate = (...args) => active && ui.navigate(...args);
  const tag = (s) =>
    '<span class="tag ' +
    (['pending', 'confirming', 'returned', 'analyzing'].includes(s)
      ? 'amber'
      : ['过程无效', '天平异常', '身份不一致', 'failed'].includes(s)
        ? 'red'
        : s === 'reviewed'
          ? ''
          : 'gray') +
    '">' +
    esc(statuses[s] || s) +
    '</span>';
  function roiDialog(r) {
    openRoiDialog(r, { $, modal, api, navigate, on, esc });
  }
  async function detailView() {
    clearInterval(timer);
    const id = selected;
    const r = await api('/records/' + id);
    if (route !== 'detail' || selected !== id) return;
    const active =
      r.identity_ocr?.status === 'running'
        ? r.identity_ocr
        : r.status === 'analyzing'
          ? r
          : r.speech?.status === 'running'
            ? r.speech
            : r.stability_review?.status === 'running'
              ? r.stability_review
              : null;
    if (active) {
      $('#content').innerHTML =
        head('正在识别视频', '') +
        panel(
          '处理进度',
          `<div class="panel-body"><p>${esc(active.message || active.stage)}</p><progress value="${active.progress || 0}" max="100"></progress> ${active.progress || 0}%</div>`
        );
      timer = setTimeout(
        () =>
          detailView().catch((error) => {
            if (!root.isConnected || route !== 'detail' || selected !== id) return;
            if (error.status === 409 || error.status === 404) {
              root.innerHTML = panel(
                '视频核验结果',
                `<div class="panel-body" role="alert">${esc(error.message)}</div><div class="panel-body"><button data-back-records>返回校验记录</button></div>`
              );
              on('[data-back-records]', 'click', () => navigate('records'));
            } else {
              toast(error.message);
            }
          }),
        2500
      );
      return;
    }
    const edit =
      me.role === 'operator' &&
      (r.operator === me.code || (me.previous_codes || []).includes(r.operator)) &&
      ['confirming', 'returned', 'failed', 'pending', 'identity_pending'].includes(r.status);
    const identityReview =
      me.role === 'reviewer' &&
      r.identity_review_required &&
      ['confirming', 'returned', 'failed', 'identity_pending'].includes(r.status);
    $('#content').innerHTML =
      head(
        r.balance.code + ' 校验核对',
        `<span class="record-number">${r.record_no ? '记录编号：' + esc(r.record_no) : '临时视频 · 待核对编号'}</span><span class="record-dates"><span>拍摄日期：${esc(r.shooting_date_evidence?.date || '待核对')}${r.shooting_date_evidence?.source === 'speech' ? '（视频口述）' : ''} ${edit ? btn('核对拍摄日期', 'shooting-date') : ''}</span><span>校验时间：${esc(minuteTime(r.calibration_time))}</span><span>上传时间：${esc(minuteTime(r.imported_at))}</span></span><span class="record-owner">${esc(r.operator_name)} ${esc(r.operator_current_code || r.operator)} · ${esc(r.balance.unique)}</span>`,
        `<div>${tag(r.status)} ${tag(r.conclusion)}</div>`
      ) +
      workbench(r, edit, {
        panel,
        esc,
        tag,
        btn,
        date,
        identityPanel,
        instrumentChecksPanel,
        speechPanel,
        verificationPanel,
        role: me.role,
        identityReview,
      });
    bindWorkbench(r, { on, navigate });
    on('[data-action="auto-verify"]', 'click', async () => {
      await api(`/records/${r.id}/auto-verify`, 'POST');
      await navigate('detail', r.id);
    });
    on('[data-action="stability-review"]', 'click', async () => {
      await api(`/records/${r.id}/stability-review`, 'POST');
      await navigate('detail', r.id);
    });
    const seek = (t) => {
      $('#video').currentTime = t;
      $('#video').scrollIntoView({ behavior: 'smooth', block: 'center' });
    };
    document.querySelectorAll('[data-ri]').forEach(
      (el) =>
        (el.onclick = () => {
          let x = r.readings.find(
            (x) => x.rule_index === +el.dataset.ri && x.repeat === +el.dataset.repeat
          );
          if (x) seek(x.timestamp);
          if (edit) readingDialog(r, +el.dataset.ri, +el.dataset.repeat, x);
        })
    );
    on('[data-action="roi"]', 'click', () => roiDialog(r));
    on('[data-action="trend"]', 'click', () => navigate('trends', r.id));
    on('[data-action="pdf"]', 'click', () => download('/reports?kind=daily&record_id=' + r.id));
    on('[data-action="identity"]', 'click', () =>
      formModal(
        '依据原视频核对编号',
        field(
          '视频中的人员编号',
          `<input name="person" value="${esc(r.detected_operator || r.identity_confirmation?.person || '')}" required>`
        ) +
          field(
            '视频中的天平编号',
            `<input name="balance" value="${esc(r.detected_balance || r.balance.code)}" required>`
          ) +
          field(
            '前半段卡片证据时间',
            `<input name="timestamp" type="number" step="0.1" min="0" max="${r.duration / 2 - 0.1}" value="${Math.min($('#video').currentTime, r.duration / 2 - 0.1).toFixed(1)}" required>`
          ) +
          field(
            '核对依据 / 修改原因',
            '<textarea name="reason" minlength="3" placeholder="已查看卡片，编号清晰可见…" required></textarea>'
          ),
        async (fd) => {
          let b = Object.fromEntries(fd);
          b.timestamp = +b.timestamp;
          const result = await api(`/records/${r.id}/identity`, 'POST', b);
          if (result.rejected) {
            await navigate('records');
            toast(result.message);
          } else {
            await navigate('detail', r.id);
          }
        }
      )
    );
    on('[data-action="evidence"]', 'click', () =>
      formModal(
        '定位原视频称量证据',
        '' +
          field(
            '证据时间',
            `<input name="timestamp" type="number" min="0" max="${r.duration - 0.1}" step="0.1" value="${$('#video').currentTime.toFixed(1)}" required>`
          ) +
          field(
            '定位原因',
            '<textarea name="reason" minlength="3" required placeholder="例如：OCR漏读，第2次称量稳定画面"></textarea>'
          ),
        async (fd) => {
          const b = Object.fromEntries(fd);
          b.timestamp = +b.timestamp;
          await api(`/records/${r.id}/evidence`, 'POST', b);
          await navigate('detail', r.id);
          toast('证据已保存，请点击相应称量格确认示值');
        }
      )
    );
    on('[data-action="notes"]', 'click', () =>
      formModal(
        '核对仪器状态',
        '' +
          `<label><input type="checkbox" name="clean" ${r.checks.clean ? 'checked' : ''}>已确认清洁</label><label><input type="checkbox" name="level" ${r.checks.level ? 'checked' : ''}>已确认水平调节</label>` +
          field(
            '内部校正是否通过',
            `<select name="internal">${['是', '否', 'NA', '未确认'].map((v) => `<option ${r.checks.internal === v ? 'selected' : ''}>${v}</option>`).join('')}</select>`
          ) +
          (r.balance.dual && r.readings.length
            ? `<label><input type="checkbox" name="range_confirmed" ${r.readings.every((x) => x.range_confirmed) ? 'checked' : ''}>已核对表内所有称量的量程操作</label>`
            : '') +
          field('备注', `<textarea name="notes">${esc(r.notes)}</textarea>`),
        async (fd) => {
          await api(`/records/${r.id}/notes`, 'PUT', {
            notes: fd.get('notes'),
            clean: fd.has('clean'),
            level: fd.has('level'),
            internal: fd.get('internal'),
            range_confirmed: fd.has('range_confirmed') ? true : null,
          });
          await navigate('detail', r.id);
          toast(r.status === 'pending' ? '修改已保存，仍在待复核列表中' : '核对结果已保存');
        }
      )
    );
    on('[data-action="submit"]', 'click', async () => {
      if (
        !confirm(
          `当前结论：${r.conclusion}。${r.assessment_issues?.length ? '\n当前需关注：\n' + r.assessment_issues.map((x) => '• ' + x).join('\n') : ''}\n提交后、复核确认前仍可修改本人记录。确认按此结论提交？`
        )
      )
        return;
      await api(`/records/${r.id}/submit`, 'POST');
      await navigate('detail', r.id);
    });
    for (const act of ['review', 'return'])
      on(`[data-action="${act}"]`, 'click', () =>
        formModal(
          act === 'review' ? '复核确认并锁定' : '退回修改',
          `<div class="notice ${act === 'review' ? 'warn' : ''}">当前判定：${esc(r.conclusion)}。${act === 'review' ? '确认后记录将锁定，不能修改。' : '退回后由原检验人员修改并重新提交。'}</div>` +
            field('复核意见', '<textarea name="opinion" minlength="3" required></textarea>'),
          async (fd) => {
            await api(`/records/${r.id}/review`, 'POST', {
              action: act === 'review' ? 'confirm' : 'return',
              conclusion: r.conclusion,
              opinion: fd.get('opinion'),
              review_token: r.review_token,
            });
            await navigate('detail', r.id);
          },
          act === 'review' ? '确认并锁定' : '退回'
        )
      );
    bindIdentityOcr(r, { $, on, api, navigate });
    bindSpeech(r, edit, { $, on, download, formModal, field, api, navigate, esc });
    if (
      r.status === 'analyzing' ||
      r.speech?.status === 'running' ||
      r.identity_ocr?.status === 'running' ||
      r.stability_review?.status === 'running'
    )
      timer = setInterval(async () => {
        try {
          await detailView();
        } catch (e) {
          clearInterval(timer);
          toast(e.message);
        }
      }, 4000);
    else clearInterval(timer);
  }
  function readingDialog(r, i, j, x) {
    const available = r.candidates.filter(
      (c) =>
        !r.readings.some((y) => y.candidate_id === c.id && !(y.rule_index === i && y.repeat === j))
    );
    formModal(
      `${esc(r.balance.rules[i].nominal)}g · 第${j}次称量`,
      field(
        '选择视频证据',
        `<select name="candidate_id" required><option value="">请选择证据</option>${available.map((c) => `<option value="${c.id}" ${x?.candidate_id === c.id ? 'selected' : ''}>${c.timestamp.toFixed(1)}秒 · ${esc(c.value ? c.value + c.unit : c.source)}</option>`).join('')}</select>`
      ) +
        `<div class="grid2">${field('当前确认示值', `<input name="value" value="${esc(x?.value || '')}" required inputmode="decimal">`)}${field('实际显示单位', `<select name="unit"><option ${x?.unit === 'g' ? 'selected' : ''}>g</option><option ${x?.unit === 'mg' ? 'selected' : ''}>mg</option></select>`)}</div><label><input type="checkbox" name="evidence_confirmed" required>已播放视频，确认本次称量存在且示值稳定</label><label><input type="checkbox" name="instrument_stability_confirmed" required>已确认${r.balance.stability_indicator === 'unit_visible' ? '屏幕显示重量单位' : '左上方圆圈消失'}，且读数保持稳定至少2秒</label>${r.balance.dual ? `<label><input type="checkbox" name="range_confirmed" ${x?.range_confirmed ? 'checked' : ''}>已核对量程为 ${esc(r.balance.rules[i].range)}</label>` : ''}` +
        field(
          '确认依据 / 修改原因',
          '<textarea name="reason" minlength="3" required placeholder="描述视频中实际读数与核对依据"></textarea>'
        ),
      async (fd) => {
        let b = Object.fromEntries(fd);
        b.rule_index = i;
        b.repeat = j;
        b.evidence_confirmed = fd.has('evidence_confirmed');
        b.instrument_stability_confirmed = fd.has('instrument_stability_confirmed');
        b.range_confirmed = fd.has('range_confirmed');
        await api(`/records/${r.id}/reading`, 'PUT', b);
        await navigate('detail', r.id);
      }
    );
    on('select[name="candidate_id"]', 'change', (e) => {
      let c = r.candidates.find((c) => c.id === e.target.value);
      if (c) {
        $('#video').currentTime = c.timestamp;
        if (c.value) {
          $('input[name="value"]').value = c.value;
          $('select[name="unit"]').value = c.unit;
        }
      }
    });
  }

  const ready = detailView();
  return {
    ready,
    dispose() {
      active = false;
      route = 'disposed';
      clearInterval(timer);
      root.querySelector('video')?.pause();
    },
  };
}
