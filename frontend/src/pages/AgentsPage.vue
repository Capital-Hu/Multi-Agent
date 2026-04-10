<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { createTool, fetchTools, seedTools, updateTool } from '../api'
import { useAgentStore } from '../stores/agentStore'
import type { ToolDefinition } from '../types'

const agentStore = useAgentStore()

const tools = ref<ToolDefinition[]>([])
const toolsLoading = ref(false)

const loadTools = async () => {
  toolsLoading.value = true
  try {
    let fetched = await fetchTools()
    if (!fetched.length) {
      await seedTools()
      fetched = await fetchTools()
    }
    tools.value = fetched
  } catch {
    tools.value = []
    ElMessage.error('工具列表加载失败，请检查后端 /tools 接口')
  } finally {
    toolsLoading.value = false
  }
}

agentStore.loadAgents()
loadTools()

const dialogVisible = ref(false)
const form = reactive({
  name: '',
  persona_prompt: '',
  selectedTools: [] as string[],
})
const formLoading = ref(false)

const customToolVisible = ref(false)
const toolFormLoading = ref(false)
const toolForm = reactive({
  name: '',
  description: '',
  code: 'def run_tool(input_text, tool_config, context):\n    # 返回字符串结果\n    return f"custom-tool received: {input_text}"\n',
})

const selectableTools = computed(() => tools.value)

const onCreateAgent = async () => {
  if (!form.name.trim() || !form.persona_prompt.trim()) {
    ElMessage.warning('请填写代理名称和 persona prompt')
    return
  }

  formLoading.value = true
  try {
    await agentStore.addAgent({
      name: form.name.trim(),
      persona_prompt: form.persona_prompt.trim(),
      tool_names: form.selectedTools.join(','),
    })
    ElMessage.success('代理创建成功')
    dialogVisible.value = false
    form.name = ''
    form.persona_prompt = ''
    form.selectedTools = []
  } catch (error) {
    ElMessage.error('代理创建失败，请检查后端服务')
  } finally {
    formLoading.value = false
  }
}

const onCreateCustomTool = async () => {
  if (!toolForm.name.trim()) {
    ElMessage.warning('请输入工具名称')
    return
  }
  if (!toolForm.code.trim()) {
    ElMessage.warning('请输入工具代码')
    return
  }

  toolFormLoading.value = true
  try {
    await createTool({
      name: toolForm.name.trim(),
      description: toolForm.description.trim(),
      runtime: 'custom_python',
      code: toolForm.code,
      enabled: true,
    })
    await loadTools()
    customToolVisible.value = false
    toolForm.name = ''
    toolForm.description = ''
    toolForm.code = 'def run_tool(input_text, tool_config, context):\n    # 返回字符串结果\n    return f"custom-tool received: {input_text}"\n'
    ElMessage.success('自定义工具创建成功')
  } catch {
    ElMessage.error('创建失败，可能是名称重复或代码无效')
  } finally {
    toolFormLoading.value = false
  }
}

const onToggleToolEnabled = async (tool: ToolDefinition, value: boolean) => {
  try {
    await updateTool(tool.id, { enabled: value })
    tool.enabled = value
  } catch {
    tool.enabled = !value
    ElMessage.error('更新工具状态失败')
  }
}
</script>

<template>
  <section class="page-card">
    <header class="page-header">
      <h2>代理管理</h2>
      <div style="display: flex; gap: 8px">
        <el-button @click="customToolVisible = true">新建自定义工具</el-button>
        <el-button type="primary" @click="dialogVisible = true">新建代理</el-button>
      </div>
    </header>

    <el-table :data="agentStore.items" stripe v-loading="agentStore.loading">
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column prop="name" label="名称" width="220" />
      <el-table-column prop="persona_prompt" label="Persona Prompt" min-width="340" show-overflow-tooltip />
      <el-table-column prop="tool_names" label="已绑定工具" min-width="240" show-overflow-tooltip />
    </el-table>

    <div style="height: 18px"></div>

    <h3 style="margin: 0 0 12px 0">工具列表</h3>
    <el-table :data="tools" stripe v-loading="toolsLoading">
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column prop="name" label="名称" min-width="180" />
      <el-table-column prop="runtime" label="类型" width="140" />
      <el-table-column prop="description" label="描述" min-width="280" show-overflow-tooltip />
      <el-table-column label="启用" width="100">
        <template #default="scope">
          <el-switch
            :model-value="scope.row.enabled"
            @change="(value: boolean) => onToggleToolEnabled(scope.row, value)"
          />
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" title="创建新代理" width="560">
      <el-form label-position="top">
        <el-form-item label="代理名称">
          <el-input v-model="form.name" placeholder="例如：Planner" />
        </el-form-item>
        <el-form-item label="Persona Prompt">
          <el-input
            v-model="form.persona_prompt"
            type="textarea"
            :rows="4"
            placeholder="定义该 Agent 的角色与输出风格"
          />
        </el-form-item>
        <el-form-item label="绑定工具（可多选）">
          <el-select v-model="form.selectedTools" multiple filterable placeholder="请选择工具" style="width: 100%">
            <el-option
              v-for="tool in selectableTools"
              :key="tool.id"
              :label="`${tool.name} (${tool.runtime})${tool.enabled ? '' : ' - 已禁用'}`"
              :value="tool.name"
              :disabled="!tool.enabled"
            />
          </el-select>
          <div v-if="!toolsLoading && !tools.length" class="subtle" style="margin-top: 6px;">
            当前没有可用工具，请先在下方“工具列表”确认或创建。
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="formLoading" @click="onCreateAgent">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="customToolVisible" title="创建自定义工具" width="680">
      <el-form label-position="top">
        <el-form-item label="工具名称">
          <el-input v-model="toolForm.name" placeholder="例如: summarize_markdown" />
        </el-form-item>
        <el-form-item label="工具描述">
          <el-input v-model="toolForm.description" placeholder="描述这个工具做什么" />
        </el-form-item>
        <el-form-item label="Python 代码">
          <el-input v-model="toolForm.code" type="textarea" :rows="12" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="customToolVisible = false">取消</el-button>
        <el-button type="primary" :loading="toolFormLoading" @click="onCreateCustomTool">创建工具</el-button>
      </template>
    </el-dialog>
  </section>
</template>
