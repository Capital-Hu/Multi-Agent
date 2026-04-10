<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, reactive, ref, watch } from "vue"
import {
  VueFlow,
  type Connection,
  useVueFlow,
} from "@vue-flow/core"
import { Background } from "@vue-flow/background"
import { Controls } from "@vue-flow/controls"
import { MiniMap } from "@vue-flow/minimap"
import "@vue-flow/core/dist/style.css"
import "@vue-flow/core/dist/theme-default.css"
import { ElMessage } from "element-plus"

import WorkflowNode from "../components/WorkflowNode.vue"
import TraceTimeline from "../components/TraceTimeline.vue"
import { createWorkflowDefinition, fetchAgents, fetchTask, fetchTaskMessages, fetchTaskTrace, fetchTools, fetchWorkflowDefinitions, runWorkflowDefinition, updateWorkflowDefinition } from "../api"
import type { Agent, Message, TaskStatus, ToolDefinition, TraceSpan, WorkflowCanvasEdge, WorkflowCanvasNode, WorkflowNodeType, WorkflowDefinition } from "../types"

const agents = ref<Agent[]>([])
const tools = ref<ToolDefinition[]>([])
const workflows = ref<WorkflowDefinition[]>([])
const selectedWorkflowId = ref<number | null>(null)
const workflowName = ref("")
const workflowDescription = ref("")
const userQuery = ref("")
const runningTaskId = ref<number | null>(null)
const currentTaskStatus = ref<TaskStatus | null>(null)
const resultMessages = ref<Message[]>([])
const resultTraceSpans = ref<TraceSpan[]>([])
const running = ref(false)
const selectedNodeId = ref<string | null>(null)
const currentWorkflowJson = ref("")
const validNodeTypes: WorkflowNodeType[] = ["agent", "tool", "approval", "end"]
const { fitView, setViewport } = useVueFlow()
const flowReady = ref(false)
const flowVisible = ref(false)
let pollTimer: number | null = null

const DRAFT_STORAGE_KEY = "workflow-canvas:draft"

interface CanvasDraft {
  selectedWorkflowId: number | null
  workflowName: string
  workflowDescription: string
  graphJson: string
  runningTaskId: number | null
  updatedAt: string
}

type MyNode = { id: string, type: string, position: { x: number, y: number }, data: any };
const nodes = ref<MyNode[]>([])
type MyEdge = { id: string, source: string, target: string, data?: any };
const edges = ref<MyEdge[]>([])

const nodeCounter = ref(1)
const selectedNode = computed<MyNode | null>(() => nodes.value.find((node) => node.id === selectedNodeId.value) ?? null)
const selectedNodeForm = reactive({
  label: "",
  agentId: null as number | null,
  toolName: "",
  approvalPrompt: "",
})

const isWorkflowNodeType = (value: unknown): value is WorkflowNodeType =>
  typeof value === "string" && validNodeTypes.includes(value as WorkflowNodeType)

const nextNodeCounterFromNodes = (inputNodes: MyNode[]) => {
  const maxSuffix = inputNodes.reduce((maxValue, node) => {
    const matched = /-(\d+)$/.exec(node.id)
    if (!matched) {
      return maxValue
    }
    const numeric = Number(matched[1])
    return Number.isFinite(numeric) ? Math.max(maxValue, numeric) : maxValue
  }, 0)
  nodeCounter.value = Math.max(1, maxSuffix + 1)
}

const queueFitView = () => {
  if (!flowReady.value) {
    return
  }
  window.requestAnimationFrame(() => {
    fitView({ padding: 0.2, duration: 250 })
  })
}

const saveDraft = () => {
  const draft: CanvasDraft = {
    selectedWorkflowId: selectedWorkflowId.value,
    workflowName: workflowName.value,
    workflowDescription: workflowDescription.value,
    graphJson: currentWorkflowJson.value,
    runningTaskId: runningTaskId.value,
    updatedAt: new Date().toISOString(),
  }
  window.localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(draft))
}

