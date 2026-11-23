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
  function evidenceVideo(r) {
    return `<details class="record-form-video"><summary>查看原视频</summary>
      <video controls playsinline preload="metadata" src="/api/records/${encodeURIComponent(r.id)}/video"></video></details>`;
  }
  function positionEvidenceVideo(timestamp) {
    const video = modal.querySelector('.record-form-video video');
    if (!video) return;
    if (video.readyState) video.currentTime = timestamp;
    else video.addEventListener('loadedmetadata', () => { video.currentTime = timestamp; }, { once: true });
  }
  function instrumentFields(r) {
    return (
      `<label><input type="checkbox" name="clean" ${r.checks.clean ? 'checked' : ''}>已确认清洁</label>
       <label><input type="checkbox" name="level" ${r.checks.level ? 'checked' : ''}>已确认水平调节</label>` +
      field(
        '内部校正是否通过',
        `<select name="internal">${['是', '否', 'NA', '未确认'].map((v) => `<option ${r.checks.internal === v ? 'selected' : ''}>${v}</option>`).join('')}</select>`
      )
    );
  }
  async function saveInstrument(r, fd, notes = r.notes) {
    await api(`/records/${r.id}/notes`, 'PUT', {
      notes,
      clean: fd.has('clean'),
      level: fd.has('level'),
      internal: fd.get('internal'),
    });
    await navigate('detail', r.id);
    toast(r.status === 'pending' ? '修改已保存，仍在待复核列表中' : '核对结果已保存');
  }
  function showFailure(title, reasons, r, { edit = false, identityReview = false } = {}) {
    const instrument = edit && (!r.checks.clean || !r.checks.level || !['是', 'NA'].includes(r.checks.internal));
    const actions = [];
    if (identityReview) actions.push(['identity', '核对视频身份']);
    if (r?.can_review_range) actions.push(['range-review', '补核量程切换']);
    if (edit && (!r.captured_at || r.date_confirmed === false)) actions.push(['shooting-date', '核对拍摄日期']);
    if (edit && r.status === 'failed') actions.push(['roi', '核对显示区域']);
    const readings = edit ? (r.reading_statuses || []).filter((row) => row.state === 'attention') : [];
    const moreReasons = reasons.slice(4);
    const reasonItems = (items) => items.map((reason) => `<li>${esc(reason)}</li>`).join('');
    root.insertAdjacentHTML(
      'beforeend',
      `<dialog class="record-failure-dialog" role="alertdialog" aria-labelledby="record-failure-title" aria-describedby="record-failure-reasons">
        <form method="dialog"><button type="submit" class="dialog-close" aria-label="关闭弹窗">×</button></form>
        <h2 id="record-failure-title" tabindex="-1" autofocus>${esc(title)}</h2>
        <ul id="record-failure-reasons">${reasonItems(reasons.slice(0, 4))}</ul>
        ${moreReasons.length ? `<details class="failure-extra-reasons"><summary>查看其余 ${moreReasons.length} 项原因</summary><ul>${reasonItems(moreReasons)}</ul></details>` : ''}
        ${instrument ? `<form id="failure-instrument">
          <h3>核对仪器状态</h3>
          <details><summary>查看原视频</summary><video controls playsinline preload="none" src="/api/records/${encodeURIComponent(r.id)}/video"></video></details>
          ${instrumentFields(r)}
          <div class="login-error" role="alert"></div>
          <button class="primary" type="submit">确认仪器状态</button>
        </form>` : ''}
        ${actions.length ? `<div class="actions">
          ${actions.map(([action, label]) => `<button type="button" data-failure-action="${action}">${label}</button>`).join('')}
        </div>` : ''}
        ${readings.length ? `<details class="failure-readings"><summary>待核对称量 ${readings.length} 项</summary><div class="actions">
          ${readings.map(({ rule_index, repeat }) => `<button type="button" data-failure-reading="${rule_index}" data-repeat="${repeat}">${esc(r.balance.rules[rule_index].nominal)} g 第${repeat}次</button>`).join('')}
        </div></details>` : ''}
        ${instrument || actions.length || readings.length ? '' : '<form method="dialog" class="dialog-footer"><button type="submit">关闭</button></form>'}
      </dialog>`
    );
    const dialog = root.querySelector('.record-failure-dialog');
    dialog.addEventListener('close', () => {
      dialog.querySelector('video')?.pause();
      dialog.remove();
    }, { once: true });
    dialog.querySelector('#failure-instrument')?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const button = event.submitter;
      const error = dialog.querySelector('.login-error');
      button.disabled = true;
      error.textContent = '';
      try {
        await saveInstrument(r, new FormData(event.target));
      } catch (e) {
        error.textContent = e.message;
      } finally {
        button.disabled = false;
      }
    });
    dialog.addEventListener('click', (event) => {
      const button = event.target.closest('[data-failure-action], [data-failure-reading]');
      if (!button) return;
      if (button.dataset.failureAction) {
        const action = root.querySelector(`[data-action="${button.dataset.failureAction}"]`);
        if (!action) return;
        dialog.close();
        action.click();
        return;
      }
      const i = Number(button.dataset.failureReading);
      const j = Number(button.dataset.repeat);
      const reading = r.readings.find((row) => row.rule_index === i && row.repeat === j);
      const candidates = availableReadingEvidence(r, i, j);
      dialog.close();
      if (!candidates.length) {
        root.querySelector('[data-action="evidence"]')?.click();
        return;
      }
      if (reading) $('#video').currentTime = reading.timestamp;
      readingDialog(r, i, j, reading);
    });
    dialog.showModal();
  }
  function showRecordFailure(r, permissions) {
    const issues = r.assessment_issues || [];
    const failingTasks = [
      ['编号识别', r.identity_ocr],
      ['语音识别', r.speech],
      ['稳定取点复查', r.stability_review],
    ].filter(([, task]) => task?.status === 'failed');
    const taskReasons = failingTasks.map(([label, task]) => task.message || label + '失败');
    if (r.status === 'failed') {
      showFailure('视频分析失败', [...new Set([r.stage || '未能完成视频分析', ...taskReasons])], r, permissions);
    } else if (
      r.conclusion === '身份不一致' ||
      (['confirming', 'returned', 'pending', 'reviewed'].includes(r.status) &&
        ['过程无效', '天平异常'].includes(r.conclusion))
    ) {
      const reasons = [...new Set([...issues, ...(r.ocr_warnings || []), ...taskReasons])];
      showFailure(
        '校验未通过 · ' + r.conclusion,
        reasons.length ? reasons : [r.conclusion],
        r,
        permissions
      );
    } else if (taskReasons.length) {
      showFailure('视频识别异常', taskReasons, r, permissions);
    }
  }
  function showUnavailableRecord(error) {
    root.innerHTML = panel(
      '视频核验结果',
      `<div class="panel-body" role="alert">${esc(error.message)}</div><div class="panel-body"><button data-back-records>返回校验记录</button></div>`
    );
    on('[data-back-records]', 'click', () => navigate('records'));
    if (error.status === 409) showFailure('视频核验失败', [error.message]);
  }
  async function detailView() {
    clearInterval(timer);
    const id = selected;
    let r;
    try {
      r = await api('/records/' + id);
    } catch (error) {
      if (route !== 'detail' || selected !== id) return;
      if (error.status !== 409) throw error;
      showUnavailableRecord(error);
      return;
    }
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
            if (error.status === 404) showUnavailableRecord(error);
            else toast(error.message);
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
    on('[data-action="evidence"]', 'click', () => {
      formModal(
        '定位原视频称量证据',
        evidenceVideo(r) +
          '<button type="button" id="use-reading-evidence-time">采用当前画面时间</button>' +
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
      );
      positionEvidenceVideo($('#video').currentTime);
      on('#use-reading-evidence-time', 'click', () => {
        const video = modal.querySelector('.record-form-video video');
        video.pause();
        const time = modal.querySelector('[name="timestamp"]');
        time.value = (Math.min(Math.floor(video.currentTime * 10), Math.floor(Number(time.max) * 10)) / 10).toFixed(1);
      });
    });
    on('[data-action="notes"]', 'click', () =>
      formModal(
        '核对仪器状态',
        instrumentFields(r) +
          field('备注', `<textarea name="notes">${esc(r.notes)}</textarea>`),
        (fd) => saveInstrument(r, fd, fd.get('notes'))
      )
    );
    on('[data-action="retry-video"]', 'click', async () => {
      await api(`/records/${r.id}/analyze`, 'POST', { roi: r.roi, retry: true });
      await navigate('detail', r.id);
    });
    on('[data-action="range-review"]', 'click', () => {
      const start = $('#video').currentTime;
      $('#video').pause();
      formModal(
        '补核量程切换',
        `<div class="video-stage"><video id="range-review-video" src="/api/records/${encodeURIComponent(r.id)}/video" controls playsinline preload="metadata" style="height:min(32vh, 280px)"></video></div>` +
          '<p>找到能证实量程切换的画面，记录视频时间和看到的依据。</p>' +
          field('证据时间 秒', `<input name="timestamp" type="number" min="0" max="${r.duration}" step="0.1" required>`) +
          '<button type="button" id="use-range-review-time">采用当前画面时间</button>' +
          field('切换依据', '<textarea name="reason" minlength="3" maxlength="500" required></textarea>'),
        async (fd) => {
          await api(`/records/${r.id}/range-review`, 'POST', {
            timestamp: Number(fd.get('timestamp')),
            reason: fd.get('reason'),
            review_token: r.review_token,
          });
          await navigate('detail', r.id);
          toast('量程补核已保存');
        },
        '确认量程切换'
      );
      const video = modal.querySelector('#range-review-video');
      const time = modal.querySelector('[name="timestamp"]');
      video.addEventListener('loadedmetadata', () => { video.currentTime = start; }, { once: true });
      modal.addEventListener('close', () => video.pause(), { once: true });
      on('#use-range-review-time', 'click', () => {
        video.pause();
        time.value = Math.min(Math.floor(video.currentTime * 10), Math.ceil(r.duration * 10) - 1) / 10;
      });
      time.addEventListener('change', () => {
        if (time.validity.valid && time.value !== '') video.currentTime = Number(time.value);
      });
    });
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
    showRecordFailure(r, { edit, identityReview });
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
  function availableReadingEvidence(r, i, j) {
    return r.candidates.filter(
      (c) =>
        !r.readings.some((y) => y.candidate_id === c.id && !(y.rule_index === i && y.repeat === j))
    );
  }
  function readingDialog(r, i, j, x) {
    const available = availableReadingEvidence(r, i, j);
    formModal(
      `${esc(r.balance.rules[i].nominal)}g · 第${j}次称量`,
      evidenceVideo(r) + field(
        '选择视频证据',
        `<select name="candidate_id" required><option value="">请选择证据</option>${available.map((c) => `<option value="${c.id}" ${x?.candidate_id === c.id ? 'selected' : ''}>${c.timestamp.toFixed(1)}秒 · ${esc(c.value ? c.value + c.unit : c.source)}</option>`).join('')}</select>`
      ) +
        `<div class="grid2">${field('当前确认示值', `<input name="value" value="${esc(x?.value || '')}" required inputmode="decimal">`)}${field('实际显示单位', `<select name="unit"><option ${x?.unit === 'g' ? 'selected' : ''}>g</option><option ${x?.unit === 'mg' ? 'selected' : ''}>mg</option></select>`)}</div><label><input type="checkbox" name="evidence_confirmed" required>已播放视频，确认本次称量存在且示值稳定</label><label><input type="checkbox" name="instrument_stability_confirmed" required>已确认${r.balance.stability_indicator === 'unit_visible' ? '屏幕显示重量单位' : '左上方圆圈消失'}，且读数保持稳定至少2秒</label>` +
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
        await api(`/records/${r.id}/reading`, 'PUT', b);
        await navigate('detail', r.id);
      }
    );
    positionEvidenceVideo(x?.timestamp ?? $('#video').currentTime);
    on('select[name="candidate_id"]', 'change', (e) => {
      let c = r.candidates.find((c) => c.id === e.target.value);
      if (c) {
        $('#video').currentTime = c.timestamp;
        positionEvidenceVideo(c.timestamp);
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
