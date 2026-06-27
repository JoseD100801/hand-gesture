import Link from 'next/link'
import { PricingSection } from '@/components/PricingSection'

// ── Hero Section ──────────────────────────────────────────────────────────────
function HeroSection() {
  return (
    <section className="hero-bg relative min-h-screen flex items-center pt-20 overflow-hidden">

      {/* Decorative glows */}
      <div
        className="absolute top-1/4 left-1/4 w-96 h-96 rounded-full blur-3xl pointer-events-none"
        style={{ background: 'var(--c-primary-glow)', opacity: 0.4 }}
      />
      <div
        className="absolute bottom-1/3 right-1/4 w-72 h-72 rounded-full blur-3xl pointer-events-none"
        style={{ background: 'var(--c-accent-glow)', opacity: 0.35 }}
      />

      <div className="container-page relative z-10 text-center py-20">

        {/* Tag */}
        <div
          className="inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm font-medium mb-8"
          style={{ background: 'rgba(99,102,241,0.12)', border: '1px solid rgba(99,102,241,0.25)', color: 'var(--c-primary)' }}
        >
          <span className="text-base">🖐️</span>
          <span>Powered by MediaPipe · Compatible con Kinect Azure</span>
        </div>

        {/* Heading */}
        <h1 className="font-display text-5xl md:text-7xl font-black leading-tight mb-6">
          Controla tus presentaciones{' '}
          <br />
          <span className="text-gradient-primary">con tus manos</span>
        </h1>

        <p className="text-xl md:text-2xl max-w-2xl mx-auto mb-10 leading-relaxed"
           style={{ color: 'var(--c-text-2)' }}>
          Sin ratón. Sin teclado. Solo tú, tu cámara y el movimiento natural de tus manos.
          El futuro de las presentaciones ya está aquí.
        </p>

        {/* CTAs */}
        <div className="flex flex-wrap items-center justify-center gap-4">
          <Link href="/#pricing" id="btn-hero-pricing" className="btn btn-primary text-base px-8 py-4">
            Ver planes →
          </Link>
          <Link href="/#features" className="btn btn-outline text-base px-8 py-4">
            Cómo funciona
          </Link>
        </div>

        {/* Stats */}
        <div className="flex flex-wrap justify-center gap-12 mt-16">
          {[
            { val: '< 50ms',  label: 'Latencia de gestos' },
            { val: '14+',     label: 'Gestos soportados' },
            { val: '2 manos', label: 'Sistema bimanual' },
            { val: '100%',    label: 'Sin hardware extra' },
          ].map(s => (
            <div key={s.label} className="text-center">
              <div className="font-display text-3xl font-bold text-gradient-primary">{s.val}</div>
              <div className="text-sm mt-1" style={{ color: 'var(--c-text-3)' }}>{s.label}</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

// ── Features Section ──────────────────────────────────────────────────────────
function FeaturesSection() {
  const features = [
    {
      icon: '🖐️',
      title: 'Gestos Bimanuales',
      desc:  'Sistema Clutch Anchor: mano izquierda como ancla de contexto, mano derecha ejecuta acciones. 14+ gestos combinados.',
    },
    {
      icon: '📽️',
      title: 'Monitor Dual',
      desc:  'Proyecta en pantalla externa con un gesto THROW. Tu laptop muestra el panel de control. El proyector muestra contenido limpio.',
    },
    {
      icon: '🎬',
      title: 'Control de Video',
      desc:  'Play/pausa, seek temporal gestual, control de volumen. Todo con las manos, en tiempo real.',
    },
    {
      icon: '🔍',
      title: 'Zoom & Pan',
      desc:  'Zoom bimanual proporcional con pinch, rotación de imagen, pan de alta precisión con LERP suavizado.',
    },
    {
      icon: '💡',
      title: 'Modo Spotlight',
      desc:  'Extiende el dedo índice y aparece un puntero de luz en la proyección. Señala exactamente lo que quieres destacar.',
    },
    {
      icon: '❄️',
      title: 'Freeze Frame',
      desc:  'Congela la presentación con un gesto de dos manos. Ideal para hacer preguntas o cambiar de contexto.',
    },
    {
      icon: '🎓',
      title: 'Galería de Gestos',
      desc:  'Aprende y practica todos los gestos con retroalimentación visual en tiempo real. Calibra los umbrales a tu anatomía.',
    },
    {
      icon: '👤',
      title: 'Perfiles Personales',
      desc:  'Remapea cualquier gesto a cualquier acción. Exporta e importa perfiles. Sincroniza con la nube.',
    },
    {
      icon: '📡',
      title: 'Compatible TouchDesigner',
      desc:  'Schema OSC estándar. Al migrar a Kinect Azure, solo cambias el emisor. Sin reescribir el sistema.',
    },
  ]

  return (
    <section id="features" className="py-24" style={{ background: 'var(--c-bg)' }}>
      <div className="container-page">
        <div className="text-center mb-16">
          <h2 className="font-display text-4xl md:text-5xl font-bold mb-4">
            Todo lo que necesitas para{' '}
            <span className="text-gradient-accent">presentar mejor</span>
          </h2>
          <p className="text-lg max-w-xl mx-auto" style={{ color: 'var(--c-text-2)' }}>
            GestureOS es una suite completa de control gestual. No es un simple reconocimiento de manos.
          </p>
        </div>

        <div className="grid md:grid-cols-3 gap-5">
          {features.map(f => (
            <div key={f.title} className="glass glass-hover rounded-2xl p-6">
              <div className="text-3xl mb-3">{f.icon}</div>
              <h3 className="font-semibold text-lg mb-2" style={{ color: 'var(--c-text)' }}>{f.title}</h3>
              <p className="text-sm leading-relaxed" style={{ color: 'var(--c-text-2)' }}>{f.desc}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

// ── Gesture Gallery Preview ───────────────────────────────────────────────────
function GesturesSection() {
  const gestures = [
    { gesture: '✋ + →', action: 'Siguiente slide',       color: '#6366f1' },
    { gesture: '✋ + ←', action: 'Slide anterior',        color: '#6366f1' },
    { gesture: '👊 + 🤏', action: 'Zoom In',              color: '#10b981' },
    { gesture: '👊 + 🖖', action: 'Zoom Out',             color: '#10b981' },
    { gesture: '🤏 + 🤏', action: 'Zoom bimanual',        color: '#8b5cf6' },
    { gesture: '☝️',      action: 'Modo Spotlight',       color: '#f59e0b' },
    { gesture: '🤏',      action: 'Play/Pausa video',     color: '#22d3ee' },
    { gesture: '👊 + →', action: 'Lanzar al proyector',  color: '#f97316' },
    { gesture: '✌️',      action: 'Abrir galería',        color: '#ec4899' },
  ]

  return (
    <section id="gestures" className="py-24" style={{ background: 'var(--c-bg-2)' }}>
      <div className="container-page">
        <div className="text-center mb-12">
          <h2 className="font-display text-4xl font-bold mb-4">
            Diccionario de{' '}
            <span className="text-gradient-primary">gestos</span>
          </h2>
          <p style={{ color: 'var(--c-text-2)' }}>
            Sistema bimanual Clutch Anchor — La mano izquierda define el contexto, la derecha actúa.
          </p>
        </div>

        <div className="grid grid-cols-3 md:grid-cols-3 gap-3 max-w-3xl mx-auto">
          {gestures.map(g => (
            <div
              key={g.action}
              className="glass glass-hover rounded-xl p-4 text-center"
              style={{ borderColor: `${g.color}22` }}
            >
              <div className="text-2xl mb-2">{g.gesture}</div>
              <div className="text-xs font-medium" style={{ color: g.color }}>{g.action}</div>
            </div>
          ))}
        </div>

        <div className="text-center mt-10">
          <p className="text-sm" style={{ color: 'var(--c-text-3)' }}>
            +5 gestos más disponibles en la galería interactiva del sistema
          </p>
        </div>
      </div>
    </section>
  )
}

// ── Download Section ──────────────────────────────────────────────────────────
function DownloadSection() {
  return (
    <section id="download" className="py-24" style={{ background: 'var(--c-bg)' }}>
      <div className="container-page">
        <div
          className="glass rounded-3xl p-12 text-center max-w-3xl mx-auto"
          style={{
            border: '1px solid rgba(99,102,241,0.3)',
            background: 'linear-gradient(145deg, rgba(99,102,241,0.08), rgba(139,92,246,0.04))',
          }}
        >
          <div className="text-6xl mb-6">🖐️</div>
          <h2 className="font-display text-4xl font-bold mb-4">
            Listo para empezar
          </h2>
          <p className="text-lg mb-8 max-w-xl mx-auto" style={{ color: 'var(--c-text-2)' }}>
            GestureOS es software nativo para Windows. Requiere Python 3.10+ y una webcam.
            Compatible con iPhone via Wi-Fi como cámara.
          </p>

          <div className="flex flex-wrap justify-center gap-4">
            <a
              href="#"
              id="btn-download-windows"
              className="btn btn-primary text-base px-8 py-4"
            >
              ⬇️ Descargar para Windows
            </a>
            <Link href="/#pricing" className="btn btn-outline text-base px-8 py-4">
              Ver planes →
            </Link>
          </div>

          <div className="flex flex-wrap justify-center gap-6 mt-8 text-sm" style={{ color: 'var(--c-text-3)' }}>
            <span>✓ Windows 10/11</span>
            <span>✓ Python 3.10+</span>
            <span>✓ Cualquier webcam</span>
            <span>✓ Plan gratis disponible</span>
          </div>
        </div>
      </div>
    </section>
  )
}

// ── Footer ────────────────────────────────────────────────────────────────────
function Footer() {
  return (
    <footer className="border-t py-10" style={{ borderColor: 'var(--c-border)', background: 'var(--c-bg)' }}>
      <div className="container-page flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <span className="text-xl">🖐️</span>
          <span className="font-display font-bold text-gradient-primary">GestureOS</span>
        </div>
        <p className="text-sm" style={{ color: 'var(--c-text-3)' }}>
          © {new Date().getFullYear()} GestureOS. Desarrollado en Venezuela 🇻🇪
        </p>
        <div className="flex gap-4 text-sm" style={{ color: 'var(--c-text-3)' }}>
          <Link href="/auth"      className="hover:text-white transition-colors">Acceso</Link>
          <Link href="/dashboard" className="hover:text-white transition-colors">Dashboard</Link>
          <Link href="/#pricing"  className="hover:text-white transition-colors">Precios</Link>
        </div>
      </div>
    </footer>
  )
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function HomePage() {
  return (
    <>
      <HeroSection />
      <FeaturesSection />
      <GesturesSection />
      <PricingSection />
      <DownloadSection />
      <Footer />
    </>
  )
}