const readDraft = (): CanvasDraft | null => {
  const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY)
  if (!raw) {
    return null
  }
  try {
    const parsed = JSON.parse(raw) as Partial<CanvasDraft>
    if (typeof parsed.graphJson !== "string") {
      return null
    }
    return {
      selectedWorkflowId: parsed.selectedWorkflowId ?? null,
      workflowName: String(parsed.workflowName ?? ""),
      workflowDescription: String(parsed.workflowDescription ?? ""),
      graphJson: parsed.graphJson,
      runningTaskId: typeof parsed.runningTaskId === "number" ? parsed.runningTaskId : null,
      updatedAt: String(parsed.updatedAt ?? ""),
    }
  } catch {
    return null
  }
}

const sanitizeGraph = (rawGraph: unknown): { nodes: MyNode[]; edges: MyEdge[] } => {
  const graph = (rawGraph && typeof rawGraph === "object")
    ? (rawGraph as { nodes?: unknown; edges?: unknown })
    : {}
  const rawNodes = Array.isArray(graph.nodes) ? graph.nodes : []
  const rawEdges = Array.isArray(graph.edges) ? graph.edges : []

  const usedNodeIds = new Set<string>()
  const sanitizedNodes: MyNode[] = rawNodes.flatMap((candidate, index) => {
    const node = candidate as Partial<MyNode>
    const rawId = typeof node.id === "string" ? node.id.trim() : ""
    if (!rawId || usedNodeIds.has(rawId)) {
      return []
    }
    usedNodeIds.add(rawId)

    const kind = isWorkflowNodeType(node.type) ? node.type : "agent"
    const candidateX = Number(node.position?.x)
    const candidateY = Number(node.position?.y)
    const x = Number.isFinite(candidateX) ? candidateX : 120 + index * 24
    const y = Number.isFinite(candidateY) ? candidateY : 120 + index * 16
    const existingData = (node.data && typeof node.data === "object") ? node.data as Record<string, unknown> : {}

    return [{
      id: rawId,
      type: kind,
      position: { x, y },
      data: {
        label: String(existingData.label ?? `${kind.toUpperCase()} Node`),
        kind,
        agentId: existingData.agentId ?? null,
        toolName: String(existingData.toolName ?? ""),
        approvalPrompt: String(existingData.approvalPrompt ?? ""),
      },
    }]
  })

  const usedEdgeIds = new Set<string>()
  const sanitizedEdges: MyEdge[] = rawEdges.flatMap((candidate, index) => {
    const edge = candidate as Partial<MyEdge>
    const source = typeof edge.source === "string" ? edge.source : ""
    const target = typeof edge.target === "string" ? edge.target : ""
    if (!usedNodeIds.has(source) || !usedNodeIds.has(target)) {
      return []
    }
    const fallbackId = `edge-${source}-${target}-${index}`
    const rawId = typeof edge.id === "string" && edge.id.trim() ? edge.id : fallbackId
    const id = usedEdgeIds.has(rawId) ? `${rawId}-${Date.now()}-${index}` : rawId
    usedEdgeIds.add(id)
    return [{ id, source, target }]
  })

  return { nodes: sanitizedNodes, edges: sanitizedEdges }
}

const hydrateSelectedNodeForm = () => {
  if (!selectedNode.value) {
    selectedNodeForm.label = ""
    selectedNodeForm.agentId = null
    selectedNodeForm.toolName = ""
    selectedNodeForm.approvalPrompt = ""
    return
  }

  selectedNodeForm.label = String(selectedNode.value.data?.label ?? "")
  selectedNodeForm.agentId = (selectedNode.value.data as { agentId?: number | null })?.agentId ?? null
  selectedNodeForm.toolName = String((selectedNode.value.data as { toolName?: string })?.toolName ?? "")
  selectedNodeForm.approvalPrompt = String((selectedNode.value.data as { approvalPrompt?: string })?.approvalPrompt ?? "")
}

