'use client'
import { useEffect, useState, useRef, useCallback } from 'react'
import { supabase, getProfile, isPlanActive, type Profile, type Presentation } from '@/lib/supabase'
import { buildWhatsAppUrl, PLANS }  from '@/lib/whatsapp'
import { useRouter } from 'next/navigation'
import Link from 'next/link'

interface MediaFile {
  id: string
  presentation_id: string
  user_id: string
  name: string
  storage_path: string
  file_url?: string
  mime_type?: string
  size_bytes: number
  sort_order: number
  created_at: string
}

// ── Badge de estado de plan ────────────────────────────────────────────────────
function PlanBadge({ status }: { status: string }) {
  const map: Record<string, { label: string; cls: string }> = {
    active:    { label: 'Activo',    cls: 'badge-active' },
    pending:   { label: 'Pendiente', cls: 'badge-pending' },
    expired:   { label: 'Expirado',  cls: 'badge-expired' },
    cancelled: { label: 'Cancelado', cls: 'badge-cancelled' },
  }
  const s = map[status] || map['pending']
  return <span className={`badge ${s.cls}`}>{s.label}</span>
}

// ── Barra de uso de storage ────────────────────────────────────────────────────
function StorageBar({ usedMb, maxMb }: { usedMb: number; maxMb: number }) {
  const pct = maxMb > 0 ? Math.min(100, (usedMb / maxMb) * 100) : 0
  const col  = pct > 85 ? '#ef4444' : pct > 60 ? '#f59e0b' : '#10b981'
  return (
    <div>
      <div className="flex justify-between text-xs mb-1" style={{ color: 'var(--c-text-2)' }}>
        <span>{usedMb.toFixed(1)} MB usados</span>
        <span>{maxMb} MB total ({pct.toFixed(0)}%)</span>
      </div>
      <div className="h-2 rounded-full overflow-hidden" style={{ background: 'rgba(255,255,255,0.06)' }}>
        <div
          className="h-full rounded-full transition-all duration-300"
          style={{ width: `${pct}%`, background: col }}
        />
      </div>
    </div>
  )
}

// ── Card de stat ──────────────────────────────────────────────────────────────
function StatCard({ icon, label, value, sub }: {
  icon: string; label: string; value: string | number; sub?: string
}) {
  return (
    <div className="glass rounded-2xl p-5">
      <div className="flex items-center gap-2 mb-1">
        <span className="text-xl">{icon}</span>
        <span className="text-xs font-medium" style={{ color: 'var(--c-text-3)' }}>{label}</span>
      </div>
      <div className="font-display text-2xl font-bold" style={{ color: 'var(--c-text)' }}>{value}</div>
      {sub && <div className="text-xs mt-1" style={{ color: 'var(--c-text-3)' }}>{sub}</div>}
    </div>
  )
}

