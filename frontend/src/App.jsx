import { createContext, useContext, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { Toast } from './components/ui'
import Dashboard from './pages/Dashboard'
import Review from './pages/Review'
import Profile from './pages/Profile'
import Search from './pages/Search'
import BlockList from './pages/BlockList'
import Settings from './pages/Settings'
import Logs from './pages/Logs'

const ToastCtx = createContext(() => {})
export const useToast = () => useContext(ToastCtx)

const NAV = [
  ['/', 'Dashboard'],
  ['/review', 'Needs Review'],
  ['/search', 'Search & Queue'],
  ['/profile', 'Profile & Q&A'],
  ['/blocklist', 'Block List'],
  ['/settings', 'Settings'],
  ['/logs', 'Activity Log'],
]

export default function App() {
  const [toast, setToast] = useState(null)
  const notify = (msg, type = 'info') => setToast({ msg, type, at: Date.now() })
  return (
    <ToastCtx.Provider value={notify}>
      <div className="flex min-h-screen">
        <aside className="w-56 shrink-0 border-r border-slate-200 bg-white">
          <div className="px-5 py-5">
            <div className="text-lg font-bold text-indigo-600">✈ JobPilot</div>
            <div className="text-xs text-slate-400">local · private</div>
          </div>
          <nav className="flex flex-col gap-0.5 px-3">
            {NAV.map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={({ isActive }) =>
                  `rounded-lg px-3 py-2 text-sm ${isActive ? 'bg-indigo-50 font-medium text-indigo-700' : 'text-slate-600 hover:bg-slate-50'}`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
        </aside>
        <main className="min-w-0 flex-1 p-8">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/review" element={<Review />} />
            <Route path="/search" element={<Search />} />
            <Route path="/profile" element={<Profile />} />
            <Route path="/blocklist" element={<BlockList />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/logs" element={<Logs />} />
          </Routes>
        </main>
      </div>
      <Toast toast={toast} onClose={() => setToast(null)} />
    </ToastCtx.Provider>
  )
}