const applySelectedNodeForm = () => {
  if (!selectedNode.value) {
    return
  }

  const nextData = {
    ...(selectedNode.value.data as Record<string, unknown>),
    label: selectedNodeForm.label,
    agentId: selectedNodeForm.agentId,
    toolName: selectedNodeForm.toolName,
    approvalPrompt: selectedNodeForm.approvalPrompt,
  }

  nodes.value = nodes.value.map(n => n.id === selectedNode.value?.id ? { ...n, data: nextData } : n)
}

const deleteSelectedNode = () => {
  if (!selectedNodeId.value) {
    return
  }
  nodes.value = nodes.value.filter(n => n.id !== selectedNodeId.value)
  edges.value = edges.value.filter(e => e.source !== selectedNodeId.value && e.target !== selectedNodeId.value)
  selectedNodeId.value = null
  syncJson()
}

const syncJson = () => {
  const payload = {
    nodes: nodes.value.map((node: MyNode) => ({
      id: node.id,
      type: ((node.type ?? "agent") as WorkflowNodeType),
      position: node.position,
      data: node.data,
    })) as WorkflowCanvasNode[],
    edges: edges.value.map((edge: MyEdge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
    })) as WorkflowCanvasEdge[],
  }
  currentWorkflowJson.value = JSON.stringify(payload, null, 2)
  saveDraft()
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
  runningTaskId.value = null
  currentTaskStatus.value = null
  resultMessages.value = []
  resultTraceSpans.value = []
  saveDraft()
}

const pollTaskState = async () => {
  if (!runningTaskId.value) {
    return
  }
  const [task, taskMessages, taskTrace] = await Promise.all([
    fetchTask(runningTaskId.value),
    fetchTaskMessages(runningTaskId.value),
    fetchTaskTrace(runningTaskId.value),
  ])

  currentTaskStatus.value = task.status
  resultMessages.value = taskMessages
  resultTraceSpans.value = taskTrace
  saveDraft()

  if (task.status === "COMPLETED" || task.status === "FAILED" || task.status === "REJECTED") {
    running.value = false
    stopPolling()
  }
}

const startPolling = async (allowPending: boolean = false) => {
  stopPolling()
  await pollTaskState()
  if (!currentTaskStatus.value) {
    running.value = false
    return
  }
  if (currentTaskStatus.value === "PENDING" && !allowPending) {
    running.value = false
    return
  }
  if (currentTaskStatus.value === "COMPLETED" || currentTaskStatus.value === "FAILED" || currentTaskStatus.value === "REJECTED") {
    running.value = false
    return
  }
  pollTimer = window.setInterval(() => {
    pollTaskState().catch(() => {
      running.value = false
      stopPolling()
    })
  }, 1500)
}

const loadWorkspace = async () => {
  const [agentRes, toolRes, workflowRes] = await Promise.allSettled([
    fetchAgents(),
    fetchTools(),
    fetchWorkflowDefinitions(),
  ])

  agents.value = agentRes.status === "fulfilled" ? agentRes.value : []
  tools.value = toolRes.status === "fulfilled" ? toolRes.value : []
  workflows.value = workflowRes.status === "fulfilled" ? workflowRes.value : []

  if (workflowRes.status !== "fulfilled") {
    ElMessage.warning("工作流加载失败，请检查后端连接")
  }

  const draft = readDraft()
  if (draft?.graphJson) {
    try {
      const graph = sanitizeGraph(JSON.parse(draft.graphJson))
      selectedWorkflowId.value = draft.selectedWorkflowId
      workflowName.value = draft.workflowName
      workflowDescription.value = draft.workflowDescription
      nodes.value = graph.nodes
      edges.value = graph.edges
      nextNodeCounterFromNodes(graph.nodes)
      currentWorkflowJson.value = JSON.stringify(graph, null, 2)
      runningTaskId.value = draft.runningTaskId
      if (runningTaskId.value) {
        running.value = true
        await startPolling(false)
      }
      queueFitView()
      return
    } catch {
      window.localStorage.removeItem(DRAFT_STORAGE_KEY)
    }
  }

  if (!selectedWorkflowId.value && workflows.value.length) {
    loadWorkflowFromDefinition(workflows.value[0])
    return
  }

  if (!nodes.value.length && !edges.value.length) {
    syncJson()
  }
}

