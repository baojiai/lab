<script setup>
import StatusTag from './StatusTag.vue';
import { minuteTime } from '../../record-time.js';
import { navigate } from '../services/navigation.js';
import { recordConclusion } from '../services/state.js';
defineProps({ rows: { type: Array, default: () => [] }, selected: String, selectable: Boolean });
defineEmits(['select']);
const parts = (t) => minuteTime(t).split(' '),
  total = (r) => r.balance.rules.reduce((n, rule) => n + (rule.repeats || 3), 0);
</script>
<template>
  <div class="table-wrap records-table-wrap">
    <table class="records-table" role="table">
      <thead role="rowgroup">
        <tr role="row">
          <th scope="col" role="columnheader">记录编号</th>
          <th scope="col" role="columnheader">天平编号</th>
          <th scope="col" role="columnheader">上传时间</th>
          <th scope="col" role="columnheader">校验时间</th>
          <th scope="col" role="columnheader">检验人员</th>
          <th scope="col" role="columnheader">称量确认</th>
          <th scope="col" role="columnheader">初步结论</th>
          <th scope="col" role="columnheader">处理状态</th>
          <th scope="col" role="columnheader" aria-label="操作" />
        </tr>
      </thead>
      <tbody role="rowgroup">
        <tr v-for="r in rows" :key="r.id" role="row" :class="{ 'selected-record': selected === r.id }">
          <td role="cell" data-label="记录编号">
            <button class="record-link" :data-open="r.id" @click="navigate('detail', r.id)">
              {{ r.record_no || '临时视频' }}
            </button>
          </td>
          <td role="cell" data-label="天平编号">
            <button
              v-if="selectable"
              class="record-selector"
              :data-preview="r.id"
              @click="$emit('select', r.id)"
            >
              {{ r.balance.code }}
            </button>
            <strong :class="{ 'record-balance-mobile': selectable }">{{ r.balance.code }}</strong>
          </td>
          <td role="cell" data-label="上传时间">
            <span>{{ parts(r.imported_at)[0] }}</span><small
              v-if="parts(r.imported_at)[1]"
              class="cell-secondary"
              >{{ parts(r.imported_at)[1] }}</small
            >
          </td>
          <td role="cell" data-label="校验时间">
            <span>{{ parts(r.calibration_time)[0] }}</span><small
              v-if="parts(r.calibration_time)[1]"
              class="cell-secondary"
              >{{ parts(r.calibration_time)[1] }}</small
            >
          </td>
          <td role="cell" data-label="检验人员">
            {{ r.operator_name
            }}<small class="cell-secondary">{{ r.operator_current_code || r.operator }}</small>
          </td>
          <td role="cell" data-label="称量确认">{{ r.readings.filter((x) => x.confirmed).length }} / {{ total(r) }} 次</td>
          <td role="cell" data-label="初步结论"><StatusTag :value="recordConclusion(r)" /></td>
          <td role="cell" data-label="处理状态"><StatusTag :value="r.status" /></td>
          <td role="cell" class="record-row-action"><button :data-open="r.id" @click="navigate('detail', r.id)">核对</button></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
