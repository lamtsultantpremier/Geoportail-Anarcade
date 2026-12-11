import { create } from 'zustand'

const KEY = 'geoportail.theme'
type Theme = 'light' | 'dark'

const initial = (): Theme => {
  try {
    const s = localStorage.getItem(KEY)
    if (s === 'dark' || s === 'light') return s
  } catch { /* ignoré */ }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

const apply = (t: Theme) => document.documentElement.classList.toggle('dark', t === 'dark')

export const useTheme = create<{ theme: Theme; toggle: () => void }>((set, get) => {
  const t = initial()
  apply(t)
  return {
    theme: t,
    toggle: () => {
      const next: Theme = get().theme === 'dark' ? 'light' : 'dark'
      try { localStorage.setItem(KEY, next) } catch { /* ignoré */ }
      apply(next)
      set({ theme: next })
    },
  }
})