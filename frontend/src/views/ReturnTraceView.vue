<template>
  <section class="page" data-module="return-trace">
    <header class="page-head">
      <div>
        <h2>归还链路查询</h2>
        <p class="page-desc">
          按归还号、借展档案或藏品编号调阅馆外交还签章与库房收件回执；
          两份回执的录入先后与现场签收顺序分别列示，责任接续一律以实际签收时点为准。
        </p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>归还号 / 借展档案 / 藏品编号 / 签章编号</span>
        <input v-model="keyword" data-testid="trace-keyword" placeholder="例如 HH-2026-003 或 ARTI-0002" />
      </label>
      <button class="btn primary" data-testid="trace-query" type="submit">查询</button>
      <button class="btn ghost" type="button" @click="resetKeyword">重置条件</button>
    </form>

    <p v-if="state === 'loading'" role="status">正在调阅归还交接凭据…</p>
    <p v-else-if="state === 'error'" role="alert" class="error-text">
      归还链路读取失败。 <button class="btn" @click="reload">重试</button>
    </p>

    <template v-else>
      <p class="status-legend">
        <span class="legend-item">匹配归还链路：{{ payload?.total ?? 0 }} 笔</span>
      </p>

      <article v-for="trace in payload?.traces ?? []" :key="trace.loan.id" class="trace-card">
        <header class="trace-head">
          <div>
            <h3>借展档案 #{{ trace.loan.id }} · {{ trace.loan.藏品编号 }}（{{ trace.loan.借用单位 }}）</h3>
            <p class="page-desc">{{ trace.loan.借展项目 }} · 归还号 {{ trace.loan.归还号 || '未编号' }}</p>
          </div>
          <span class="trace-status" :data-abnormal="trace.loan.status.includes('异常')">
            {{ trace.loan.status }} / {{ trace.loan.归还状态 }}
          </span>
        </header>

        <div v-if="trace.artifact" class="stat-row">
          <article class="stat-card">
            <span class="stat-label">文物登记当前责任人</span>
            <strong class="stat-value trace-value">{{ trace.artifact.当前责任人 }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">再借资格</span>
            <strong class="stat-value" :data-blocked="trace.artifact.再借资格 !== '可再借'">
              {{ trace.artifact.再借资格 }}
            </strong>
          </article>
        </div>
        <p v-if="trace.artifact" class="evidence-line">责任凭据：{{ trace.artifact.责任凭据 }}</p>

        <p class="evidence-line">
          凭据时序（按实际签收时点）：{{ trace.loan.凭据时序 || '—' }}
        </p>
        <p v-if="trace.order_conflict" class="conflict-line" data-testid="order-conflict">
          ⚠ 录入顺序 {{ trace.entry_order.join(' → ') }} 与现场签收顺序
          {{ trace.event_order.join(' → ') }} 不一致，已按实际签收时点接续责任
        </p>
        <p v-else class="evidence-line">到达顺序与现场顺序一致：{{ trace.event_order.join(' → ') }}</p>

        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr>
              <th>归还号</th><th>凭据类型</th><th>签章编号（原签章）</th>
              <th>实际签收人</th><th>实际签收时点</th><th>录入序号</th>
              <th>开箱异常</th><th>异常经办人</th><th>回执状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="receipt in trace.receipts" :key="String(receipt.id)" :data-status="String(receipt.status)">
              <td>{{ receipt.归还号 }}</td>
              <td>{{ receipt.凭据类型 }}</td>
              <td>{{ receipt.签章编号 }}</td>
              <td>{{ receipt.实际签收人 }}</td>
              <td>{{ receipt.实际签收时点 }}</td>
              <td>{{ receipt.录入序号 }}</td>
              <td>{{ receipt.开箱异常 || '无' }}</td>
              <td>{{ receipt.异常经办人 || '—' }}</td>
              <td>{{ receipt.status }}</td>
            </tr>
          </tbody>
        </table></div>
      </article>

      <p v-if="state === 'ready' && (payload?.traces.length ?? 0) === 0" class="empty-state">
        未匹配到归还交接凭据，可换归还号或藏品编号再查
      </p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchJson } from '@/api/client'

type Receipt = {
  id: number
  归还号: string
  凭据类型: string
  实际签收人: string
  实际签收时点: string
  录入序号: number
  签章编号: string
  开箱异常: string
  异常经办人: string
  status: string
  abnormal: boolean
}

type Trace = {
  loan: { id: number; 藏品编号: string; 借用单位: string; 借展项目: string; status: string; 归还状态: string; 归还号: string; 凭据时序: string }
  artifact: { 当前责任人: string; 再借资格: string; 责任凭据: string } | null
  receipts: Receipt[]
  entry_order: string[]
  event_order: string[]
  order_conflict: boolean
}

type TracePayload = { keyword: string; total: number; traces: Trace[] }

const keyword = ref('')
const payload = ref<TracePayload | null>(null)
const state = ref<'loading' | 'ready' | 'error'>('loading')

function resetKeyword() {
  keyword.value = ''
  void reload()
}

async function reload() {
  state.value = 'loading'
  try {
    const query = keyword.value.trim() ? `?keyword=${encodeURIComponent(keyword.value.trim())}` : ''
    payload.value = await fetchJson<TracePayload>(`/api/cross/return-trace${query}`)
    state.value = 'ready'
  } catch {
    state.value = 'error'
  }
}

onMounted(reload)
</script>

<style scoped>
.trace-card {
  border: 1px solid var(--border-color, #d8dee9);
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 20px;
  background: #fff;
}
.trace-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.trace-status {
  white-space: nowrap;
  padding: 4px 10px;
  border-radius: 999px;
  background: #eef2ff;
  color: #3730a3;
  font-size: 13px;
}
.trace-status[data-abnormal='true'] {
  background: #fef2f2;
  color: #b91c1c;
}
.trace-value {
  font-size: 15px;
}
.evidence-line {
  margin: 8px 0;
  color: #334155;
  font-size: 14px;
}
.conflict-line {
  margin: 8px 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: #fffbeb;
  color: #b45309;
  font-size: 14px;
}
.stat-value[data-blocked='true'] {
  color: #b91c1c;
}
.auto-hint {
  color: #94a3b8;
  font-style: normal;
  font-size: 12px;
}
</style>
