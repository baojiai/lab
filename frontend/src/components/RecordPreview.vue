<script setup>
import { computed } from 'vue';
import StatusTag from './StatusTag.vue';
import { minuteTime } from '../../record-time.js';
import { navigate } from '../services/navigation.js';
import { recordConclusion } from '../services/state.js';
const props = defineProps({ record: Object });
const count = computed(() => props.record.readings.filter((r) => r.confirmed).length),
  total = computed(() => props.record.balance.rules.reduce((n, r) => n + (r.repeats || 3), 0));
</script>
<template>
  <div v-if="record">
    <div class="preview-heading">
      <div class="preview-title">
        <h2>{{ record.balance.code }}</h2>
        <StatusTag :value="record.status" />
      </div>
      <p class="preview-times">
        <span>校验时间：{{ minuteTime(record.calibration_time) }}</span
        ><span>上传时间：{{ minuteTime(record.imported_at) }}</span>
      </p>
    </div>
    <div class="panel-body">
      <dl class="record-facts">
        <dt>记录编号</dt>
        <dd>{{ record.record_no || '临时视频' }}</dd>
        <dt>检验人员</dt>
        <dd>{{ record.operator_name }} / {{ record.operator_current_code || record.operator }}</dd>
        <dt>天平唯一号</dt>
        <dd>{{ record.balance.unique }}</dd>
        <dt>称量确认</dt>
        <dd>{{ count }} / {{ total }}</dd>
        <dt>当前结论</dt>
        <dd><StatusTag :value="recordConclusion(record)" /></dd>
      </dl>
      <div v-if="recordConclusion(record) !== '待判定' && record.assessment_issues?.length" class="preview-issues">
        <strong>当前需关注</strong>
        <ul>
          <li v-for="issue in record.assessment_issues.slice(0, 4)" :key="issue">{{ issue }}</li>
        </ul>
      </div>
      <div class="preview-checks">
        <div>
          <span>天平清洁</span><strong>{{ record.checks?.clean ? '已确认' : '待确认' }}</strong>
        </div>
        <div>
          <span>水平调节</span><strong>{{ record.checks?.level ? '已确认' : '待确认' }}</strong>
        </div>
        <div>
          <span>内部校正</span
          ><strong>{{
            record.checks?.internal === '是'
              ? '已通过'
              : record.checks?.internal === 'NA'
                ? '不适用'
                : '待确认'
          }}</strong>
        </div>
      </div>
      <button class="primary preview-open" @click="navigate('detail', record.id)">
        打开记录核对
      </button>
    </div>
  </div>
</template>
