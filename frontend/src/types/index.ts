export type MessageType = 'LLM' | 'USER' | 'TOOL'
export type TaskStatus = 'PENDING' | 'RUNNING' | 'AWAITING_APPROVAL' | 'COMPLETED' | 'REJECTED' | 'FAILED'
export type WorkflowNodeType = 'agent' | 'tool' | 'approval' | 'end'
export type ApprovalStatus = 'PENDING' | 'APPROVED' | 'REJECTED'
export type ToolRuntime = 'builtin' | 'custom_python'

export interface Agent {
  id: number
  name: string
  persona_prompt: string
  tool_names: string
}

export interface ToolDefinition {
  id: number
  name: string
  description: string
  runtime: ToolRuntime
  code: string
  enabled: boolean
}

export interface Task {
  id: number
  user_query: string
  status: TaskStatus
  workflow_definition_id?: number | null
}

export interface Message {
  id: number
  task_id: number
  sender_agent_id: number | null
  content: string
  type: MessageType
  created_at: string
  input_tokens: number
  output_tokens: number
  latency_ms: number
  call_metadata: string
}

export interface WorkflowDefinition {
  id: number
  name: string
  description: string
  graph_json: string
}

export interface WorkflowNodeData {
  label: string
  kind: WorkflowNodeType
  agentId?: number | null
  toolName?: string
  approvalPrompt?: string
}

export interface WorkflowCanvasNode {
  id: string
  type: WorkflowNodeType
  position: { x: number; y: number }
  data: WorkflowNodeData
}

export interface WorkflowCanvasEdge {
  id: string
  source: string
  target: string
}

export interface CreateAgentPayload {
  name: string
  persona_prompt: string
  tool_names: string
}

export interface CreateToolPayload {
  name: string
  description: string
  runtime: ToolRuntime
  code: string
  enabled: boolean
}

export interface UpdateToolPayload {
  name?: string
  description?: string
  runtime?: ToolRuntime
  code?: string
  enabled?: boolean
}

export interface CreateTaskPayload {
  user_query: string
  status?: TaskStatus
}

export interface CreateWorkflowDefinitionPayload {
  name: string
  description: string
  graph_json: string
}

export interface UpdateWorkflowDefinitionPayload {
  name?: string
  description?: string
  graph_json?: string
}

export interface RunWorkflowRequest {
  user_query: string
}

export interface ApprovalSummary {
  approval_id: number
  task_id: number
  workflow_definition_id: number
  workflow_name: string
  node_id: string
  approval_prompt: string
  thread_id: string
  task_status: TaskStatus
  user_query: string
  created_at: string
  state_json: string
}

export interface ApprovalDecisionRequest {
  approved: boolean
  comment: string
}

export interface TraceSpan {
  id: number
  label: string
  node_id: string
  node_type: string
  call_kind: string
  start_ms: number
  duration_ms: number
  input_tokens: number
  output_tokens: number
  latency_ms: number
  call_metadata: string
  parent_nodes: string[]
  created_at: string
}
