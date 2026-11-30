import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import TerminalLayout from './layouts/TerminalLayout'
import AnalyticsPage from './pages/AnalyticsPage'
import BacktestingPage from './pages/BacktestingPage'
import DashboardPage from './pages/DashboardPage'
import DemoTradingPage from './pages/DemoTradingPage'
import MarketAnalysisPage from './pages/MarketAnalysisPage'
import SettingsPage from './pages/SettingsPage'
import SignalsPage from './pages/SignalsPage'
import TrainingPage from './pages/TrainingPage'

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<TerminalLayout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/market-analysis" element={<MarketAnalysisPage />} />
        <Route path="/training" element={<TrainingPage />} />
        <Route path="/backtesting" element={<BacktestingPage />} />
        <Route path="/signals" element={<SignalsPage />} />
        <Route path="/demo-trading" element={<DemoTradingPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  )
}
