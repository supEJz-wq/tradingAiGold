import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import TerminalLayout from './layouts/TerminalLayout'

// Phase 10: route-level code splitting keeps the initial bundle small.
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage'))
const BacktestingPage = lazy(() => import('./pages/BacktestingPage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const DemoTradingPage = lazy(() => import('./pages/DemoTradingPage'))
const MarketAnalysisPage = lazy(() => import('./pages/MarketAnalysisPage'))
const NewsPage = lazy(() => import('./pages/NewsPage'))
const SecondBrainPage = lazy(() => import('./pages/SecondBrainPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const SignalsPage = lazy(() => import('./pages/SignalsPage'))
const TrainingPage = lazy(() => import('./pages/TrainingPage'))

function RouteFallback() {
  return (
    <div className="flex items-center justify-center p-10 text-sm text-slate-400">
      Loading…
    </div>
  )
}

export function AppRoutes() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        <Route element={<TerminalLayout />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/market-analysis" element={<MarketAnalysisPage />} />
          <Route path="/training" element={<TrainingPage />} />
          <Route path="/backtesting" element={<BacktestingPage />} />
          <Route path="/signals" element={<SignalsPage />} />
          <Route path="/news" element={<NewsPage />} />
          <Route path="/second-brain" element={<SecondBrainPage />} />
          <Route path="/demo-trading" element={<DemoTradingPage />} />
          <Route path="/analytics" element={<AnalyticsPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </Suspense>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  )
}
