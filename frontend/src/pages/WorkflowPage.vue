<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute } from 'vue-router'

import { createTask, fetchTask, fetchTaskMessages, fetchTaskTrace, runTask } from '../api'
import TraceTimeline from '../components/TraceTimeline.vue'
import { useAgentStore } from '../stores/agentStore'
import type { Message, TaskStatus, TraceSpan } from '../types'

const agentStore = useAgentStore()
const route = useRoute()
if (!agentStore.items.length) {
  agentStore.loadAgents()
}

const selectedAgentIds = ref<number[]>([])
const taskInput = ref('')
const running = ref(false)
const currentTaskId = ref<number | null>(null)
const currentTaskStatus = ref<TaskStatus | null>(null)
const messages = ref<Message[]>([])
const traceSpans = ref<TraceSpan[]>([])

let pollTimer: number | null = null

const orderedAgents = computed(() =>
  selectedAgentIds.value
    .map((id) => agentStore.items.find((agent) => agent.id === id))
    .filter((agent): agent is NonNullable<typeof agent> => Boolean(agent)),
)

const moveUp = (index: number) => {
  if (index === 0) {
    return
  }
  const copied = [...selectedAgentIds.value]
  ;[copied[index - 1], copied[index]] = [copied[index], copied[index - 1]]
  selectedAgentIds.value = copied
}

const moveDown = (index: number) => {
  if (index === selectedAgentIds.value.length - 1) {
    return
  }
  const copied = [...selectedAgentIds.value]
  ;[copied[index], copied[index + 1]] = [copied[index + 1], copied[index]]
  selectedAgentIds.value = copied
}

const stopPolling = () => {
  if (pollTimer) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

const resetCurrentTaskView = () => {
  stopPolling()
  running.value = false
  currentTaskId.value = null
  currentTaskStatus.value = null
  messages.value = []
  traceSpans.value = []
}

const pollTaskState = async () => {
  if (!currentTaskId.value) {
    return
  }

  const [task, taskMessages, taskTrace] = await Promise.all([
    fetchTask(currentTaskId.value),
    fetchTaskMessages(currentTaskId.value),
    fetchTaskTrace(currentTaskId.value),
  ])
  currentTaskStatus.value = task.status
  messages.value = taskMessages
  traceSpans.value = taskTrace

  if (task.status === 'COMPLETED' || task.status === 'FAILED') {
    running.value = false
    stopPolling()
  }
}

const loadTaskFromRoute = async () => {
  const routeTaskIdRaw = route.query.taskId
  const routeTaskId = Number(Array.isArray(routeTaskIdRaw) ? routeTaskIdRaw[0] : routeTaskIdRaw)
  if (!Number.isFinite(routeTaskId)) {
    resetCurrentTaskView()
    return
  }

  stopPolling()
  currentTaskId.value = routeTaskId
  running.value = false
  try {
    await pollTaskState()
    if (currentTaskStatus.value === 'PENDING' || currentTaskStatus.value === 'RUNNING' || currentTaskStatus.value === 'AWAITING_APPROVAL') {
      running.value = true
      pollTimer = window.setInterval(() => {
        pollTaskState().catch(() => {
          stopPolling()
          running.value = false
        })
      }, 1500)
    }
  } catch {
    ElMessage.error('读取任务详情失败')
  }
}

const onRunTask = async () => {
  if (!taskInput.value.trim()) {
    ElMessage.warning('请输入任务内容')
    return
  }
  if (selectedAgentIds.value.length < 2 || selectedAgentIds.value.length > 3) {
    ElMessage.warning('请选择 2-3 个代理组成流程')
    return
  }

  running.value = true
  messages.value = []
  traceSpans.value = []
  currentTaskStatus.value = 'PENDING'

  try {
    const task = await createTask({
      user_query: taskInput.value.trim(),
      status: 'PENDING',
    })
    currentTaskId.value = task.id

    await runTask(task.id, selectedAgentIds.value)
    await pollTaskState()

    pollTimer = window.setInterval(() => {
      pollTaskState().catch(() => {
        stopPolling()
        running.value = false
      })
    }, 1500)
  } catch (error) {
    running.value = false
    stopPolling()
    ElMessage.error('任务运行失败，请检查后端日志和 OPENAI_API_KEY')
  }
}

const onNewTaskEvent = () => {
  resetCurrentTaskView()
}

onUnmounted(() => {
  stopPolling()
  window.removeEventListener('multi-agent:new-task', onNewTaskEvent)
})

watch(() => route.query.taskId, () => {
  loadTaskFromRoute().catch(() => {
    running.value = false
  })
})

onMounted(() => {
  window.addEventListener('multi-agent:new-task', onNewTaskEvent)
  loadTaskFromRoute().catch(() => {
    running.value = false
  })
})
</script>

<template>
  <section class="page-card workflow-grid">
    <div class="panel">
      <h2>工作流测试</h2>

      <el-form label-position="top">
        <el-form-item label="选择代理（2-3 个）">
          <el-select v-model="selectedAgentIds" multiple filterable placeholder="请选择代理" style="width: 100%">
            <el-option
              v-for="agent in agentStore.items"
              :key="agent.id"
              :label="`${agent.id} - ${agent.name}`"
              :value="agent.id"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="执行顺序（上下调整）">
          <div class="order-list">
            <div v-for="(agent, index) in orderedAgents" :key="agent.id" class="order-item">
              <span>{{ index + 1 }}. {{ agent.name }}</span>
              <div class="order-actions">
                <el-button size="small" @click="moveUp(index)">上移</el-button>
                <el-button size="small" @click="moveDown(index)">下移</el-button>
              </div>
            </div>
          </div>
        </el-form-item>

        <el-form-item label="任务输入">
          <el-input
            v-model="taskInput"
            type="textarea"
            :rows="5"
            placeholder="输入你希望多智能体协作完成的任务"
          />
        </el-form-item>

        <el-button type="primary" :loading="running" @click="onRunTask">运行任务</el-button>
      </el-form>
    </div>

    <div class="panel">
      <h3>消息观测</h3>
      <div class="meta-row">
        <span>Task ID: {{ currentTaskId ?? '-' }}</span>
        <el-tag v-if="currentTaskStatus" :type="currentTaskStatus === 'FAILED' ? 'danger' : 'info'">
          {{ currentTaskStatus }}
        </el-tag>
      </div>

      <div class="chat-box">
        <div v-for="msg in messages" :key="msg.id" class="bubble" :class="msg.type.toLowerCase()">
          <p class="bubble-title">
            {{ msg.type }}
            <span v-if="msg.sender_agent_id"> · Agent {{ msg.sender_agent_id }}</span>
          </p>
          <p class="bubble-content">{{ msg.content }}</p>
          <p class="bubble-meta">
            Tokens: {{ msg.input_tokens }} / {{ msg.output_tokens }} · Latency: {{ msg.latency_ms }} ms
          </p>
          <p v-if="msg.call_metadata && msg.call_metadata !== '{}'" class="bubble-meta meta-wrap">
            {{ msg.call_metadata }}
          </p>
        </div>
        <el-empty v-if="!messages.length" description="任务运行后将显示消息流" />
      </div>

      <div class="trace-panel">
        <div class="trace-header">
          <h3>全链路追踪</h3>
          <span class="subtle">基于 call log 的甘特图视图</span>
        </div>
        <TraceTimeline :spans="traceSpans" />
      </div>
    </div>
  </section>
</template>
