<script setup lang="ts">
import { computed } from 'vue'
import { Handle, Position, type NodeProps } from '@vue-flow/core'

const props = defineProps<NodeProps>()

const themeClass = computed(() => {
  const kind = (props.data as { kind?: string } | undefined)?.kind
  if (kind === 'agent') return 'node-agent'
  if (kind === 'tool') return 'node-tool'
  if (kind === 'approval') return 'node-approval'
  return 'node-end'
})

const nodeKind = computed(() => String((props.data as { kind?: string } | undefined)?.kind || 'node').toUpperCase())
const nodeLabel = computed(() => String((props.data as { label?: string } | undefined)?.label || 'Node'))
const nodeAgentId = computed(() => (props.data as { agentId?: number | null } | undefined)?.agentId)
const nodeToolName = computed(() => (props.data as { toolName?: string } | undefined)?.toolName)
const nodeApprovalPrompt = computed(() => (props.data as { approvalPrompt?: string } | undefined)?.approvalPrompt)
</script>

<template>
  <div class="workflow-node" :class="themeClass">
    <Handle type="target" :position="Position.Top" />
    <div class="workflow-node-kind">{{ nodeKind }}</div>
    <div class="workflow-node-label">{{ nodeLabel }}</div>
    <div v-if="nodeAgentId" class="workflow-node-sub">Agent ID: {{ nodeAgentId }}</div>
    <div v-if="nodeToolName" class="workflow-node-sub">Tool: {{ nodeToolName }}</div>
    <div v-if="nodeApprovalPrompt" class="workflow-node-sub">{{ nodeApprovalPrompt }}</div>
    <Handle type="source" :position="Position.Bottom" />
  </div>
</template>