const onNewTaskEvent = () => {
  resetCurrentTaskView()
}

const makeNode = (kind: WorkflowNodeType) => {
  let id = `${kind}-${nodeCounter.value++}`
  const currentNodeIds = new Set(nodes.value.map((node) => node.id))
  while (currentNodeIds.has(id)) {
    id = `${kind}-${nodeCounter.value++}`
  }
  const baseX = 120 + nodes.value.length * 24
  const baseY = 120 + nodes.value.length * 16
  const firstAgent = agents.value[0]
  
  let data;
  if (kind === "agent") {
    data = {
      label: firstAgent ? firstAgent.name : "Agent Node",
      kind,
      agentId: firstAgent ? firstAgent.id : null,
      toolName: "",
      approvalPrompt: "",
    }
  } else if (kind === "tool") {
    const defaultTool = tools.value.find((item) => item.enabled)?.name || tools.value[0]?.name || "calculator"
    data = {
      label: "Tool Node",
      kind,
      agentId: null,
      toolName: defaultTool,
      approvalPrompt: "",
    }
  } else if (kind === "approval") {
    data = {
      label: "Human Approval",
      kind,
      agentId: null,
      toolName: "",
      approvalPrompt: "Please review and approve this step.",
    }
  } else {
    data = {
      label: "End Node",
      kind,
      agentId: null,
      toolName: "",
      approvalPrompt: "",
    }
  }

  nodes.value = [...nodes.value, { id, type: kind, position: { x: baseX, y: baseY }, data }]
  syncJson()
  queueFitView()
}

const loadWorkflowFromDefinition = (workflow: WorkflowDefinition) => {
  selectedWorkflowId.value = workflow.id
  workflowName.value = workflow.name
  workflowDescription.value = workflow.description
  try {
    const graph = sanitizeGraph(JSON.parse(workflow.graph_json))
    nodes.value = graph.nodes
    edges.value = graph.edges
    nextNodeCounterFromNodes(graph.nodes)
    currentWorkflowJson.value = JSON.stringify(graph, null, 2)
    saveDraft()
    queueFitView()
  } catch (e) {
    nodes.value = []
    edges.value = []
    nextNodeCounterFromNodes([])
    syncJson()
    console.error("Invalid JSON", e)
    ElMessage.warning("当前工作流图数据异常，已重置为空画布")
  }
  selectedNodeId.value = null
  hydrateSelectedNodeForm()
}

const onWorkflowChange = (workflowId: number | null) => {
  const workflow = workflows.value.find((item) => item.id === workflowId)
  if (workflow) {
    loadWorkflowFromDefinition(workflow)
    runningTaskId.value = null
    currentTaskStatus.value = null
    resultMessages.value = []
    resultTraceSpans.value = []
    stopPolling()
    saveDraft()
  }
}

const saveWorkflow = async () => {
  if (!workflowName.value.trim()) {
    ElMessage.warning("请输入工作流名称")
    return
  }
  syncJson()
  const payload = {
    name: workflowName.value.trim(),
    description: workflowDescription.value.trim(),
    graph_json: currentWorkflowJson.value,
  }
  try {
    const workflow = selectedWorkflowId.value
      ? await updateWorkflowDefinition(selectedWorkflowId.value, payload)
      : await createWorkflowDefinition(payload)
    await loadWorkspace()
    selectedWorkflowId.value = workflow.id
    ElMessage.success("工作流已保存")
  } catch (error) {
    ElMessage.error("保存失败，请检查后端服务")
  }
}

const runWorkflow = async () => {
  if (!selectedWorkflowId.value) {
    ElMessage.warning("请先保存工作流")
    return
  }
  if (!userQuery.value.trim()) {
    ElMessage.warning("请输入任务内容")
    return
  }
  running.value = true
  currentTaskStatus.value = "PENDING"
  resultMessages.value = []
  resultTraceSpans.value = []
  try {
    const result = await runWorkflowDefinition(selectedWorkflowId.value, { user_query: userQuery.value.trim() })
    runningTaskId.value = result.task_id
    saveDraft()
    await startPolling(true)
    ElMessage.success("工作流已提交运行")
  } catch (error) {
    runningTaskId.value = null
    currentTaskStatus.value = null
    ElMessage.error("运行失败，请检查后端和 OPENAI_API_KEY")
  } finally {
    if (!pollTimer) {
      running.value = false
    }
  }
}

