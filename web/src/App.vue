<template>
  <n-config-provider :theme="isDark ? darkTheme : null">
    <n-layout has-sider class="min-h-screen">
      <n-layout-sider
        bordered
        :width="220"
        content-style="padding: 16px 12px; display: flex; flex-direction: column; justify-content: space-between;"
      >
        <div>
          <div class="px-3 pb-4 mb-2 border-b border-slate-200/60">
            <div class="text-lg font-bold tracking-tight flex items-center gap-2">
              <span class="inline-block w-2.5 h-2.5 rounded-full bg-emerald-500"></span>
              EvalGate
            </div>
            <div class="text-xs text-slate-400 mt-0.5">AI Quality Gate Platform v0.1</div>
          </div>
          <n-menu v-model:value="activeTab" :options="menuOptions" />
        </div>
        <div class="px-3 pt-4 border-t border-slate-200/60 flex items-center justify-between text-xs text-slate-400">
          <span>暗色主题</span>
          <n-switch v-model:value="isDark" size="small" />
        </div>
      </n-layout-sider>

      <n-layout-content content-style="padding: 24px;" :class="isDark ? 'bg-zinc-950' : 'bg-slate-50'">
        <div class="max-w-6xl mx-auto space-y-5">
          <!-- Error Banner -->
          <n-alert v-if="errorMsg" type="error" closable @close="errorMsg = ''">
            {{ errorMsg }}
          </n-alert>

          <!-- Dashboard View -->
          <template v-if="activeTab === 'dashboard'">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 class="text-xl font-bold">质量门禁总览</h1>
                <p class="text-xs text-slate-500 mt-0.5">统一管理 AI Agent 评测基线、发布红线与回归趋势</p>
              </div>
              <div class="flex flex-wrap gap-2">
                <n-button type="primary" :loading="running" @click="runDemo('examples.demo_agent:handle_v1')">
                  运行健康基线 v1
                </n-button>
                <n-button type="warning" secondary :loading="running" @click="runDemo('examples.demo_agent:handle_v2_regressed')">
                  运行退化版本 v2（触发门禁阻断）
                </n-button>
              </div>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <n-card size="small">
                <n-statistic label="纳管评测套件" :value="dashboard?.suite_count ?? 0" />
              </n-card>
              <n-card size="small">
                <n-statistic label="近期运行次数" :value="dashboard?.recent_run_count ?? 0" />
              </n-card>
              <n-card size="small">
                <n-statistic label="门禁放行率" :value="`${((dashboard?.gate_pass_rate ?? 0) * 100).toFixed(1)}%`" />
              </n-card>
              <n-card size="small">
                <n-statistic label="平均 P95 延迟" :value="`${dashboard?.avg_p95_latency_ms ?? 0} ms`" />
              </n-card>
            </div>

            <n-card title="近期评测通过率与 P95 延迟趋势" size="small">
              <div ref="chartRef" class="w-full h-72"></div>
            </n-card>

            <n-card title="最近运行记录" size="small">
              <n-data-table :columns="runColumns" :data="runs.slice(0, 8)" :bordered="false" size="small" />
            </n-card>
          </template>

          <!-- Suites View -->
          <template v-else-if="activeTab === 'suites'">
            <div class="flex items-center justify-between">
              <div>
                <h1 class="text-xl font-bold">评测集与门禁配置</h1>
                <p class="text-xs text-slate-500 mt-0.5">声明式 YAML 管理测试用例、断言规则与发布红线</p>
              </div>
              <div class="flex gap-2">
                <n-button secondary @click="saveCurrentSuite" :loading="saving">保存 YAML</n-button>
                <n-button type="primary" :loading="running" :disabled="!selectedSuite" @click="runSelectedSuite()">
                  执行当前套件
                </n-button>
              </div>
            </div>

            <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <n-card title="套件列表" size="small">
                <div class="space-y-2">
                  <div
                    v-for="s in suites"
                    :key="s.id"
                    @click="selectSuite(s)"
                    class="p-3 rounded-lg border cursor-pointer transition"
                    :class="
                      selectedSuite?.id === s.id
                        ? 'border-emerald-500 bg-emerald-500/10'
                        : 'border-slate-200/60 hover:border-slate-400'
                    "
                  >
                    <div class="font-semibold text-sm">{{ s.name }}</div>
                    <div class="text-xs text-slate-500 mt-1 flex items-center justify-between">
                      <span>{{ s.case_count }} 条用例</span>
                      <n-tag v-if="s.baseline_run_id" size="tiny" type="info">
                        基线 {{ s.baseline_run_id }}
                      </n-tag>
                    </div>
                  </div>
                </div>
              </n-card>

              <n-card title="YAML 配置编辑器" size="small" class="lg:col-span-2">
                <n-input
                  v-model:value="yamlDraft"
                  type="textarea"
                  :rows="22"
                  placeholder="粘贴或编辑 EvalGate YAML 评测套件..."
                  class="font-mono text-xs"
                />
              </n-card>
            </div>
          </template>

          <!-- Runs & Detail View -->
          <template v-else-if="activeTab === 'runs'">
            <div class="flex items-center justify-between">
              <div>
                <h1 class="text-xl font-bold">运行历史与基线回归 Diff</h1>
                <p class="text-xs text-slate-500 mt-0.5">查看门禁裁决、对比基线退化用例并导出单文件 HTML 报告</p>
              </div>
              <n-button secondary @click="refreshAll">刷新数据</n-button>
            </div>

            <n-card size="small">
              <n-data-table :columns="runColumns" :data="runs" :bordered="false" size="small" />
            </n-card>

            <n-card v-if="activeDetail" size="small" class="space-y-4">
              <template #header>
                <div class="flex flex-wrap items-center gap-3">
                  <span>运行详情 · <code>{{ activeDetail.report.run_id }}</code></span>
                  <n-tag :type="activeDetail.report.gate_passed ? 'success' : 'error'" size="small">
                    {{ activeDetail.report.gate_passed ? 'GATE PASSED' : 'GATE FAILED' }}
                  </n-tag>
                  <n-tag v-if="activeDetail.is_baseline" type="info" size="small">当前基线</n-tag>
                </div>
              </template>
              <template #header-extra>
                <div class="flex gap-2">
                  <n-button
                    v-if="!activeDetail.is_baseline"
                    size="small"
                    secondary
                    type="info"
                    @click="markBaseline(activeDetail.report.run_id)"
                  >
                    设为套件基线
                  </n-button>
                  <n-button
                    size="small"
                    tag="a"
                    :href="`/api/v1/runs/${activeDetail.report.run_id}/export.html`"
                    target="_blank"
                  >
                    导出 HTML 报告
                  </n-button>
                </div>
              </template>

              <!-- Baseline Regression Diff -->
              <n-alert
                v-if="activeDetail.report.baseline_diff"
                :type="activeDetail.report.baseline_diff.regressed_cases.length ? 'error' : 'success'"
                class="mb-4"
              >
                对比基线 <strong>{{ activeDetail.report.baseline_diff.baseline_run_id }}</strong>：
                通过率变化 <strong>{{ (activeDetail.report.baseline_diff.pass_rate_delta * 100).toFixed(1) }}%</strong>，
                P95 延迟变化 <strong>{{ activeDetail.report.baseline_diff.p95_latency_delta_ms.toFixed(0) }}ms</strong>，
                退化用例：<strong>{{ activeDetail.report.baseline_diff.regressed_cases.join(', ') || '无' }}</strong>，
                修复用例：<strong>{{ activeDetail.report.baseline_diff.fixed_cases.join(', ') || '无' }}</strong>
              </n-alert>

              <!-- Gate Checks -->
              <div class="mb-4">
                <div class="text-sm font-semibold mb-2">质量门禁判定明细</div>
                <div class="grid grid-cols-1 md:grid-cols-2 gap-2">
                  <div
                    v-for="chk in activeDetail.report.gate_checks"
                    :key="chk.rule"
                    class="p-2.5 rounded border text-xs flex items-center justify-between"
                    :class="chk.passed ? 'border-emerald-500/40 bg-emerald-500/5' : 'border-red-500/50 bg-red-500/10'"
                  >
                    <div>
                      <div class="font-semibold">{{ chk.rule }}</div>
                      <div class="text-slate-500">{{ chk.detail }}</div>
                    </div>
                    <div class="text-right">
                      <n-tag :type="chk.passed ? 'success' : 'error'" size="tiny">
                        {{ chk.passed ? 'PASS' : 'FAIL' }}
                      </n-tag>
                      <div class="mt-1 font-mono">{{ chk.actual }} ({{ chk.threshold }})</div>
                    </div>
                  </div>
                </div>
              </div>

              <!-- Case Results -->
              <div class="text-sm font-semibold mb-2">逐条用例执行明细 ({{ activeDetail.report.total }})</div>
              <div class="space-y-2">
                <div
                  v-for="item in activeDetail.report.results"
                  :key="item.case_id"
                  class="p-3 rounded-lg border text-xs"
                  :class="item.passed ? 'border-slate-200/60' : 'border-red-500/50 bg-red-500/5'"
                >
                  <div class="flex items-center justify-between gap-2 mb-1">
                    <div class="flex items-center gap-2">
                      <n-tag :type="item.passed ? 'success' : 'error'" size="tiny">
                        {{ item.passed ? 'PASS' : 'FAIL' }}
                      </n-tag>
                      <span class="font-mono font-semibold">{{ item.case_id }}</span>
                      <n-tag size="tiny" :bordered="false">{{ item.category }}</n-tag>
                      <span class="font-medium">{{ item.name }}</span>
                    </div>
                    <span class="font-mono text-slate-500">{{ item.latency_ms.toFixed(0) }} ms</span>
                  </div>
                  <div class="text-slate-500">输入：{{ item.input }}</div>
                  <div class="mt-0.5">输出：{{ item.output }}</div>
                  <div v-if="item.tool_calls.length" class="mt-0.5 font-mono text-indigo-500">
                    Tool Calls: {{ JSON.stringify(item.tool_calls) }}
                  </div>
                  <div class="mt-1.5 space-y-0.5">
                    <div
                      v-for="(a, idx) in item.assertions"
                      :key="idx"
                      :class="a.passed ? 'text-emerald-600' : 'text-red-500 font-semibold'"
                    >
                      {{ a.passed ? '✓' : '✗' }} [{{ a.type }}] {{ a.message }}
                    </div>
                  </div>
                </div>
              </div>
            </n-card>
          </template>
        </div>
      </n-layout-content>
    </n-layout>
  </n-config-provider>
