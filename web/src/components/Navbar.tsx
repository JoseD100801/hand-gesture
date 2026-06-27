'use client'
import { useState, useEffect } from 'react'
import Link from 'next/link'
import { supabase } from '@/lib/supabase'

export function Navbar() {
  const [scrolled,  setScrolled]  = useState(false)
  const [user,      setUser]      = useState<any>(null)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 20)
    window.addEventListener('scroll', onScroll)
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => setUser(data.user))
  }, [])

  return (
    <nav className={`navbar ${scrolled ? 'scrolled' : ''}`}>
      <div className="container-page flex items-center justify-between py-4">

        {/* Logo */}
        <Link href="/" className="flex items-center gap-2 group">
          <div className="w-9 h-9 rounded-xl flex items-center justify-center text-lg"
               style={{ background: 'var(--g-primary)' }}>
            🖐️
          </div>
          <span className="font-display font-bold text-xl text-gradient-primary">
            GestureOS
          </span>
        </Link>

        {/* Links */}
        <div className="hidden md:flex items-center gap-6 text-sm"
             style={{ color: 'var(--c-text-2)' }}>
          <a href="/#features" className="hover:text-white transition-colors">Características</a>
          <a href="/#pricing"  className="hover:text-white transition-colors">Precios</a>
          <a href="/#gestures" className="hover:text-white transition-colors">Gestos</a>
          <a href="/#download" className="hover:text-white transition-colors">Descargar</a>
        </div>

        {/* CTA */}
        <div className="flex items-center gap-3">
          {user ? (
            <>
              <Link href="/dashboard" className="btn btn-ghost text-sm py-2 px-4">
                Dashboard
              </Link>
              <button
                onClick={() => supabase.auth.signOut()}
                className="btn btn-outline text-sm py-2 px-4"
              >
                Salir
              </button>
            </>
          ) : (
            <>
              <Link href="/auth" className="btn btn-outline text-sm py-2 px-4">
                Iniciar sesión
              </Link>
              <Link href="/#pricing" className="btn btn-primary text-sm py-2 px-4">
                Empezar gratis
              </Link>
            </>
          )}
        </div>
      </div>
    </nav>
  )
}
