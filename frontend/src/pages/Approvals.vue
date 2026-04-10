<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { decideApproval, fetchApprovalDetail, fetchPendingApprovals, fetchTaskMessages } from '../api'
import type { ApprovalSummary, Message } from '../types'

const approvals = ref<ApprovalSummary[]>([])
const selectedApproval = ref<ApprovalSummary | null>(null)
const messages = ref<Message[]>([])
const loading = ref(false)
const decisionLoading = ref(false)
const decisionComment = ref('')

const loadApprovals = async () => {
  loading.value = true
  try {
    approvals.value = await fetchPendingApprovals()
    if (!selectedApproval.value && approvals.value.length) {
      await selectApproval(approvals.value[0].approval_id)
    }
    if (selectedApproval.value) {
      const stillExists = approvals.value.some((item) => item.approval_id === selectedApproval.value?.approval_id)
      if (!stillExists && approvals.value.length) {
        await selectApproval(approvals.value[0].approval_id)
      }
      if (!approvals.value.length) {
        selectedApproval.value = null
        messages.value = []
      }
    }
  } catch (error) {
    ElMessage.error('加载审批列表失败')
  } finally {
    loading.value = false
  }
}

const selectApproval = async (approvalId: number) => {
  const approval = approvals.value.find((item) => item.approval_id === approvalId) ?? (await fetchApprovalDetail(approvalId))
  selectedApproval.value = approval
  messages.value = await fetchTaskMessages(approval.task_id)
  decisionComment.value = ''
}

const submitDecision = async (approved: boolean) => {
  if (!selectedApproval.value) {
    return
  }
  decisionLoading.value = true
  try {
    await decideApproval(selectedApproval.value.approval_id, {
      approved,
      comment: decisionComment.value.trim(),
    })
    ElMessage.success(approved ? '已批准，流程继续运行' : '已拒绝，流程终止')
    await loadApprovals()
  } catch (error) {
    ElMessage.error('审批提交失败')
  } finally {
    decisionLoading.value = false
  }
}

const pendingCount = computed(() => approvals.value.length)
const onApprovalRowClick = (row: ApprovalSummary) => {
  void selectApproval(row.approval_id)
}

onMounted(loadApprovals)
</script>

<template>
  <section class="page-card approvals-layout">
    <header class="page-header">
      <div>
        <h2>审批控制台</h2>
        <p class="subtle">当前待处理任务：{{ pendingCount }}</p>
      </div>
      <el-button @click="loadApprovals">刷新</el-button>
    </header>

    <div class="approvals-grid">
      <div class="panel approvals-list-panel">
        <el-table :data="approvals" stripe v-loading="loading" @row-click="onApprovalRowClick">
          <el-table-column prop="task_id" label="Task ID" width="90" />
          <el-table-column prop="workflow_name" label="Workflow" width="180" />
          <el-table-column prop="node_id" label="节点" width="120" />
          <el-table-column prop="approval_prompt" label="审批原因" min-width="240" show-overflow-tooltip />
          <el-table-column prop="created_at" label="时间" width="190" />
        </el-table>
      </div>

      <div class="panel approvals-detail-panel">
        <template v-if="selectedApproval">
          <div class="approval-detail-header">
            <div>
              <h3>Task #{{ selectedApproval.task_id }}</h3>
              <p class="subtle">{{ selectedApproval.workflow_name }} · {{ selectedApproval.task_status }}</p>
            </div>
            <el-tag type="warning">Awaiting Approval</el-tag>
          </div>

          <div class="approval-meta">
            <div><strong>节点：</strong>{{ selectedApproval.node_id }}</div>
            <div><strong>原因：</strong>{{ selectedApproval.approval_prompt }}</div>
            <div><strong>上下文状态：</strong>{{ selectedApproval.task_status }}</div>
          </div>

          <div class="approval-comment-box">
            <el-input v-model="decisionComment" type="textarea" :rows="3" placeholder="可填写审批说明" />
          </div>

          <div class="approval-actions">
            <el-button type="success" :loading="decisionLoading" @click="submitDecision(true)">通过</el-button>
            <el-button type="danger" :loading="decisionLoading" @click="submitDecision(false)">拒绝</el-button>
          </div>

          <div class="chat-box approval-chat-box">
            <div v-for="msg in messages" :key="msg.id" class="bubble" :class="msg.type.toLowerCase()">
              <p class="bubble-title">
                {{ msg.type }}
                <span v-if="msg.sender_agent_id"> · Agent {{ msg.sender_agent_id }}</span>
              </p>
              <p class="bubble-content">{{ msg.content }}</p>
              <p class="bubble-meta">Tokens: {{ msg.input_tokens }} / {{ msg.output_tokens }} · Latency: {{ msg.latency_ms }} ms</p>
            </div>
          </div>
        </template>
        <el-empty v-else description="当前没有待审批任务" />
      </div>
    </div>
  </section>
</template>