</template>

<script setup lang="ts">
import { h, nextTick, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import {
  darkTheme,
  NAlert,
  NButton,
  NCard,
  NConfigProvider,
  NDataTable,
  NInput,
  NLayout,
  NLayoutContent,
  NLayoutSider,
  NMenu,
  NStatistic,
  NSwitch,
  NTag,
  type DataTableColumns,
} from 'naive-ui'
import { api, type DashboardSummary, type RunReport, type RunSummary, type SuiteItem } from './api'

const isDark = ref(false)
const activeTab = ref<'dashboard' | 'suites' | 'runs'>('dashboard')
const errorMsg = ref('')
const running = ref(false)
const saving = ref(false)

const dashboard = ref<DashboardSummary | null>(null)
const suites = ref<SuiteItem[]>([])
const selectedSuite = ref<SuiteItem | null>(null)
const yamlDraft = ref('')
const runs = ref<RunSummary[]>([])
const activeDetail = ref<{ suite_id: string; is_baseline: boolean; report: RunReport } | null>(null)

const chartRef = ref<HTMLDivElement | null>(null)
let chartInstance: echarts.ECharts | null = null

const menuOptions = [
  { label: '质量大盘', key: 'dashboard' },
  { label: '评测集与门禁', key: 'suites' },
  { label: '运行与基线 Diff', key: 'runs' },
]

const runColumns: DataTableColumns<RunSummary> = [
  {
    title: 'Run ID',
    key: 'run_id',
    width: 110,
    render: (row) => h('span', { class: 'font-mono text-xs' }, row.run_id),
  },
  { title: '评测套件', key: 'suite_name', ellipsis: { tooltip: true } },
  {
    title: '门禁结论',
    key: 'gate_passed',
    width: 110,
    render: (row) =>
      h(
        NTag,
        { type: row.gate_passed ? 'success' : 'error', size: 'small' },
        { default: () => (row.gate_passed ? 'PASS' : 'FAIL') },
      ),
  },
  {
    title: '通过率',
    key: 'pass_rate',
    width: 110,
    render: (row) => `${(row.pass_rate * 100).toFixed(1)}% (${row.passed}/${row.total})`,
  },
  {
    title: 'P95 延迟',
    key: 'p95_latency_ms',
    width: 95,
    render: (row) => `${row.p95_latency_ms.toFixed(0)} ms`,
  },
  {
    title: '基线',
    key: 'is_baseline',
    width: 80,
    render: (row) => (row.is_baseline ? h(NTag, { type: 'info', size: 'tiny' }, { default: () => '基线' }) : '-'),
  },
  {
    title: '操作',
    key: 'actions',
    width: 110,
    render: (row) =>
      h(
        NButton,
        { size: 'tiny', secondary: true, onClick: () => openRunDetail(row.run_id) },
        { default: () => '查看详情' },
      ),
  },
]

function renderChart() {
  if (!chartRef.value || !dashboard.value) return
  if (!chartInstance) {
    chartInstance = echarts.init(chartRef.value)
  }
  const trend = dashboard.value.trend
  chartInstance.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['通过率 (%)', 'P95 延迟 (ms)'] },
    grid: { left: 45, right: 50, top: 36, bottom: 28 },
    xAxis: { type: 'category', data: trend.map((t) => `${t.run_id}\n${t.created_at}`) },
    yAxis: [
      { type: 'value', name: '%', min: 0, max: 100 },
      { type: 'value', name: 'ms' },
    ],
    series: [
      {
        name: '通过率 (%)',
        type: 'line',
        smooth: true,
        data: trend.map((t) => t.pass_rate),
        itemStyle: { color: '#10b981' },
      },
      {
        name: 'P95 延迟 (ms)',
        type: 'bar',
        yAxisIndex: 1,
        barMaxWidth: 26,
        data: trend.map((t) => t.p95_latency_ms),
        itemStyle: { color: '#6366f1', opacity: 0.45 },
      },
    ],
  })
}

