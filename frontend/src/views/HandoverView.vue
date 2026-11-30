<template>
  <section class="page" data-module="handover_form">
    <header class="page-head">
      <div>
        <h2>送检受理单</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="lookup-form" type="button" @click="toggleLookup">
          按交接编号回查
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出受理单清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <form v-if="showLookup" class="filter-bar" data-testid="lookup-bar" @submit.prevent="runLookup">
      <label class="filter-item">
        <span>交接编号</span>
        <input v-model="lookupNo" data-testid="lookup-input" placeholder="如 H-20261129-01" />
      </label>
      <button class="btn primary" data-testid="lookup-submit" type="submit">回查受理结果</button>
    </form>

    <div class="handover-grid">
      <form class="handover-card" data-testid="handover-create" @submit.prevent="submit">
        <h3>批量送检</h3>
        <p class="hint">
          箱单只接收同一项目且已完成取样登记的土样；不同项目的同编号土样会被隔开。
        </p>
        <label class="create-field">
          <span>交接编号</span>
          <input v-model="draft.交接编号" data-testid="create-交接编号" placeholder="H-20261129-01" required />
        </label>
        <label class="create-field">
          <span>所属项目</span>
          <input v-model="draft.所属项目" data-testid="create-所属项目" list="handover-project-options" placeholder="选择或填写项目" required />
          <datalist id="handover-project-options">
            <option v-for="project in projectOptions" :key="project" :value="project" />
          </datalist>
        </label>
        <label class="create-field">
          <span>送检人</span>
          <input v-model="draft.送检人" data-testid="create-送检人" />
        </label>
        <label class="create-field">
          <span>送检日期</span>
          <input v-model="draft.送检日期" data-testid="create-送检日期" type="date" />
        </label>
        <label class="create-field">
          <span>样品编号（多支用逗号或换行分隔）</span>
          <textarea v-model="draft.样品编号" data-testid="create-样品编号" rows="3" placeholder="A, B, C" required />
        </label>
        <label class="create-field">
          <span>备注说明</span>
          <input v-model="draft.备注说明" data-testid="create-备注说明" />
        </label>
        <div class="page-actions">
          <button class="btn primary" data-testid="submit-handover" type="submit" :disabled="busy">
            {{ submitting ? '提交中…' : '提交送检' }}
          </button>
        </div>
        <p v-if="formMessage" class="hint" data-testid="handover-message">{{ formMessage }}</p>
      </form>

      <article v-if="activeForm" class="handover-card" data-testid="handover-detail">
        <h3>受理单 {{ activeForm.交接编号 }}（{{ activeForm.status }}）</h3>
        <dl class="dag-detail">
          <div><dt>所属项目</dt><dd>{{ activeForm.所属项目 }}</dd></div>
          <div><dt>送检人 / 日期</dt><dd>{{ activeForm.送检人 || '—' }} / {{ activeForm.送检日期 || '—' }}</dd></div>
          <div><dt>本次收样范围</dt><dd>{{ activeForm.本次收样范围.join('、') || '无' }}</dd></div>
          <div><dt>已受理样品</dt><dd>{{ (activeForm.已受理样品 || []).join('、') || '未签收' }}</dd></div>
          <div><dt>受理人 / 日期</dt><dd>{{ activeForm.受理人 || '—' }} / {{ activeForm.受理日期 || '—' }}</dd></div>
          <div><dt>待下次交接</dt><dd>{{ activeForm.待下次交接.join('、') || '无' }}</dd></div>
        </dl>
        <p class="hint">{{ activeForm.受理结果 }}</p>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr><th>样品编号</th><th>所属项目</th><th>状态</th><th>可接收</th><th>所在受理单</th><th>说明</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in activeForm.样品明细" :key="`${item.样品编号}-${item.所属项目}`">
              <td>{{ item.样品编号 }}</td>
              <td>{{ item.所属项目 }}</td>
              <td>{{ item.状态 }}</td>
              <td>{{ item.可接收 }}</td>
              <td>{{ item.所在受理单 || '—' }}</td>
              <td>{{ item.说明 }}</td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-actions">
          <button
            class="btn primary"
            data-testid="accept-handover"
            type="button"
            :disabled="busy || activeForm.status !== '待受理'"
            @click="acceptForm(activeForm)"
          >
            {{ activeForm.status === '已受理' ? '已签收' : '试验室受理签收' }}
          </button>
          <button
            class="btn ghost"
            data-testid="withdraw-handover"
            type="button"
            :disabled="busy || activeForm.status !== '待受理'"
            @click="withdrawForm(activeForm)"
          >
            撤回受理单
          </button>
        </div>
      </article>
    </div>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in rows"
          :key="String(row.id)"
          :data-testid="`row-${row.id}`"
          :data-status="String(row.status)"
          class="clickable"
          @click="selectForm(row)"
        >
          <td v-for="column in meta.fields" :key="column">{{ formatCell(row, column) }}</td>
          <td>{{ row.status }}</td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 1" class="empty-state">
            暂无送检受理单，先在左侧登记一张箱单
          </td>
        </tr>
      </tbody>
    </table></div>

    <footer class="page-foot">
      <span>共 {{ total }} 张受理单</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  asHandover,
  downloadEntries,
  listEntries,
  lookupHandover,
  moduleMeta,
  runAction,
  submitHandover,
} from '@/api/backend-service'
import type { EntryRow, HandoverForm } from '@/data/types'