const onCanvasConnect = (connection: Connection) => {
  edges.value = [...edges.value, { ...connection, id: `edge-${Date.now()}` }]
  syncJson()
}

const onNodeClick = (params: any) => {
  selectedNodeId.value = params.node.id
  hydrateSelectedNodeForm()
}

const onPaneClick = () => {
  selectedNodeId.value = null
  hydrateSelectedNodeForm()
}

const onFlowInit = async () => {
  flowReady.value = true
  await nextTick()
  if (nodes.value.length) {
    queueFitView()
    return
  }
  setViewport({ x: 0, y: 0, zoom: 1 })
}

watch(nodes, () => syncJson(), { deep: true })
watch(edges, () => syncJson(), { deep: true })
watch(selectedNodeId, () => hydrateSelectedNodeForm())

const onKeyUp = (e: KeyboardEvent) => {
  if (e.key === 'Delete' || e.key === 'Backspace') {
    const target = e.target as HTMLElement
    if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA') return
    deleteSelectedNode()
  }
}

onMounted(async () => {
  window.addEventListener('keyup', onKeyUp)
  window.addEventListener('multi-agent:new-task', onNewTaskEvent)
  await loadWorkspace()
  await nextTick()
  flowVisible.value = true
  nextNodeCounterFromNodes(nodes.value)
})

onBeforeUnmount(() => {
  window.removeEventListener('keyup', onKeyUp)
  window.removeEventListener('multi-agent:new-task', onNewTaskEvent)
  stopPolling()
})
</script>