async function refreshAll() {
  try {
    errorMsg.value = ''
    const [d, s, r] = await Promise.all([api.getDashboard(), api.listSuites(), api.listRuns()])
    dashboard.value = d
    suites.value = s
    runs.value = r
    if (!selectedSuite.value && s.length > 0) {
      selectSuite(s[0])
    }
    await nextTick()
    if (activeTab.value === 'dashboard') {
      renderChart()
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  }
}

function selectSuite(s: SuiteItem) {
  selectedSuite.value = s
  yamlDraft.value = s.yaml_content
}

async function saveCurrentSuite() {
  try {
    saving.value = true
    errorMsg.value = ''
    const saved = await api.saveSuite(yamlDraft.value, selectedSuite.value?.id)
    await refreshAll()
    selectSuite(saved)
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  } finally {
    saving.value = false
  }
}

async function runDemo(entrypoint: string) {
  if (!suites.value.length) return
  try {
    running.value = true
    errorMsg.value = ''
    const res = await api.triggerRun(suites.value[0].id, entrypoint)
    await refreshAll()
    await openRunDetail(res.report.run_id)
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  } finally {
    running.value = false
  }
}

async function runSelectedSuite() {
  if (!selectedSuite.value) return
  try {
    running.value = true
    errorMsg.value = ''
    const res = await api.triggerRun(selectedSuite.value.id)
    await refreshAll()
    await openRunDetail(res.report.run_id)
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  } finally {
    running.value = false
  }
}

async function openRunDetail(runId: string) {
  try {
    activeDetail.value = await api.getRun(runId)
    activeTab.value = 'runs'
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  }
}

async function markBaseline(runId: string) {
  try {
    await api.setBaseline(runId)
    await refreshAll()
    await openRunDetail(runId)
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  }
}

watch(activeTab, async (tab) => {
  if (tab === 'dashboard') {
    await nextTick()
    chartInstance?.dispose()
    chartInstance = null
    renderChart()
  }
})

onMounted(refreshAll)
</script>
