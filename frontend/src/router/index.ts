import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import RestoreDashboard from '@/views/RestoreDashboard.vue'
import ReturnTraceView from '@/views/ReturnTraceView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/dashboard', name: 'dashboard', component: RestoreDashboard },
    { path: '/return-trace', name: 'return-trace', component: ReturnTraceView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
