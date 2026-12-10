import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { ProtectedRoute } from './components/ProtectedRoute'
import { AuthProvider } from './context/AuthContext'
import { InventoryPage } from './pages/InventoryPage'
import { LoginPage } from './pages/LoginPage'
import { ScanPage } from './pages/ScanPage'
import { LiveTrackPage } from './pages/LiveTrackPage'
import { NotificationsPage } from './pages/NotificationsPage'
import { RecipesPage } from './pages/RecipesPage'
import { SettingsPage } from './pages/ShellPages'

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route element={<Layout />}>
              <Route index element={<InventoryPage />} />
              <Route path="inventory" element={<Navigate to="/" replace />} />
              <Route path="scan" element={<ScanPage />} />
              <Route path="live" element={<LiveTrackPage />} />
              <Route path="recipes" element={<RecipesPage />} />
              <Route path="notifications" element={<NotificationsPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
