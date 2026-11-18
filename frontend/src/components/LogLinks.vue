<script setup>
import { navigate } from '../services/navigation.js';
defineProps({ row: Object });
</script>
<template>
  <div class="log-object-links">
    <template v-if="row.report_no"
      ><a :href="'/api/report-files/' + encodeURIComponent(row.report_file)">{{ row.report_no }}</a
      ><span>{{ row.report_kind }}</span></template
    >
    <details v-if="row.record_links?.length > 5">
      <summary>关联记录 {{ row.record_links.length }} 条</summary>
      <a
        v-for="r in row.record_links"
        :key="r.id"
        :href="'#/records/' + encodeURIComponent(r.id)"
        @click.prevent="navigate('detail', r.id)"
        >{{ r.number }}</a
      >
    </details>
    <template v-else
      ><a
        v-for="r in row.record_links"
        :key="r.id"
        :href="'#/records/' + encodeURIComponent(r.id)"
        :data-record-link="r.id"
        >{{ r.number }}</a
      ></template
    ><span v-if="!row.report_no && !row.record_links?.length">—</span>
  </div>
</template>
