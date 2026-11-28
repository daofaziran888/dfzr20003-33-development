<template>
  <section class="catalogue-panel" data-testid="catalogue-panel">
    <header class="panel-head">
      <div>
        <h3>图录缺证办理</h3>
        <p class="panel-desc">
          缺证异常不再挡住编者：先把缺证图录送审，再按封样取用回执补证并交付印务。
        </p>
      </div>
      <label class="catalogue-select">
        <span>选择图录</span>
        <select v-model.number="selectedId" data-testid="catalogue-select" @change="reloadDetail">
          <option v-for="item in catalogues" :key="item.出版物ID" :value="item.出版物ID">
            {{ item.出版物名称 }}（缺证 {{ item.缺证数量 }}）
          </option>
        </select>
      </label>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="catalogue-error">{{ errorMessage }}</p>
    <p v-if="notice" class="notice-text" data-testid="catalogue-notice">{{ notice }}</p>

    <template v-if="current">
      <p class="catalogue-meta">
        <span>图录状态：<strong data-testid="catalogue-status">{{ current.图录状态 }}</strong></span>
        <span>出版日期：{{ current.出版日期 || '未登记' }}</span>
        <span v-if="current.缺证异常" class="danger-chip" data-testid="missing-alert">
          缺证异常：{{ current.缺证版面.join('、') }}
        </span>
        <span v-else class="ok-chip">证书齐全</span>
        <span v-if="current.是否需补印" class="danger-chip" data-testid="reprint-alert">仍需补印</span>
      </p>

      <div class="catalogue-actions">
        <button
          class="btn primary"
          type="button"
          data-testid="submit-catalogue-review"
          :disabled="busy || !current.缺证异常"
          @click="submitReview"
        >
          缺证图录送审
        </button>
        <span class="hint">缺证时也可先送审，不必等证书齐全。</span>
      </div>

      <div class="catalogue-columns">
        <div>
          <h4 class="block-title">图录版面</h4>
          <table class="data-table">
            <thead>
              <tr><th>版面号</th><th>作品</th><th>证书状态</th><th>认证标签</th><th>版面状态</th></tr>
            </thead>
            <tbody>
              <tr v-for="page in current.图录版面" :key="page.版面号" :data-testid="`page-${page.版面号}`">
                <td>{{ page.版面号 }}</td>
                <td>{{ page.作品名称 }}</td>
                <td>
                  <span :class="page.证书状态 === '已发证' ? 'ok-chip' : 'danger-chip'">
                    {{ page.证书状态 }}
                  </span>
                </td>
                <td>{{ page.认证标签 }}</td>
                <td>{{ page.版面状态 }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div>
          <h4 class="block-title">待办任务（{{ current.待办任务.length }}）</h4>
          <ul class="task-list" data-testid="catalogue-tasks">
            <li v-for="task in current.图录任务" :key="task.任务号" :data-testid="`task-${task.任务号}`">
              <div class="task-head">
                <strong>{{ task.类型 }}</strong>
                <span :class="task.状态 === '待办' ? 'danger-chip' : 'ok-chip'">{{ task.状态 }}</span>
              </div>
              <p class="task-desc">
                提交人：{{ task.提交人 }} · 版面：{{ task.关联版面.join('、') || '—' }}
                <span v-if="task.封样取用回执"> · 封样取用回执：{{ task.封样取用回执 }}</span>
              </p>
              <p class="task-desc">{{ task.说明 }}</p>
              <div v-if="task.状态 === '待办'" class="task-actions">
                <button
                  v-if="task.类型 === '县展印样请求'"
                  class="link"
                  type="button"
                  :data-testid="`sample-${task.任务号}`"
                  @click="fillSampleReceipt(task)"
                >
                  按两件作品登记印样回执
                </button>
                <button
                  v-if="task.类型 === '末件签发依据'"
                  class="link"
                  type="button"
                  :data-testid="`issue-${task.任务号}`"
                  @click="issueMissingCertificate(task)"
                >
                  依据封样取用回执签发认证
                </button>
                <button
                  v-if="task.类型 === '缺证图录送审'"
                  class="link"
                  type="button"
                  :data-testid="`review-task-${task.任务号}`"
                  @click="submitReview"
                >
                  重新送审
                </button>
              </div>
            </li>
            <li v-if="!current.图录任务.length" class="empty-state">暂无图录任务</li>
          </ul>
        </div>
      </div>

      <section class="receipt-block">
        <h4 class="block-title">补证后新增版面</h4>
        <p class="hint">
          新增页不属于任何已留档回执，必须另行登记回执核对。
        </p>
        <div class="receipt-form">
          <label class="receipt-page">
            版面号
            <input v-model="newPageNo" data-testid="new-page-no" placeholder="如 P4" />
          </label>
          <label class="receipt-page">
            认证
            <select v-model.number="newPageAuthId" data-testid="new-page-auth">
              <option :value="null">未指定</option>
              <option v-for="auth in authentications" :key="String(auth.id)" :value="Number(auth.id)">
                #{{ auth.id }} {{ auth['作品名称'] || auth['认证类型'] }}（{{ auth.status }}）
              </option>
            </select>
          </label>
          <button
            class="btn"
            type="button"
            data-testid="add-page"
            :disabled="busy || !newPageNo.trim()"
            @click="addPage"
          >
            新增版面
          </button>
        </div>
      </section>

      <section class="receipt-block">
        <h4 class="block-title">登记付印回执</h4>
        <p class="hint">
          回执只覆盖实际勾选的版面；未签发认证的版面只能以「待核」标签交付。
        </p>
        <div class="receipt-form">
          <label v-for="page in current.图录版面" :key="page.版面号" class="receipt-page">
            <input v-model="receiptPages" type="checkbox" :value="page.版面号" />
            <span>{{ page.版面号 }} · {{ page.作品名称 }}</span>
            <select v-model="receiptLabels[page.版面号]" :data-testid="`label-${page.版面号}`">
              <option value="待核">待核</option>
              <option value="已认证">已认证</option>
            </select>
          </label>
          <div class="receipt-submit">
            <select v-model="receiptPurpose" data-testid="receipt-purpose">
              <option value="付印">付印</option>
              <option value="印样">印样</option>
            </select>
            <button
              class="btn primary"
              type="button"
              data-testid="create-receipt"
              :disabled="busy || !receiptPages.length"
              @click="submitReceipt"
            >
              登记回执
            </button>
          </div>
        </div>
      </section>

      <section class="receipt-block">
        <h4 class="block-title">付印回执与印务核对</h4>
        <p v-if="!current.付印回执.length" class="empty-state">暂无付印回执</p>
        <article
          v-for="receipt in current.付印回执"
          :key="receipt.回执号"
          class="receipt-card"
          :data-testid="`receipt-${receipt.回执号}`"
        >
          <div class="task-head">
            <strong>{{ receipt.回执号 }}（{{ receipt.用途 }}）</strong>
            <span :class="receipt.版面情况 === '齐页' ? 'ok-chip' : 'danger-chip'">
              {{ receipt.版面情况 }}
            </span>
            <span v-if="receipt.最近核验 && receipt.最近核验.需补印" class="danger-chip">需补印</span>
          </div>
          <p class="task-desc">
            覆盖版面：{{ receipt.版面列表.map((p) => p.版面号).join('、') }} ·
            提交人：{{ receipt.提交人 }} · {{ receipt.提交日期 }}
          </p>
          <ul class="snapshot-list">
            <li v-for="page in receipt.版面列表" :key="page.版面号">
              {{ page.版面号 }} · {{ page.作品名称 }} ·
              证书：{{ page.证书状态 }} · 标签：{{ page.认证标签取值 }}
            </li>
          </ul>

          <div class="verify-form">
            <span class="verify-label">实收版面：</span>
            <label v-for="page in receipt.版面列表" :key="page.版面号" class="verify-page">
              <input v-model="verifyPages[receipt.回执号]" type="checkbox" :value="page.版面号" />
              {{ page.版面号 }}
              <select
                v-model="verifyLabels[receipt.回执号][page.版面号]"
                :data-testid="`verify-label-${receipt.回执号}-${page.版面号}`"
              >
                <option value="">未标证书</option>
                <option value="待核">待核</option>
                <option value="已认证">已认证</option>
              </select>
            </label>
            <button
              class="btn"
              type="button"
              :data-testid="`verify-${receipt.回执号}`"
              :disabled="busy || !(verifyPages[receipt.回执号] || []).length"
              @click="verify(receipt)"
            >
              印务核对
            </button>
          </div>

          <div v-if="verifyResults[receipt.回执号]" class="verify-result" :data-testid="`verify-result-${receipt.回执号}`">
            <p>
              回执版面 {{ verifyResults[receipt.回执号].版面情况 }} ·
              图录完整性 {{ verifyResults[receipt.回执号].图录完整性 }} ·
              {{ verifyResults[receipt.回执号].需补印 ? '需补印' : '无需补印' }}
            </p>
            <p>{{ verifyResults[receipt.回执号].结论 }}</p>
            <p v-if="verifyResults[receipt.回执号].冒用证书.length" class="error-text">
              冒用证书：
              {{ verifyResults[receipt.回执号].冒用证书.map((item) => `${item.版面号} 标为${item.冒用标签}`).join('；') }}
            </p>
            <p v-if="verifyResults[receipt.回执号].未覆盖版面.length" class="error-text">
              多出页面须另行开回执：{{ verifyResults[receipt.回执号].未覆盖版面.join('、') }}
            </p>
          </div>
        </article>
      </section>

      <p v-if="reprint" class="reprint-status" data-testid="reprint-status">
        补印判断：{{ reprint.是否需补印 ? '仍需补印' : '无需补印' }}
        <span v-if="reprint.需补印回执.length"> · 需补印回执 {{ reprint.需补印回执.join('、') }}</span>
        <span v-if="reprint.缺页.length"> · 缺页 {{ reprint.缺页.join('、') }}</span>
        <span v-if="reprint.冒用证书版面.length"> · 冒用证书 {{ reprint.冒用证书版面.join('、') }}</span>
        <span v-if="reprint.仍待核版面.length"> · 仍待核版面 {{ reprint.仍待核版面.join('、') }}</span>
      </p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  addCataloguePage,
  createPrintReceipt,
  fileIssuanceBasis,
  issueAuthentication,
  listCatalogues,
  loadCatalogue,
  loadReprintStatus,
  submitCatalogueReview,
  verifyPrintReceipt,
} from '@/api/catalogue'
import { listEntries } from '@/api/backend-service'
import type {
  CatalogueSummary,
  CatalogueTask,
  PrintReceipt,
  ReprintStatus,
  Verification,
} from '@/data/catalogue'

