import { createRouter, createWebHistory } from 'vue-router'

import AgentsPage from '../pages/AgentsPage.vue'
import ApprovalsPage from '../pages/Approvals.vue'
import WorkflowCanvas from '../pages/WorkflowCanvas.vue'
import WorkflowPage from '../pages/WorkflowPage.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      redirect: '/agents',
    },
    {
      path: '/agents',
      name: 'agents',
      component: AgentsPage,
    },
    {
      path: '/workflow',
      name: 'workflow',
      component: WorkflowPage,
    },
    {
      path: '/workflow-canvas',
      name: 'workflow-canvas',
      component: WorkflowCanvas,
    },
    {
      path: '/approvals',
      name: 'approvals',
      component: ApprovalsPage,
    },
  ],
})

export default router