const meta = moduleMeta('handover_form')
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const formMessage = ref('')
const activeForm = ref<HandoverForm | null>(null)
const projectOptions = ref<string[]>([])
const showLookup = ref(false)
const lookupNo = ref('')
const submitting = ref(false)
const busy = computed(() => submitting.value)

const draft = ref<Record<string, string>>({
  交接编号: '',
  所属项目: '',
  送检人: '',
  送检日期: '',
  样品编号: '',
  备注说明: '',
})

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === '已受理').length },
  { label: meta.metrics[2], value: rows.value.filter((row) => row.status === '待受理').length },
])

function formatCell(row: EntryRow, column: string): string {
  const value = row[column]
  if (Array.isArray(value)) return value.join('、')
  return value === undefined || value === null || value === '' ? '—' : String(value)
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key)
    rows.value = payload.items
    total.value = payload.total
    if (activeForm.value) {
      const fresh = payload.items.find((row) => row.id === activeForm.value?.id)
      if (fresh) activeForm.value = asHandover(fresh)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受理单读取失败'
  }
}

async function loadProjects() {
  try {
    const payload = await listEntries('project_register')
    projectOptions.value = payload.items
      .map((row) => String(row['项目编号'] ?? ''))
      .filter(Boolean)
  } catch {
    projectOptions.value = []
  }
}

function selectForm(row: EntryRow) {
  activeForm.value = asHandover(row)
  formMessage.value = ''
}

function toggleLookup() {
  showLookup.value = !showLookup.value
}

async function runLookup() {
  errorMessage.value = ''
  if (!lookupNo.value.trim()) {
    errorMessage.value = '请填写交接编号'
    return
  }
  try {
    const result = await lookupHandover(lookupNo.value.trim())
    if (!result.ok || !result.entry) {
      activeForm.value = null
      throw new Error(result.message)
    }
    activeForm.value = asHandover(result.entry)
    formMessage.value = result.message
    draft.value.交接编号 = lookupNo.value.trim()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回查失败'
  }
}

function draftValues(): Record<string, string> {
  return { ...draft.value }
}

async function submit() {
  submitting.value = true
  errorMessage.value = ''
  formMessage.value = ''
  try {
    const result = await submitHandover(draftValues())
    if (!result.ok) throw new Error(result.message)
    activeForm.value = asHandover(result.entry)
    formMessage.value = result.message
    draft.value.样品编号 = ''
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '送检提交失败'
  } finally {
    submitting.value = false
  }
}

async function acceptForm(form: HandoverForm) {
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await runAction(meta.key, form.id, '受理签收', { 受理人: '试验室' })
    if (!result.ok) throw new Error(result.message)
    activeForm.value = asHandover(result.entry)
    formMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '签收失败'
  } finally {
    submitting.value = false
  }
}

async function withdrawForm(form: HandoverForm) {
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await runAction(meta.key, form.id, '撤回受理单')
    if (!result.ok) throw new Error(result.message)
    activeForm.value = asHandover(result.entry)
    formMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '撤回失败'
  } finally {
    submitting.value = false
  }
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

onMounted(async () => {
  await Promise.all([reload(), loadProjects()])
})
</script>