const catalogues = ref<CatalogueSummary[]>([])
const selectedId = ref<number | null>(null)
const errorMessage = ref('')
const notice = ref('')
const busy = ref(false)
const reprint = ref<ReprintStatus | null>(null)

const receiptPages = ref<string[]>([])
const receiptLabels = ref<Record<string, string>>({})
const receiptPurpose = ref('付印')
const verifyPages = ref<Record<string, string[]>>({})
const verifyLabels = ref<Record<string, Record<string, string>>>({})
const verifyResults = ref<Record<string, Verification>>({})
const newPageNo = ref('')
const newPageAuthId = ref<number | null>(null)
const authentications = ref<Record<string, string | number | boolean>[]>([])

const current = computed(
  () => catalogues.value.find((item) => item.出版物ID === selectedId.value) ?? null,
)

function applyCatalogue(summary: CatalogueSummary) {
  const index = catalogues.value.findIndex((item) => item.出版物ID === summary.出版物ID)
  if (index >= 0) catalogues.value[index] = summary
  else catalogues.value.push(summary)
}

async function reloadList() {
  catalogues.value = await listCatalogues()
  if (selectedId.value === null && catalogues.value.length) {
    selectedId.value = catalogues.value[0].出版物ID
  }
}

async function reloadDetail() {
  if (selectedId.value === null) return
  try {
    const summary = await loadCatalogue(selectedId.value)
    applyCatalogue(summary)
    reprint.value = await loadReprintStatus(selectedId.value)
    receiptPages.value = []
    const labels: Record<string, string> = {}
    for (const page of summary.图录版面) {
      labels[page.版面号] = page.认证标签
    }
    receiptLabels.value = labels
    for (const receipt of summary.付印回执) {
      if (!verifyPages.value[receipt.回执号]) verifyPages.value[receipt.回执号] = []
      if (!verifyLabels.value[receipt.回执号]) {
        verifyLabels.value[receipt.回执号] = Object.fromEntries(
          receipt.版面列表.map((page) => [page.版面号, '']),
        )
      }
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '图录读取失败'
  }
}

async function run(work: () => Promise<unknown>, success: string) {
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    await work()
    notice.value = success
    await reloadDetail()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

function submitReview() {
  if (!current.value) return
  void run(
    () => submitCatalogueReview(current.value!.出版物ID),
    '缺证图录已送审，可继续补证和付印',
  )
}

function fillSampleReceipt(task: CatalogueTask) {
  receiptPurpose.value = '印样'
  receiptPages.value = [...task.关联版面]
  for (const pageNo of task.关联版面) {
    receiptLabels.value[pageNo] = '已认证'
  }
  notice.value = '已按县展印样请求勾选两件已证作品，确认后登记回执'
}

function issueMissingCertificate(task: CatalogueTask) {
  if (!current.value) return
  const pageNo = task.关联版面[0]
  const page = current.value.图录版面.find((item) => item.版面号 === pageNo)
  if (!page || !page.认证ID) {
    errorMessage.value = '末件版面没有绑定认证'
    return
  }
  const authenticationId = page.认证ID
  const receiptNo = task.封样取用回执 ?? ''
  void run(async () => {
    await fileIssuanceBasis(current.value!.出版物ID, Number(authenticationId), receiptNo)
    return await issueAuthentication(Number(authenticationId))
  }, `末件已凭封样取用回执 ${receiptNo} 补证签发`)
}

function submitReceipt() {
  if (!current.value) return
  const labels = Object.fromEntries(
    receiptPages.value.map((pageNo) => [pageNo, receiptLabels.value[pageNo] ?? '待核']),
  )
  void run(
    () =>
      createPrintReceipt(current.value!.出版物ID, [...receiptPages.value], {
        labels,
        purpose: receiptPurpose.value,
      }),
    '付印回执已登记',
  )
}

function addPage() {
  if (!current.value) return
  const auth = authentications.value.find(
    (item) => Number(item.id) === Number(newPageAuthId.value),
  )
  void run(async () => {
    await addCataloguePage(
      current.value!.出版物ID,
      newPageNo.value.trim(),
      auth ? Number(auth['作品ID'] ?? 0) || undefined : undefined,
      newPageAuthId.value ?? undefined,
    )
    newPageNo.value = ''
    newPageAuthId.value = null
  }, '新增版面已加入图录，旧回执不覆盖新页')
}

function verify(receipt: PrintReceipt) {
  const pages = verifyPages.value[receipt.回执号] ?? []
  const labels = Object.fromEntries(
    pages
      .map((pageNo) => [pageNo, verifyLabels.value[receipt.回执号]?.[pageNo] ?? ''])
      .filter(([, label]) => label),
  )
  void run(async () => {
    const result = await verifyPrintReceipt(receipt.回执号, pages, labels)
    verifyResults.value[receipt.回执号] = result
    return result
  }, `回执 ${receipt.回执号} 已核对`)
}

onMounted(async () => {
  try {
    const payload = await listEntries('authentication', {})
    authentications.value = payload.items
  } catch {
    authentications.value = []
  }
  try {
    await reloadList()
    await reloadDetail()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '图录读取失败'
  }
})
</script>
