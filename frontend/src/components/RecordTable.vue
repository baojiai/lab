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
  <div class="table-wrap">
    <table class="records-table">
      <thead>
        <tr>
          <th>记录编号</th>
          <th>天平编号 / 唯一号</th>
          <th>校验时间</th>
          <th>上传时间</th>
          <th>检验人员</th>
          <th>称量确认</th>
          <th>初步结论</th>
          <th>处理状态</th>
          <th />
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id" :class="{ 'selected-record': selected === r.id }">
          <td>
            <button class="record-link" :data-open="r.id" @click="navigate('detail', r.id)">
              {{ r.record_no || '临时视频' }}
            </button>
          </td>
          <td>
            <button
              v-if="selectable"
              class="record-selector"
              :data-preview="r.id"
              @click="$emit('select', r.id)"
            >
              {{ r.balance.code }}</button><strong v-else>{{ r.balance.code }}</strong
            ><small class="cell-secondary mono">{{ r.balance.unique }}</small>
          </td>
          <td>
            <span>{{ parts(r.calibration_time)[0] }}</span><small
              v-if="parts(r.calibration_time)[1]"
              class="cell-secondary"
              >{{ parts(r.calibration_time)[1] }}</small
            >
          </td>
          <td>
            <span>{{ parts(r.imported_at)[0] }}</span><small
              v-if="parts(r.imported_at)[1]"
              class="cell-secondary"
              >{{ parts(r.imported_at)[1] }}</small
            >
          </td>
          <td>
            {{ r.operator_name
            }}<small class="cell-secondary">{{ r.operator_current_code || r.operator }}</small>
          </td>
          <td>{{ r.readings.filter((x) => x.confirmed).length }} / {{ total(r) }} 次</td>
          <td><StatusTag :value="recordConclusion(r)" /></td>
          <td><StatusTag :value="r.status" /></td>
          <td><button :data-open="r.id" @click="navigate('detail', r.id)">核对</button></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
