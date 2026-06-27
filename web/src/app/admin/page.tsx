'use client'
import { useEffect, useState, useCallback } from 'react'
import { supabase, type SubscriptionRequest, type Profile } from '@/lib/supabase'
import { buildWhatsAppUrl, PLANS } from '@/lib/whatsapp'

const ADMIN_EMAIL = 'admin@gestureos.app' // Cambiar por tu email real

type Tab = 'requests' | 'users'

function StatusBadge({ status }: { status: string }) {
  const m: Record<string, string> = {
    pending:   'badge-pending',
    contacted: 'badge-pending',
    paid:      'badge-active',
    activated: 'badge-active',
    rejected:  'badge-expired',
  }
  const labels: Record<string, string> = {
    pending:   'Pendiente',
    contacted: 'Contactado',
    paid:      'Pagado',
    activated: 'Activado',
    rejected:  'Rechazado',
  }
  return <span className={`badge ${m[status] || 'badge-cancelled'}`}>{labels[status] || status}</span>
}

// ── Modal de activación manual ────────────────────────────────────────────────
function ActivateModal({
  user,
  onClose,
  onActivated,
}: {
  user: Profile
  onClose: () => void
  onActivated: () => void
}) {
  const [plan,  setPlan]  = useState<string>('pro')
  const [days,  setDays]  = useState(30)
  const [notes, setNotes] = useState('')
  const [ref,   setRef]   = useState('')
  const [busy,  setBusy]  = useState(false)
  const [ok,    setOk]    = useState(false)

  async function activate() {
    setBusy(true)
    const { error } = await supabase.rpc('activate_plan', {
      p_user_id: user.id,
      p_plan:    plan,
      p_days:    days,
      p_notes:   `Ref: ${ref} | ${notes}`.trim(),
    })
    if (!error) {
      // Marcar el request como activado si existe
      await supabase
        .from('subscription_requests')
        .update({ status: 'activated', payment_reference: ref, admin_notes: notes, activated_at: new Date().toISOString() })
        .eq('email', user.email)
        .eq('status', 'paid')
      setOk(true)
      onActivated()
    }
    setBusy(false)
  }

  if (ok) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4" style={{ background: 'rgba(0,0,0,0.7)' }}>
        <div className="glass rounded-3xl p-8 max-w-sm w-full text-center">
          <div className="text-5xl mb-3">✅</div>
          <h3 className="font-display text-xl font-bold mb-2">¡Plan activado!</h3>
          <p style={{ color: 'var(--c-text-2)' }} className="mb-5">{user.email} ahora tiene plan <strong>{plan}</strong> por {days} días.</p>
          <button onClick={onClose} className="btn btn-primary w-full">Cerrar</button>
        </div>
      </div>
    )
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" style={{ background: 'rgba(0,0,0,0.7)' }}>
      <div className="glass rounded-3xl p-8 max-w-md w-full">
        <h3 className="font-display text-xl font-bold mb-1">Activar plan para:</h3>
        <p className="text-sm mb-5" style={{ color: 'var(--c-text-2)' }}>{user.email}</p>

        <div className="flex flex-col gap-4">
          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Plan</label>
            <select
              value={plan}
              onChange={e => setPlan(e.target.value)}
              className="input"
            >
              <option value="basic">Básico — $9.99/mes</option>
              <option value="pro">Pro — $24.99/mes</option>
              <option value="enterprise">Empresa — $79.99/mes</option>
            </select>
          </div>

          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Días de acceso</label>
            <input
              type="number"
              value={days}
              onChange={e => setDays(Number(e.target.value))}
              min={1}
              max={365}
              className="input"
            />
          </div>

          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Referencia de pago</label>
            <input
              type="text"
              value={ref}
              onChange={e => setRef(e.target.value)}
              placeholder="Nro de confirmación, captura, etc."
              className="input"
            />
          </div>

          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Notas internas (opcional)</label>
            <textarea
              value={notes}
              onChange={e => setNotes(e.target.value)}
              placeholder="Método de pago, observaciones..."
              className="input"
              rows={2}
            />
          </div>
        </div>

        <div className="flex gap-3 mt-6">
          <button onClick={onClose} className="btn btn-ghost flex-1">Cancelar</button>
          <button onClick={activate} disabled={busy} className="btn btn-primary flex-1">
            {busy ? 'Activando...' : '✓ Activar ahora'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ── Admin Page ────────────────────────────────────────────────────────────────
export default function AdminPage() {
  const [tab,      setTab]      = useState<Tab>('requests')
  const [requests, setRequests] = useState<SubscriptionRequest[]>([])
  const [users,    setUsers]    = useState<Profile[]>([])
  const [loading,  setLoading]  = useState(true)
  const [isAdmin,  setIsAdmin]  = useState(false)
  const [activating, setActivating] = useState<Profile | null>(null)
  const [search,   setSearch]   = useState('')

  // Verificar que es admin
  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      if (data.user?.email === ADMIN_EMAIL) {
        setIsAdmin(true)
        loadData()
      } else {
        setLoading(false)
      }
    })
  }, [])

  const loadData = useCallback(async () => {
    setLoading(true)
    const [reqRes, usrRes] = await Promise.all([
      supabase.from('subscription_requests').select('*').order('created_at', { ascending: false }),
      supabase.from('profiles').select('*').order('created_at', { ascending: false }),
    ])
    if (reqRes.data) setRequests(reqRes.data)
    if (usrRes.data) setUsers(usrRes.data)
    setLoading(false)
  }, [])

  async function updateRequestStatus(id: string, status: string) {
    await supabase.from('subscription_requests').update({ status }).eq('id', id)
    loadData()
  }

  if (!isAdmin && !loading) {
    return (
      <div className="min-h-screen hero-bg flex items-center justify-center pt-20">
        <div className="glass rounded-3xl p-10 text-center max-w-sm">
          <div className="text-4xl mb-3">🔒</div>
          <h2 className="font-display text-xl font-bold mb-2">Acceso restringido</h2>
          <p style={{ color: 'var(--c-text-2)' }}>Esta área es solo para administradores.</p>
        </div>
      </div>
    )
  }

  const filteredUsers    = users.filter(u =>
    u.email.includes(search) || (u.full_name || '').toLowerCase().includes(search.toLowerCase())
  )
  const filteredRequests = requests.filter(r =>
    r.email.includes(search) || r.plan_requested.includes(search)
  )

  return (
    <div className="min-h-screen hero-bg pt-20">
      {activating && (
        <ActivateModal
          user={activating}
          onClose={() => setActivating(null)}
          onActivated={loadData}
        />
      )}

      <div className="container-page py-8">

        {/* Header */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-8">
          <div>
            <h1 className="font-display text-3xl font-bold">Admin Panel 🛡️</h1>
            <p className="text-sm mt-1" style={{ color: 'var(--c-text-3)' }}>
              Gestión de suscripciones y usuarios
            </p>
          </div>
          <div className="flex gap-3">
            <div
              className="glass rounded-xl px-4 py-2 text-sm"
              style={{ color: 'var(--c-text-2)' }}
            >
              📩 Solicitudes pendientes:{' '}
              <strong style={{ color: '#f59e0b' }}>
                {requests.filter(r => r.status === 'pending').length}
              </strong>
            </div>
            <button onClick={loadData} className="btn btn-ghost text-sm">↺ Actualizar</button>
          </div>
        </div>

        {/* Search */}
        <input
          type="text"
          placeholder="Buscar por email, nombre o plan..."
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="input mb-6 max-w-md"
        />

        {/* Tabs */}
        <div className="flex gap-2 mb-6">
          {(['requests', 'users'] as const).map(t => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className="btn btn-ghost text-sm"
              style={tab === t ? { background: 'var(--c-primary)', color: '#fff' } : {}}
            >
              {t === 'requests' ? `📩 Solicitudes (${requests.length})` : `👥 Usuarios (${users.length})`}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="text-center py-20" style={{ color: 'var(--c-text-3)' }}>Cargando...</div>
        ) : tab === 'requests' ? (

          /* ── SOLICITUDES ─────────────────────────────────────────────── */
          <div className="flex flex-col gap-3">
            {filteredRequests.length === 0 && (
              <div className="glass rounded-2xl p-10 text-center" style={{ color: 'var(--c-text-3)' }}>
                No hay solicitudes.
              </div>
            )}
            {filteredRequests.map(req => (
              <div key={req.id} className="glass rounded-2xl p-5">
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div className="flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold">{req.email}</span>
                      <StatusBadge status={req.status} />
                      <span className="text-sm" style={{ color: 'var(--c-primary)' }}>
                        Plan {req.plan_requested} — ${req.price_usd}
                      </span>
                    </div>
                    {req.whatsapp_phone && (
                      <p className="text-xs mt-1" style={{ color: 'var(--c-text-3)' }}>
                        📱 {req.whatsapp_phone}
                      </p>
                    )}
                    <p className="text-xs mt-0.5" style={{ color: 'var(--c-text-3)' }}>
                      {new Date(req.created_at).toLocaleString('es-VE')}
                    </p>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-2 flex-wrap">
                    {req.whatsapp_phone && (
                      <a
                        href={`https://wa.me/${req.whatsapp_phone.replace(/\D/g, '')}?text=${encodeURIComponent(`Hola ${req.email}! Recibimos tu solicitud del plan ${req.plan_requested}. Vamos a coordinar tu pago.`)}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn btn-wa text-sm py-2 px-4"
                      >
                        Responder WA
                      </a>
                    )}

                    {req.status !== 'activated' && (
                      <select
                        value={req.status}
                        onChange={e => updateRequestStatus(req.id, e.target.value)}
                        className="input py-2 px-3 text-sm"
                        style={{ width: 'auto' }}
                      >
                        <option value="pending">Pendiente</option>
                        <option value="contacted">Contactado</option>
                        <option value="paid">Pagado</option>
                        <option value="activated">Activado</option>
                        <option value="rejected">Rechazado</option>
                      </select>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>

        ) : (

          /* ── USUARIOS ────────────────────────────────────────────────── */
          <div className="flex flex-col gap-3">
            {filteredUsers.length === 0 && (
              <div className="glass rounded-2xl p-10 text-center" style={{ color: 'var(--c-text-3)' }}>
                No hay usuarios.
              </div>
            )}
            {filteredUsers.map(u => {
              const expires = u.plan_expires_at
                ? Math.max(0, Math.ceil((new Date(u.plan_expires_at).getTime() - Date.now()) / 86400000))
                : null
              return (
                <div key={u.id} className="glass rounded-2xl p-5">
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                    <div className="flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-semibold">{u.email}</span>
                        <span className="badge badge-pending capitalize">{u.plan}</span>
                        <span className={`badge ${u.plan_status === 'active' ? 'badge-active' : 'badge-pending'}`}>
                          {u.plan_status}
                        </span>
                        {expires !== null && (
                          <span className="text-xs" style={{ color: expires < 5 ? '#ef4444' : 'var(--c-text-3)' }}>
                            {expires} días restantes
                          </span>
                        )}
                      </div>
                      {u.full_name && <p className="text-xs mt-0.5" style={{ color: 'var(--c-text-3)' }}>{u.full_name}</p>}
                      <p className="text-xs" style={{ color: 'var(--c-text-3)' }}>
                        Registrado: {new Date(u.created_at).toLocaleDateString('es-VE')}
                      </p>
                    </div>

                    <div className="flex gap-2">
                      {u.whatsapp_phone && (
                        <a
                          href={`https://wa.me/${u.whatsapp_phone.replace(/\D/g, '')}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn btn-ghost text-sm py-2 px-3"
                          title="Contactar por WhatsApp"
                        >
                          📱
                        </a>
                      )}
                      <button
                        onClick={() => setActivating(u)}
                        className="btn btn-primary text-sm py-2 px-4"
                      >
                        Activar / Cambiar plan
                      </button>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
