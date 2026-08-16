import { NavLink } from 'react-router-dom'
import { Landmark, LayoutDashboard, Radio, FileText, LogOut } from 'lucide-react'
import { cn } from '../utils'
import { useAuth } from '../context/AuthContext'

const NAV_ITEMS = [
  { path: '/gov',         label: 'National Overview', icon: LayoutDashboard, end: true },
  { path: '/gov/field',   label: 'Live Field',        icon: Radio,           end: false },
  { path: '/gov/reports', label: 'Reports',           icon: FileText,        end: false },
]

export function GovSidebar() {
  const { username, logout } = useAuth()

  return (
    <aside className="flex flex-col h-full w-60 bg-[#0a0d14] border-r border-amber-500/10">
      <div className="flex items-center gap-3 px-5 py-5 border-b border-amber-500/10">
        <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-amber-400 to-yellow-600 flex items-center justify-center flex-shrink-0">
          <Landmark className="text-white" size={16} />
        </div>
        <div>
          <div className="font-bold text-white text-sm tracking-wide">MAAYAN</div>
          <div className="text-[10px] text-amber-400/70 tracking-widest uppercase">Administration</div>
        </div>
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map(({ path, label, icon: Icon, end }) => (
          <NavLink
            key={path}
            to={path}
            end={end}
            className={({ isActive }) => cn(
              'flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-all duration-200',
              isActive
                ? 'bg-amber-500/15 text-amber-300 border border-amber-500/20'
                : 'text-white/50 hover:text-white/80 hover:bg-white/[0.04]',
            )}
          >
            {({ isActive }) => (
              <>
                <Icon
                  size={18}
                  className={cn(isActive ? 'text-amber-300' : 'text-white/50', 'flex-shrink-0')}
                />
                <span>{label}</span>
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="px-5 py-4 border-t border-amber-500/10 space-y-2">
        {username && (
          <div className="text-[10px] text-white/40 text-center truncate">
            {username} · Government
          </div>
        )}
        <button
          onClick={logout}
          className="w-full flex items-center justify-center gap-2 text-[11px] text-white/40 hover:text-red-400 transition-colors py-1"
        >
          <LogOut size={12} />
          Sign Out
        </button>
        <div className="text-[10px] text-white/25 text-center">
          National Water Administration
        </div>
      </div>
    </aside>
  )
}
