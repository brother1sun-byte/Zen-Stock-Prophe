import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App, { AppErrorBoundary } from './App.jsx'
import AbcDailyPlan from './components/AbcDailyPlan.jsx'

const isAbcPlan = /^\/abc\/daily-plan\/?$/.test(window.location.pathname)
if (isAbcPlan) {
  document.title = 'ABC 日次計画 | Zen Stock Prophet Pro'
} else {
  const fonts = document.createElement('link')
  fonts.rel = 'stylesheet'
  fonts.href = 'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@500;700&display=swap'
  document.head.append(fonts)
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <AppErrorBoundary>
      {isAbcPlan ? <AbcDailyPlan /> : <App />}
    </AppErrorBoundary>
  </StrictMode>,
)
