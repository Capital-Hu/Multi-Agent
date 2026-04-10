import { apiClient } from './client'
import type {
  Agent,
  CreateToolPayload,
  CreateAgentPayload,
  CreateTaskPayload,
  CreateWorkflowDefinitionPayload,
  ApprovalDecisionRequest,
  ApprovalSummary,
  Message,
  RunWorkflowRequest,
  Task,
  TraceSpan,
  ToolDefinition,
  UpdateToolPayload,
  UpdateWorkflowDefinitionPayload,
  WorkflowDefinition,
} from '../types'

export const fetchAgents = async (): Promise<Agent[]> => {
  const { data } = await apiClient.get<Agent[]>('/agents/')
  return data
}

export const createAgent = async (payload: CreateAgentPayload): Promise<Agent> => {
  const { data } = await apiClient.post<Agent>('/agents/', payload)
  return data
}

export const fetchTools = async (): Promise<ToolDefinition[]> => {
  const { data } = await apiClient.get<ToolDefinition[]>('/tools/')
  return data
}

export const seedTools = async (): Promise<{ ok: boolean }> => {
  const { data } = await apiClient.post<{ ok: boolean }>('/tools/seed')
  return data
}

export const createTool = async (payload: CreateToolPayload): Promise<ToolDefinition> => {
  const { data } = await apiClient.post<ToolDefinition>('/tools/', payload)
  return data
}

export const updateTool = async (toolId: number, payload: UpdateToolPayload): Promise<ToolDefinition> => {
  const { data } = await apiClient.put<ToolDefinition>(`/tools/${toolId}`, payload)
  return data
}

export const deleteTool = async (toolId: number): Promise<{ ok: boolean }> => {
  const { data } = await apiClient.delete<{ ok: boolean }>(`/tools/${toolId}`)
  return data
}

export const createTask = async (payload: CreateTaskPayload): Promise<Task> => {
  const { data } = await apiClient.post<Task>('/tasks/', payload)
  return data
}

export const runTask = async (taskId: number, orderedAgentIds: number[]): Promise<void> => {
  await apiClient.post(`/tasks/${taskId}/run`, { ordered_agent_ids: orderedAgentIds })
}

export const fetchTask = async (taskId: number): Promise<Task> => {
  const { data } = await apiClient.get<Task>(`/tasks/${taskId}`)
  return data
}

export const fetchTasks = async (): Promise<Task[]> => {
  const { data } = await apiClient.get<Task[]>('/tasks/')
  return data
}

export const fetchTaskMessages = async (taskId: number): Promise<Message[]> => {
  const { data } = await apiClient.get<Message[]>(`/tasks/${taskId}/messages`)
  return data
}

export const fetchWorkflowDefinitions = async (): Promise<WorkflowDefinition[]> => {
  const { data } = await apiClient.get<WorkflowDefinition[]>('/workflows/')
  return data
}

export const createWorkflowDefinition = async (
  payload: CreateWorkflowDefinitionPayload,
): Promise<WorkflowDefinition> => {
  const { data } = await apiClient.post<WorkflowDefinition>('/workflows/', payload)
  return data
}

export const updateWorkflowDefinition = async (
  workflowId: number,
  payload: UpdateWorkflowDefinitionPayload,
): Promise<WorkflowDefinition> => {
  const { data } = await apiClient.put<WorkflowDefinition>(`/workflows/${workflowId}`, payload)
  return data
}

export const runWorkflowDefinition = async (
  workflowId: number,
  payload: RunWorkflowRequest,
): Promise<{ ok: boolean; task_id: number; workflow_definition_id: number }> => {
  const { data } = await apiClient.post(`/workflows/${workflowId}/run`, payload)
  return data
}

export const fetchPendingApprovals = async (): Promise<ApprovalSummary[]> => {
  const { data } = await apiClient.get<ApprovalSummary[]>('/approvals/pending')
  return data
}

export const fetchApprovalDetail = async (approvalId: number): Promise<ApprovalSummary> => {
  const { data } = await apiClient.get<ApprovalSummary>(`/approvals/${approvalId}`)
  return data
}

export const decideApproval = async (
  approvalId: number,
  payload: ApprovalDecisionRequest,
): Promise<{ ok: boolean; approval_id: number; approved: boolean }> => {
  const { data } = await apiClient.post(`/approvals/${approvalId}/decision`, payload)
  return data
}

export const fetchTaskTrace = async (taskId: number): Promise<TraceSpan[]> => {
  const { data } = await apiClient.get<TraceSpan[]>(`/tasks/${taskId}/trace`)
  return data
}
