'use client'
import { useState } from 'react'
import { supabase } from '@/lib/supabase'
import Link from 'next/link'
import { useRouter } from 'next/navigation'

export default function AuthPage() {
  const router   = useRouter()
  const [mode,   setMode]   = useState<'login' | 'register'>('login')
  const [email,  setEmail]  = useState('')
  const [pass,   setPass]   = useState('')
  const [name,   setName]   = useState('')
  const [phone,  setPhone]  = useState('')
  const [loading, setLoading] = useState(false)
  const [error,  setError]  = useState<string | null>(null)
  const [done,   setDone]   = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError(null)

    if (mode === 'register') {
      const { error: err } = await supabase.auth.signUp({
        email,
        password: pass,
        options: {
          data: {
            full_name:      name,
            whatsapp_phone: phone,
          },
        },
      })
      if (err) { setError(err.message); setLoading(false); return }
      setDone(true)
    } else {
      const { error: err } = await supabase.auth.signInWithPassword({ email, password: pass })
      if (err) { setError(err.message); setLoading(false); return }
      router.push('/dashboard')
    }
    setLoading(false)
  }

  if (done) {
    return (
      <div className="min-h-screen flex items-center justify-center hero-bg pt-16">
        <div className="glass rounded-3xl p-10 max-w-md w-full text-center mx-4">
          <div className="text-5xl mb-4">✅</div>
          <h2 className="font-display text-2xl font-bold mb-3">¡Cuenta creada!</h2>
          <p style={{ color: 'var(--c-text-2)' }} className="mb-6">
            Revisa tu correo <strong>{email}</strong> para confirmar tu cuenta.
            Luego podrás iniciar sesión y solicitar tu plan.
          </p>
          <button onClick={() => { setMode('login'); setDone(false) }} className="btn btn-primary w-full">
            Ir a iniciar sesión
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex items-center justify-center hero-bg pt-16">
      <div className="glass rounded-3xl p-8 md:p-10 max-w-md w-full mx-4"
           style={{ border: '1px solid var(--c-border)' }}>

        {/* Logo */}
        <div className="text-center mb-8">
          <Link href="/" className="inline-flex items-center gap-2">
            <span className="text-3xl">🖐️</span>
            <span className="font-display font-bold text-2xl text-gradient-primary">GestureOS</span>
          </Link>
        </div>

        {/* Tabs */}
        <div className="flex rounded-xl overflow-hidden mb-8"
             style={{ background: 'rgba(255,255,255,0.04)', border: '1px solid var(--c-border)' }}>
          {(['login', 'register'] as const).map(m => (
            <button
              key={m}
              onClick={() => { setMode(m); setError(null) }}
              className="flex-1 py-3 text-sm font-semibold transition-all"
              style={{
                background: mode === m ? 'var(--c-primary)' : 'transparent',
                color:      mode === m ? '#fff' : 'var(--c-text-2)',
              }}
            >
              {m === 'login' ? 'Iniciar sesión' : 'Crear cuenta'}
            </button>
          ))}
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          {mode === 'register' && (
            <>
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--c-text-2)' }}>
                  Nombre completo
                </label>
                <input
                  id="input-name"
                  type="text"
                  value={name}
                  onChange={e => setName(e.target.value)}
                  placeholder="Tu nombre"
                  required
                  className="input"
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--c-text-2)' }}>
                  WhatsApp (opcional, para activación rápida)
                </label>
                <input
                  id="input-phone"
                  type="tel"
                  value={phone}
                  onChange={e => setPhone(e.target.value)}
                  placeholder="+58 412 0000000"
                  className="input"
                />
              </div>
            </>
          )}

          <div>
            <label className="block text-sm font-medium mb-1" style={{ color: 'var(--c-text-2)' }}>
              Correo electrónico
            </label>
            <input
              id="input-email"
              type="email"
              value={email}
              onChange={e => setEmail(e.target.value)}
              placeholder="tu@correo.com"
              required
              className="input"
            />
          </div>

          <div>
            <label className="block text-sm font-medium mb-1" style={{ color: 'var(--c-text-2)' }}>
              Contraseña
            </label>
            <input
              id="input-password"
              type="password"
              value={pass}
              onChange={e => setPass(e.target.value)}
              placeholder="Mínimo 8 caracteres"
              required
              minLength={8}
              className="input"
            />
          </div>

          {error && (
            <div
              className="rounded-xl px-4 py-3 text-sm"
              style={{ background: 'rgba(239,68,68,0.1)', color: '#f87171', border: '1px solid rgba(239,68,68,0.2)' }}
            >
              {error}
            </div>
          )}

          <button
            id="btn-auth-submit"
            type="submit"
            disabled={loading}
            className="btn btn-primary w-full py-3 mt-2"
          >
            {loading ? 'Procesando...' : mode === 'login' ? 'Iniciar sesión' : 'Crear cuenta gratis'}
          </button>
        </form>

        <p className="text-xs text-center mt-6" style={{ color: 'var(--c-text-3)' }}>
          Al crear una cuenta aceptas nuestros términos de uso.
          Tu cuenta empieza en plan gratuito.
          Para actualizar, contáctanos por{' '}
          <a href={`https://wa.me/${process.env.NEXT_PUBLIC_WHATSAPP_NUMBER}`}
             target="_blank" rel="noopener noreferrer"
             style={{ color: 'var(--c-wa)' }}>
            WhatsApp
          </a>.
        </p>
      </div>
    </div>
  )
}
