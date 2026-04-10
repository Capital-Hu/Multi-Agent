import { defineStore } from 'pinia'
import { createAgent, fetchAgents } from '../api'
import type { Agent, CreateAgentPayload } from '../types'

interface AgentState {
  items: Agent[]
  loading: boolean
}

export const useAgentStore = defineStore('agent', {
  state: (): AgentState => ({
    items: [],
    loading: false,
  }),
  actions: {
    async loadAgents() {
      this.loading = true
      try {
        this.items = await fetchAgents()
      } finally {
        this.loading = false
      }
    },
    async addAgent(payload: CreateAgentPayload) {
      const created = await createAgent(payload)
      this.items.push(created)
      this.items.sort((a, b) => a.id - b.id)
    },
  },
})