<template>
  <section class="page-card canvas-layout">
    <div class="canvas-header">
      <div>
        <h2>工作流画布</h2>
        <p class="subtle">拖拽节点、连线并配置每个节点的参数</p>
      </div>
      <div class="canvas-actions">
        <el-input v-model="workflowName" placeholder="工作流名称" style="width: 200px" />
        <el-input v-model="workflowDescription" placeholder="工作流描述" style="width: 200px" />
        <el-select v-model="selectedWorkflowId" placeholder="加载已保存工作流" style="width: 180px" @change="onWorkflowChange">
          <el-option v-for="workflow in workflows" :key="workflow.id" :label="workflow.name" :value="workflow.id" />
        </el-select>
        <el-button @click="makeNode('agent')">Agent</el-button>
        <el-button @click="makeNode('tool')">Tool</el-button>
        <el-button @click="makeNode('approval')">Approval</el-button>
        <el-button @click="makeNode('end')">End</el-button>
        <el-button type="primary" @click="saveWorkflow">保存</el-button>
      </div>
    </div>

    <div class="canvas-grid">
      <div class="canvas-maincol">
        <div class="canvas-panel" style="position: relative; z-index: 10;">
          <VueFlow
            v-if="flowVisible"
            v-model:nodes="nodes"
            v-model:edges="edges"
            @init="onFlowInit"
            @connect="onCanvasConnect"
            @nodeClick="onNodeClick"
            @paneClick="onPaneClick"
            class="workflow-flow"
            fit-view-on-init
            :zoom-on-scroll="true"
            :pan-on-drag="true"
            :prevent-scrolling="false"
          >
            <template #node-agent="props">
              <WorkflowNode v-bind="props" />
            </template>
            <template #node-tool="props">
              <WorkflowNode v-bind="props" />
            </template>
            <template #node-approval="props">
              <WorkflowNode v-bind="props" />
            </template>
            <template #node-end="props">
              <WorkflowNode v-bind="props" />
            </template>

            <Background pattern-color="#9ca3af" pattern-type="dots" :gap="16" />
            <Controls />
            <MiniMap />
          </VueFlow>
        </div>

        <div class="panel-block canvas-result-panel">
          <h3>运行结果</h3>
          <div class="chat-box" style="height: 260px;">
            <div v-for="msg in resultMessages" :key="msg.id" class="bubble" :class="msg.type.toLowerCase()">
              <p class="bubble-title">
                {{ msg.type }}
                <span v-if="msg.sender_agent_id"> · Agent {{ msg.sender_agent_id }}</span>
              </p>
              <p class="bubble-content">{{ msg.content }}</p>
            </div>
            <el-empty v-if="!resultMessages.length" description="提交运行后将在这里看到输出" />
          </div>
          <div class="trace-panel" style="margin-top: 12px;">
            <TraceTimeline :spans="resultTraceSpans" />
          </div>
        </div>
      </div>

      <div class="canvas-sidepanel">
        <div class="panel-block">
          <h3>节点配置</h3>
          <p class="subtle" style="margin-bottom: 14px" v-if="selectedNode">
            当前已选中节点: {{ selectedNode.id }}
          </p>
          <p class="subtle" style="margin-bottom: 14px" v-else>
            点击画布中节点进行编辑
          </p>

          <el-form label-position="top" v-if="selectedNode">
            <el-form-item label="节点显示名称">
              <el-input v-model="selectedNodeForm.label" @input="applySelectedNodeForm" placeholder="输入名称" />
            </el-form-item>
            <el-form-item label="类型">
              <el-tag>{{ selectedNode?.type || "unknown" }}</el-tag>
            </el-form-item>

            <el-form-item v-if="selectedNode.type === 'agent'" label="绑定代理 (Agent ID)">
              <el-select v-model="selectedNodeForm.agentId" @change="applySelectedNodeForm" placeholder="选择后台配置的代理" class="full-width">
                <el-option v-for="agent in agents" :key="agent.id" :label="`${agent.id} - ${agent.name}`" :value="agent.id" />
              </el-select>
            </el-form-item>

            <el-form-item v-if="selectedNode.type === 'tool'" label="工具名称 (Tool Name)">
              <el-select v-model="selectedNodeForm.toolName" @change="applySelectedNodeForm" filterable placeholder="选择工具" class="full-width">
                <el-option
                  v-for="tool in tools"
                  :key="tool.id"
                  :label="`${tool.name} (${tool.runtime})${tool.enabled ? '' : ' - 已禁用'}`"
                  :value="tool.name"
                  :disabled="!tool.enabled"
                />
              </el-select>
            </el-form-item>

            <el-form-item v-if="selectedNode.type === 'approval'" label="审批提示 (Approval Prompt)">
              <el-input v-model="selectedNodeForm.approvalPrompt" @input="applySelectedNodeForm" type="textarea" :rows="3" placeholder="给审批人的提示文案" />
            </el-form-item>
            
            <el-button type="danger" @click="deleteSelectedNode" plain class="full-width" style="margin-top: 12px">
              删除选中节点
            </el-button>
          </el-form>
        </div>

        <div class="panel-block">
          <h3>测试运行</h3>
          <el-form label-position="top">
            <el-form-item label="输入初始问题 (User Query)">
              <el-input v-model="userQuery" type="textarea" :rows="4" placeholder="向智能体网络发起的初始目标任务" />
            </el-form-item>
            <el-button type="success" :loading="running" class="full-width" @click="runWorkflow">运行此流程</el-button>
          </el-form>
          <div class="run-meta" style="margin-top: 12px;">
            <div class="subtle">Task ID: {{ runningTaskId ?? '-' }}</div>
            <el-tag v-if="currentTaskStatus" :type="currentTaskStatus === 'FAILED' || currentTaskStatus === 'REJECTED' ? 'danger' : 'info'" style="margin-top: 8px;">
              {{ currentTaskStatus }}
            </el-tag>
          </div>
        </div>

        <div class="panel-block">
          <h3>JSON 预览</h3>
          <pre class="json-preview">{{ currentWorkflowJson }}</pre>
        </div>
      </div>
    </div>
  </section>
</template>









