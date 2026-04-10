<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { fetchTasks } from './api'
import type { Task } from './types'

const route = useRoute()
const router = useRouter()
const recentTasks = ref<Task[]>([])
const loadingTasks = ref(false)
let refreshTimer: number | null = null

const activeTaskId = computed(() => {
  const taskId = route.query.taskId
  const numeric = Number(Array.isArray(taskId) ? taskId[0] : taskId)
  return Number.isFinite(numeric) ? numeric : null
})

const summarizeTask = (query: string) => {
  const trimmed = query.trim()
  if (!trimmed) {
    return '未命名任务'
  }
  return trimmed.length > 38 ? `${trimmed.slice(0, 38)}...` : trimmed
}

const loadRecentTasks = async () => {
  loadingTasks.value = true
  try {
    const tasks = await fetchTasks()
    recentTasks.value = tasks.slice(0, 40)
  } finally {
    loadingTasks.value = false
  }
}

const openTask = (task: Task) => {
  router.push({ path: '/workflow', query: { taskId: String(task.id) } })
}

const createNewTask = () => {
  const nextQuery = { ...route.query }
  delete nextQuery.taskId
  router.replace({ path: route.path, query: nextQuery })
  window.dispatchEvent(new CustomEvent('multi-agent:new-task'))
}

onMounted(() => {
  loadRecentTasks().catch(() => {
    recentTasks.value = []
  })
  refreshTimer = window.setInterval(() => {
    loadRecentTasks().catch(() => {
      recentTasks.value = recentTasks.value
    })
  }, 10000)
})

onUnmounted(() => {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
    refreshTimer = null
  }
})
</script>

<template>
  <div class="dify-shell claude-shell">
    <aside class="sidebar claude-sidebar">
      <div class="brand-block">
        <div class="brand-mark">M</div>
        <div class="brand-text">
          <h1 class="brand">Multi-Agent Studio</h1>
          <p class="brand-subtitle">Orchestration Workspace</p>
        </div>
      </div>

      <div class="menu-header">工作台</div>
      <nav class="menu">
        <RouterLink to="/agents" class="menu-link">
          <span class="icon">●</span>
          <span>代理管理</span>
        </RouterLink>
        <RouterLink to="/workflow-canvas" class="menu-link">
          <span class="icon">●</span>
          <span>编排画布</span>
        </RouterLink>
        <RouterLink to="/workflow" class="menu-link">
          <span class="icon">●</span>
          <span>工作流运行</span>
        </RouterLink>
        <RouterLink to="/approvals" class="menu-link">
          <span class="icon">●</span>
          <span>人工审批</span>
        </RouterLink>
      </nav>

      <section class="task-history-card">
        <div class="task-history-head">
          <span>最近任务</span>
          <div style="display: flex; align-items: center; gap: 8px;">
            <button
              type="button"
              class="task-history-loading"
              style="border: 1px solid rgba(255,255,255,0.25); background: transparent; border-radius: 6px; padding: 2px 8px; cursor: pointer;"
              @click="createNewTask"
            >
              新建任务
            </button>
            <span v-if="loadingTasks" class="task-history-loading">更新中...</span>
          </div>
        </div>
        <div class="task-history-list">
          <button
            v-for="task in recentTasks"
            :key="task.id"
            type="button"
            class="task-history-item"
            :class="{ active: activeTaskId === task.id }"
            @click="openTask(task)"
          >
            <div class="task-history-title">{{ summarizeTask(task.user_query) }}</div>
            <div class="task-history-meta">
              <span>#{{ task.id }}</span>
              <span>{{ task.status }}</span>
            </div>
          </button>
          <div v-if="!loadingTasks && !recentTasks.length" class="task-history-empty">暂无任务</div>
        </div>
      </section>

      <div class="sidebar-footer">
        <div class="status-indicator">
          <span class="status-dot"></span>
          <span>Backend Connected</span>
        </div>
        <p class="sidebar-meta">localhost:8000</p>
      </div>
    </aside>

    <main class="main-content claude-main">
      <div class="content-wrapper">
        <RouterView />
      </div>
    </main>
  </div>
</template>
