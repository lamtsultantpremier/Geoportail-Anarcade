import { Moon, Sun } from 'lucide-react'
import { useTheme } from '../lib/theme'

export default function ThemeToggle() {
  const { theme, toggle } = useTheme()
  const dark = theme === 'dark'
  return (
    <button onClick={toggle} aria-label={dark ? 'Passer au thème clair' : 'Passer au thème sombre'}
      title={dark ? 'Thème clair' : 'Thème sombre'}
      className="grid size-10 place-items-center rounded-xl border border-line bg-white text-ink shadow-sm transition hover:bg-canvas">
      {dark ? <Sun size={20} /> : <Moon size={20} />}
    </button>
  )
}