// ── Dashboard Page ────────────────────────────────────────────────────────────
export default function DashboardPage() {
  const router  = useRouter()
  const [profile, setProfile]  = useState<Profile | null>(null)
  const [loading, setLoading]  = useState(true)
  const [usedMb,  setUsedMb]   = useState(0)
  const [presCount, setPresCount] = useState(0)
  const [presentations, setPresentations] = useState<Presentation[]>([])
  
  // Modals state
  const [showNewModal, setShowNewModal] = useState(false)
  const [editingPres, setEditingPres] = useState<Presentation | null>(null)
  
  // Refresh data function
  const loadData = useCallback(async (userId: string) => {
    // 1. Contar presentaciones y cargarlas
    const { data: pres, count } = await supabase
      .from('presentations')
      .select('*', { count: 'exact' })
      .eq('user_id', userId)
      .order('created_at', { ascending: false })
    
    setPresentations(pres || [])
    setPresCount(count || 0)

    // 2. Estimar storage usado
    const { data: files } = await supabase
      .from('media_files')
      .select('size_bytes')
      .eq('user_id', userId)
    
    const total = (files || []).reduce((acc, f) => acc + (f.size_bytes || 0), 0)
    setUsedMb(total / (1024 * 1024))
  }, [])

  useEffect(() => {
    async function load() {
      const { data: { user } } = await supabase.auth.getUser()
      if (!user) { router.push('/auth'); return }

      const prof = await getProfile()
      if (!prof) { router.push('/auth'); return }
      setProfile(prof)

      await loadData(user.id)
      setLoading(false)
    }
    load()
  }, [router, loadData])

  const handleCreatePresentation = async (title: string, desc: string, type: 'slideshow' | 'gallery' | 'video' | 'mixed') => {
    if (!profile) return
    
    // Validar límite de presentaciones según plan
    if (presCount >= profile.max_presentations) {
      alert(`Has alcanzado el límite de tu plan (${profile.max_presentations} presentaciones). Por favor actualiza a un plan superior.`)
      return
    }

    const { data, error } = await supabase
      .from('presentations')
      .insert({
        user_id: profile.id,
        title: title || 'Nueva Presentación',
        description: desc,
        type: type,
        file_count: 0,
        total_size_mb: 0
      })
      .select()
      .single()

    if (error) {
      alert(`Error al crear presentación: ${error.message}`)
      return
    }

    // Refrescar y abrir editor
    await loadData(profile.id)
    setShowNewModal(false)
    if (data) {
      setEditingPres(data)
    }
  }

  const handleDeletePresentation = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation() // Evitar abrir editor al hacer clic
    if (!profile) return

    if (!confirm('¿Estás seguro de que deseas eliminar esta presentación? Se borrarán todos los archivos asociados en la nube.')) {
      return
    }

    // Borrar de la base de datos (trigger cascade borra media_files y policies protegen el storage)
    // Nota: Aunque cascades borran registros, los objetos físicos en storage deben limpiarse.
    // Para simplificar, obtenemos los archivos primero y los borramos de storage
    const { data: files } = await supabase
      .from('media_files')
      .select('storage_path')
      .eq('presentation_id', id)

    if (files && files.length > 0) {
      const paths = files.map(f => f.storage_path)
      await supabase.storage.from('presentations').remove(paths)
    }

    const { error } = await supabase
      .from('presentations')
      .delete()
      .eq('id', id)

    if (error) {
      alert(`Error al eliminar: ${error.message}`)
      return
    }

    await loadData(profile.id)
  }

  if (loading) {
    return (
      <div className="min-h-screen hero-bg flex items-center justify-center">
        <div className="text-center">
          <div className="text-4xl mb-3 animate-pulse">🖐️</div>
          <p style={{ color: 'var(--c-text-2)' }}>Cargando...</p>
        </div>
      </div>
    )
  }

  if (!profile) return null

  const isActive   = isPlanActive(profile)
  const planInfo   = PLANS.find(p => p.id === profile.plan)
  const daysLeft   = profile.plan_expires_at
    ? Math.max(0, Math.ceil((new Date(profile.plan_expires_at).getTime() - Date.now()) / 86400000))
    : null

  const upgradePlan = PLANS.find(p => p.id !== profile.plan) || PLANS[1]

  return (
    <div className="min-h-screen hero-bg pt-20 pb-16">
      <div className="container-page py-10">

        {/* Header */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-10">
          <div>
            <h1 className="font-display text-3xl font-bold">
              Hola, {profile.full_name?.split(' ')[0] || 'usuario'} 👋
            </h1>
            <p className="text-sm mt-1" style={{ color: 'var(--c-text-3)' }}>{profile.email}</p>
          </div>
          <div className="flex items-center gap-3">
            <PlanBadge status={profile.plan_status} />
            <span className="font-semibold capitalize" style={{ color: 'var(--c-text)' }}>
              Plan {profile.plan}
            </span>
            {daysLeft !== null && (
              <span className="text-sm" style={{ color: 'var(--c-text-3)' }}>
                · {daysLeft} días restantes
              </span>
            )}
          </div>
        </div>

        {/* Alert si plan no activo */}
        {!isActive && (
          <div
            className="rounded-2xl p-5 mb-8 flex flex-col md:flex-row items-start md:items-center gap-4"
            style={{
              background: 'rgba(245,158,11,0.08)',
              border:     '1px solid rgba(245,158,11,0.25)',
            }}
          >
            <div className="flex-1">
              <p className="font-semibold" style={{ color: '#f59e0b' }}>
                {profile.plan_status === 'pending'
                  ? '⏳ Tu suscripción está pendiente de pago'
                  : '⚠️ Tu plan no está activo'}
              </p>
              <p className="text-sm mt-1" style={{ color: 'var(--c-text-2)' }}>
                {profile.plan_status === 'pending'
                  ? 'Contáctanos por WhatsApp para completar el proceso y activar tu cuenta en menos de 24 horas.'
                  : 'Renueva tu suscripción para continuar usando todas las funciones.'}
              </p>
            </div>
            <a
              href={buildWhatsAppUrl(upgradePlan, profile.email)}
              target="_blank"
              rel="noopener noreferrer"
              id="btn-dashboard-activate"
              className="btn btn-wa whitespace-nowrap"
            >
              Activar vía WhatsApp
            </a>
          </div>
        )}

        {/* Stats grid */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
          <StatCard icon="📁" label="Presentaciones"
            value={presCount}
            sub={`de ${profile.max_presentations} máximo`} />
          <StatCard icon="💾" label="Almacenamiento"
            value={`${usedMb.toFixed(1)} MB`}
            sub={`de ${profile.max_storage_mb} MB`} />
          <StatCard icon="📱" label="Dispositivos"
            value="1"
            sub={`de ${profile.max_devices} permitidos`} />
          <StatCard icon="🏷️" label="Tu plan"
            value={profile.plan.charAt(0).toUpperCase() + profile.plan.slice(1)}
            sub={isActive ? 'Activo' : 'Inactivo'} />
        </div>

        {/* Storage bar */}
        <div className="glass rounded-2xl p-5 mb-8">
          <p className="text-sm font-medium mb-3" style={{ color: 'var(--c-text-2)' }}>Uso de almacenamiento</p>
          <StorageBar usedMb={usedMb} maxMb={profile.max_storage_mb} />
        </div>

        {/* Presentaciones section */}
        <div className="glass rounded-2xl p-6 mb-8">
          <div className="flex items-center justify-between mb-5">
            <h2 className="font-display text-xl font-semibold">Mis presentaciones</h2>
            {isActive && (
              <button 
                id="btn-new-pres" 
                onClick={() => setShowNewModal(true)}
                className="btn btn-primary text-sm py-2 px-5"
              >
                + Nueva
              </button>
            )}
          </div>

          {presentations.length === 0 ? (
            <div className="text-center py-12">
              <div className="text-5xl mb-4">📂</div>
              <p className="font-medium" style={{ color: 'var(--c-text-2)' }}>Aún no tienes presentaciones.</p>
              {isActive
                ? <p className="text-sm mt-1" style={{ color: 'var(--c-text-3)' }}>Crea tu primera presentación para empezar a subir tus diapositivas, videos o imágenes.</p>
                : <p className="text-sm mt-1" style={{ color: 'var(--c-text-3)' }}>Activa tu plan para poder crear y subir archivos.</p>
              }
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {presentations.map((p) => {
                const typeEmoji = p.type === 'video' ? '🎬' : p.type === 'gallery' ? '🖼️' : p.type === 'docs' ? '📄' : '📽️'
                const typeLabel = p.type === 'video' ? 'Video' : p.type === 'gallery' ? 'Galería' : p.type === 'docs' ? 'Documento' : 'Diapositivas'
                return (
                  <div 
                    key={p.id} 
                    onClick={() => setEditingPres(p)}
                    className="glass glass-hover rounded-2xl p-5 cursor-pointer flex flex-col justify-between"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-3 mb-2">
                        <span className="text-2xl" title={typeLabel}>{typeEmoji}</span>
                        <span className="text-xs uppercase px-2.5 py-0.5 rounded-full font-semibold" style={{ background: 'rgba(255,255,255,0.06)', color: 'var(--c-primary)' }}>
                          {typeLabel}
                        </span>
                      </div>
                      <h3 className="font-display text-lg font-bold line-clamp-1 mb-1" style={{ color: 'var(--c-text)' }}>
                        {p.title}
                      </h3>
                      <p className="text-xs line-clamp-2 mb-4" style={{ color: 'var(--c-text-2)' }}>
                        {p.description || 'Sin descripción'}
                      </p>
                    </div>

                    <div className="border-t pt-4 flex items-center justify-between" style={{ borderColor: 'rgba(255,255,255,0.05)' }}>
                      <div className="text-xs" style={{ color: 'var(--c-text-3)' }}>
                        <span>{p.file_count || 0} archivos</span>
                        <span className="mx-1.5">·</span>
                        <span>{(p.total_size_mb || 0).toFixed(1)} MB</span>
                      </div>
                      <button
                        onClick={(e) => handleDeletePresentation(p.id, e)}
                        className="p-2 rounded-lg text-red-400 hover:bg-red-500/10 transition-colors"
                        title="Eliminar presentación"
                      >
                        🗑️
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Upgrade CTA si está en free o básico */}
        {(profile.plan === 'free' || profile.plan === 'basic') && (
          <div
            className="rounded-2xl p-6 flex flex-col md:flex-row items-center justify-between gap-4"
            style={{
              background: 'linear-gradient(135deg, rgba(99,102,241,0.12), rgba(139,92,246,0.08))',
              border:     '1px solid rgba(99,102,241,0.2)',
            }}
          >
            <div>
              <h3 className="font-semibold text-lg mb-1">¿Quieres más espacio y funciones?</h3>
              <p className="text-sm" style={{ color: 'var(--c-text-2)' }}>
                Actualiza al Plan Pro — 5GB, 3 dispositivos, monitor dual y más.
              </p>
            </div>
            <a
              href={buildWhatsAppUrl(PLANS[1], profile.email)}
              target="_blank"
              rel="noopener noreferrer"
              id="btn-upgrade-pro"
              className="btn btn-wa whitespace-nowrap"
            >
              Actualizar a Pro →
            </a>
          </div>
        )}
      </div>

      {/* ── MODAL: Nueva Presentación ────────────────────────────────────────── */}
      {showNewModal && (
        <NewPresentationModal 
          onClose={() => setShowNewModal(false)} 
          onCreate={handleCreatePresentation} 
        />
      )}

      {/* ── MODAL: Editor de Presentación ────────────────────────────────────── */}
      {editingPres && (
        <PresentationEditorModal 
          presentation={editingPres} 
          profile={profile}
          usedMb={usedMb}
          onClose={() => {
            setEditingPres(null)
            loadData(profile.id)
          }} 
        />
      )}
    </div>
  )
}

// ── COMPONENTE: Modal Nueva Presentación ───────────────────────────────────────
function NewPresentationModal({ 
  onClose, 
  onCreate 
}: { 
  onClose: () => void
  onCreate: (title: string, desc: string, type: 'slideshow' | 'gallery' | 'video' | 'mixed') => void
}) {
  const [title, setTitle] = useState('')
  const [desc, setDesc] = useState('')
  const [type, setType] = useState<'slideshow' | 'gallery' | 'video' | 'mixed'>('slideshow')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" style={{ background: 'rgba(0,0,0,0.8)' }}>
      <div className="glass rounded-3xl p-8 max-w-md w-full max-h-[90vh] overflow-y-auto">
        <h3 className="font-display text-2xl font-bold mb-4">Nueva Presentación</h3>
        
        <div className="flex flex-col gap-4">
          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Título</label>
            <input 
              type="text" 
              value={title} 
              onChange={e => setTitle(e.target.value)}
              placeholder="Ej. Proyecto de Grado, Demo Anual"
              className="input w-full"
              required
            />
          </div>

          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Descripción (Opcional)</label>
            <textarea 
              value={desc} 
              onChange={e => setDesc(e.target.value)}
              placeholder="Detalles sobre lo que contiene esta presentación..."
              className="input w-full"
              rows={3}
            />
          </div>

          <div>
            <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Tipo de contenido</label>
            <select 
              value={type} 
              onChange={e => setType(e.target.value as any)}
              className="input w-full"
            >
              <option value="slideshow">📽️ Diapositivas (Imágenes ordenadas)</option>
              <option value="gallery">🖼️ Galería (Imágenes individuales)</option>
              <option value="video">🎬 Videos (.mp4, .mov)</option>
              <option value="mixed">📦 Mezclado (Imágenes y videos)</option>
            </select>
          </div>
        </div>

        <div className="flex gap-3 mt-8">
          <button onClick={onClose} className="btn btn-ghost flex-1">Cancelar</button>
          <button 
            onClick={() => onCreate(title, desc, type)} 
            className="btn btn-primary flex-1"
            disabled={!title.trim()}
          >
            ✓ Crear
          </button>
        </div>
      </div>
    </div>
  )
}

// ── COMPONENTE: Modal Editor de Presentación ──────────────────────────────────
interface UploadState {
  filename: string
  progress: number
  status: 'pending' | 'uploading' | 'success' | 'error'
}

function PresentationEditorModal({ 
  presentation, 
  profile,
  usedMb,
  onClose 
}: { 
  presentation: Presentation
  profile: Profile
  usedMb: number
  onClose: () => void
}) {
  const [title, setTitle] = useState(presentation.title)
  const [desc, setDesc] = useState(presentation.description || '')
  const [files, setFiles] = useState<MediaFile[]>([])
  const [loading, setLoading] = useState(true)
  const [savingMeta, setSavingMeta] = useState(false)
  const [uploads, setUploads] = useState<UploadState[]>([])
  
  const fileInputRef = useRef<HTMLInputElement>(null)

  const loadFiles = useCallback(async () => {
    setLoading(true)
    const { data, error } = await supabase
      .from('media_files')
      .select('*')
      .eq('presentation_id', presentation.id)
      .order('sort_order', { ascending: true })

    if (data) setFiles(data)
    setLoading(false)
  }, [presentation.id])

  useEffect(() => {
    loadFiles()
  }, [loadFiles])

  const handleSaveMeta = async () => {
    setSavingMeta(true)
    const { error } = await supabase
      .from('presentations')
      .update({
        title: title,
        description: desc
      })
      .eq('id', presentation.id)

    setSavingMeta(false)
    if (error) {
      alert(`Error al guardar: ${error.message}`)
    } else {
      alert('Cambios guardados con éxito')
    }
  }

  // Subir archivos a Supabase Storage
  const handleUploadFiles = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files
    if (!selected || selected.length === 0) return

    // 1. Validar tipos de archivos permitidos
    const allowedExtensions = {
      slideshow: ['.png', '.jpg', '.jpeg', '.bmp', '.webp'],
      gallery: ['.png', '.jpg', '.jpeg', '.bmp', '.webp'],
      video: ['.mp4', '.avi', '.mov', '.mkv'],
      mixed: ['.png', '.jpg', '.jpeg', '.bmp', '.webp', '.mp4', '.avi', '.mov', '.mkv']
    }

    const currentAllowed = allowedExtensions[presentation.type || 'slideshow']

    const validFiles: File[] = []
    let totalUploadSize = 0

    for (let i = 0; i < selected.length; i++) {
      const file = selected[i]
      const ext = '.' + file.name.split('.').pop()?.toLowerCase()
      
      if (!currentAllowed.includes(ext)) {
        alert(`Archivo no permitido: "${file.name}". Para este tipo de presentación solo se aceptan extensiones: ${currentAllowed.join(', ')}`)
        continue
      }
      validFiles.push(file)
      totalUploadSize += file.size
    }

    if (validFiles.length === 0) return

    // 2. Validar límite de storage
    const totalUploadSizeMb = totalUploadSize / (1024 * 1024)
    if (usedMb + totalUploadSizeMb > profile.max_storage_mb) {
      alert(`No tienes suficiente espacio en tu plan. El archivo sobrepasa tu límite actual de almacenamiento (${profile.max_storage_mb} MB).`)
      return
    }

    // Inicializar estado de uploads
    const newUploads = validFiles.map(f => ({
      filename: f.name,
      progress: 0,
      status: 'pending' as const
    }))
    setUploads(prev => [...prev, ...newUploads])

    // Procesar descargas secuencialmente
    for (let i = 0; i < validFiles.length; i++) {
      const file = validFiles[i]
      
      // Actualizar a subiendo
      setUploads(prev => prev.map(u => u.filename === file.name ? { ...u, status: 'uploading', progress: 10 } : u))

      const storagePath = `${profile.id}/presentations/${presentation.id}/${file.name}`
      
      // Subir a bucket
      const { data, error } = await supabase.storage
        .from('presentations')
        .upload(storagePath, file, {
          cacheControl: '3600',
          upsert: true
        })

      if (error) {
        setUploads(prev => prev.map(u => u.filename === file.name ? { ...u, status: 'error', progress: 0 } : u))
        console.error("Storage upload error:", error)
        continue
      }

      // Obtener url pública/firmada (o usar una URL de storage predecible)
      // Como el bucket es privado, la url pública no resolverá directo, pero registramos un link genérico
      const fileUrl = `${process.env.NEXT_PUBLIC_SUPABASE_URL}/storage/v1/object/authenticated/presentations/${storagePath}`

      // Determinar el sort_order máximo actual
      const maxSortOrder = files.reduce((max, f) => Math.max(max, f.sort_order), -1)

      // Registrar en base de datos
      const { error: dbError } = await supabase
        .from('media_files')
        .insert({
          presentation_id: presentation.id,
          user_id: profile.id,
          name: file.name,
          storage_path: storagePath,
          file_url: fileUrl,
          mime_type: file.type,
          size_bytes: file.size,
          sort_order: maxSortOrder + 1
        })

      if (dbError) {
        setUploads(prev => prev.map(u => u.filename === file.name ? { ...u, status: 'error', progress: 0 } : u))
        alert(`Error al guardar datos del archivo en la BD: ${dbError.message}`)
      } else {
        setUploads(prev => prev.map(u => u.filename === file.name ? { ...u, status: 'success', progress: 100 } : u))
      }
    }

    // Actualizar metadata de presentación (file_count, total_size_mb)
    const { data: latestFiles } = await supabase
      .from('media_files')
      .select('size_bytes')
      .eq('presentation_id', presentation.id)
    
    if (latestFiles) {
      const fCount = latestFiles.length
      const fSizeMb = latestFiles.reduce((acc, f) => acc + (f.size_bytes || 0), 0) / (1024 * 1024)
      await supabase
        .from('presentations')
        .update({
          file_count: fCount,
          total_size_mb: fSizeMb
        })
        .eq('id', presentation.id)
    }

    // Recargar archivos
    await loadFiles()
    
    // Ocultar uploads exitosos en 3 segundos
    setTimeout(() => {
      setUploads(prev => prev.filter(u => u.status !== 'success'))
    }, 3000)
  }

  const handleDeleteFile = async (mFile: MediaFile) => {
    if (!confirm(`¿Deseas eliminar el archivo "${mFile.name}"?`)) return

    // 1. Borrar de storage
    const { error: storageError } = await supabase.storage
      .from('presentations')
      .remove([mFile.storage_path])

    // 2. Borrar de la base de datos
    const { error: dbError } = await supabase
      .from('media_files')
      .delete()
      .eq('id', mFile.id)

    if (dbError) {
      alert(`Error al borrar en la BD: ${dbError.message}`)
      return
    }

    // Actualizar metadata de presentación (file_count, total_size_mb)
    const latestFiles = files.filter(f => f.id !== mFile.id)
    const fCount = latestFiles.length
    const fSizeMb = latestFiles.reduce((acc, f) => acc + (f.size_bytes || 0), 0) / (1024 * 1024)
    await supabase
      .from('presentations')
      .update({
        file_count: fCount,
        total_size_mb: fSizeMb
      })
      .eq('id', presentation.id)

    await loadFiles()
  }

  // Cambiar orden (sort_order)
  const handleMove = async (index: number, direction: 'up' | 'down') => {
    const targetIndex = direction === 'up' ? index - 1 : index + 1
    if (targetIndex < 0 || targetIndex >= files.length) return

    const itemA = files[index]
    const itemB = files[targetIndex]

    // Intercambiar sort_order
    const tempOrder = itemA.sort_order
    
    // Actualizar base de datos secuencialmente
    const { error: err1 } = await supabase
      .from('media_files')
      .update({ sort_order: itemB.sort_order })
      .eq('id', itemA.id)

    const { error: err2 } = await supabase
      .from('media_files')
      .update({ sort_order: tempOrder })
      .eq('id', itemB.id)

    if (err1 || err2) {
      alert('Error al reordenar archivos')
    }

    await loadFiles()
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85">
      <div className="glass rounded-3xl p-8 max-w-4xl w-full h-[85vh] flex flex-col justify-between">
        
        {/* Header */}
        <div className="flex items-center justify-between border-b pb-4 mb-4" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
          <div>
            <h3 className="font-display text-2xl font-bold text-gradient-primary">Editar Presentación</h3>
            <p className="text-xs mt-1" style={{ color: 'var(--c-text-3)' }}>ID: {presentation.id}</p>
          </div>
          <button onClick={onClose} className="p-3 rounded-full hover:bg-white/5 font-bold transition-all">
            ✕
          </button>
        </div>

        {/* Editor Body */}
        <div className="flex-1 overflow-y-auto grid grid-cols-1 md:grid-cols-3 gap-6 pr-2 mb-6">
          
          {/* Metadata editor */}
          <div className="md:col-span-1 flex flex-col gap-4">
            <div>
              <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Título</label>
              <input 
                type="text" 
                value={title} 
                onChange={e => setTitle(e.target.value)}
                className="input w-full"
              />
            </div>

            <div>
              <label className="block text-sm mb-1" style={{ color: 'var(--c-text-2)' }}>Descripción</label>
              <textarea 
                value={desc} 
                onChange={e => setDesc(e.target.value)}
                className="input w-full"
                rows={4}
              />
            </div>

            <button 
              onClick={handleSaveMeta} 
              disabled={savingMeta || !title.trim()} 
              className="btn btn-outline w-full"
            >
              {savingMeta ? 'Guardando...' : '💾 Guardar Datos'}
            </button>

            {/* Ayuda de sincronización */}
            <div className="rounded-xl p-4 mt-4 text-xs leading-relaxed" style={{ background: 'rgba(99,102,241,0.05)', border: '1px solid rgba(99,102,241,0.1)' }}>
              <p className="font-semibold text-indigo-300 mb-1">💡 ¿Cómo sincronizo esto?</p>
              <p style={{ color: 'var(--c-text-2)' }}>
                Una vez cargados tus archivos aquí, abre la terminal en tu computadora y corre:
              </p>
              <code className="block p-2 rounded mt-2 select-all font-mono" style={{ background: '#080a12', color: '#a5b4fc' }}>
                python web_bridge.py
              </code>
              <p className="mt-2" style={{ color: 'var(--c-text-2)' }}>
                Los archivos se descargarán de forma ordenada en tu carpeta local <code className="font-mono">media/</code> para controlarlos con gestos.
              </p>
            </div>
          </div>

          {/* Files List & Upload Area */}
          <div className="md:col-span-2 flex flex-col justify-between h-full min-h-[300px]">
            
            {/* File List */}
            <div className="flex-1 mb-4">
              <h4 className="font-semibold text-sm mb-3" style={{ color: 'var(--c-text-2)' }}>
                Archivos cargados ({files.length})
              </h4>
              
              {loading ? (
                <p className="text-sm py-8 text-center" style={{ color: 'var(--c-text-3)' }}>Cargando archivos...</p>
              ) : files.length === 0 ? (
                <div className="border border-dashed rounded-xl p-8 text-center" style={{ borderColor: 'rgba(255,255,255,0.08)' }}>
                  <p className="text-sm" style={{ color: 'var(--c-text-3)' }}>No hay archivos asociados.</p>
                </div>
              ) : (
                <div className="flex flex-col gap-2 max-h-[320px] overflow-y-auto pr-1">
                  {files.map((file, idx) => (
                    <div key={file.id} className="glass rounded-xl p-3 flex items-center justify-between text-sm">
                      <div className="flex items-center gap-3 overflow-hidden">
                        <span className="font-mono text-xs w-6 text-right" style={{ color: 'var(--c-text-3)' }}>
                          {idx + 1}
                        </span>
                        <div className="flex flex-col overflow-hidden">
                          <span className="font-medium truncate" style={{ color: 'var(--c-text)' }} title={file.name}>
                            {file.name}
                          </span>
                          <span className="text-[10px]" style={{ color: 'var(--c-text-3)' }}>
                            {(file.size_bytes / 1024).toFixed(0)} KB
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-1">
                        <button 
                          onClick={() => handleMove(idx, 'up')} 
                          disabled={idx === 0}
                          className="p-1.5 rounded hover:bg-white/5 disabled:opacity-30 text-xs"
                          title="Subir orden"
                        >
                          🔼
                        </button>
                        <button 
                          onClick={() => handleMove(idx, 'down')} 
                          disabled={idx === files.length - 1}
                          className="p-1.5 rounded hover:bg-white/5 disabled:opacity-30 text-xs"
                          title="Bajar orden"
                        >
                          🔽
                        </button>
                        <button 
                          onClick={() => handleDeleteFile(file)}
                          className="p-1.5 rounded hover:bg-red-500/10 text-red-400 text-xs ml-1"
                          title="Eliminar archivo"
                        >
                          🗑️
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Upload Area */}
            <div>
              <div 
                onClick={() => fileInputRef.current?.click()}
                className="border-2 border-dashed rounded-2xl p-6 text-center cursor-pointer hover:border-indigo-500 transition-colors"
                style={{ borderColor: 'rgba(99,102,241,0.25)', background: 'rgba(99,102,241,0.02)' }}
              >
                <div className="text-3xl mb-2">☁️</div>
                <p className="text-sm font-semibold">Seleccionar archivos para subir</p>
                <p className="text-xs mt-1" style={{ color: 'var(--c-text-3)' }}>
                  Diapositivas y fotos (.jpg, .png) o videos (.mp4)
                </p>
                <input 
                  type="file" 
                  ref={fileInputRef}
                  onChange={handleUploadFiles}
                  multiple 
                  className="hidden" 
                />
              </div>

              {/* Uploading Status Progress */}
              {uploads.length > 0 && (
                <div className="mt-4 flex flex-col gap-2">
                  {uploads.map(up => (
                    <div key={up.filename} className="text-xs glass rounded-lg p-2.5 flex items-center justify-between">
                      <span className="truncate max-w-[200px]" style={{ color: 'var(--c-text-2)' }}>{up.filename}</span>
                      <div className="flex items-center gap-3">
                        {up.status === 'uploading' && (
                          <>
                            <div className="w-24 h-1.5 bg-white/10 rounded-full overflow-hidden">
                              <div className="h-full bg-gradient-to-r from-cyan-400 to-indigo-500" style={{ width: `${up.progress}%` }} />
                            </div>
                            <span style={{ color: 'var(--c-accent)' }}>{up.progress}%</span>
                          </>
                        )}
                        {up.status === 'success' && <span className="text-emerald-400 font-bold">✓ Listo</span>}
                        {up.status === 'error' && <span className="text-red-400 font-bold">⚠️ Error</span>}
                        {up.status === 'pending' && <span style={{ color: 'var(--c-text-3)' }}>En cola...</span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

          </div>

        </div>

      </div>
    </div>
  )
}
