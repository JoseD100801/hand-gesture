'use client'
import { useState, useEffect } from 'react'
import { PLANS, buildWhatsAppUrl, type PlanInfo } from '@/lib/whatsapp'
import { supabase } from '@/lib/supabase'

function CheckIcon() {
  return (
    <div className="check">
      <svg width="11" height="11" viewBox="0 0 12 12" fill="none">
        <path d="M2 6l3 3 5-5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"/>
      </svg>
    </div>
  )
}

function PlanCard({ plan, userEmail }: { plan: PlanInfo; userEmail?: string }) {
  const waUrl     = buildWhatsAppUrl(plan, userEmail)
  const isPop     = plan.popular

  return (
    <div
      className={`plan-card glass glass-hover ${isPop ? 'popular' : ''}`}
      style={{ border: `1px solid ${isPop ? 'var(--c-primary)' : 'var(--c-border)'}` }}
    >
      {/* Popular badge */}
      {isPop && (
        <div
          className="absolute -top-3 left-1/2 -translate-x-1/2 text-xs font-bold px-4 py-1 rounded-full"
          style={{ background: 'var(--g-primary)', color: '#fff' }}
        >
          ⭐ MÁS POPULAR
        </div>
      )}

      {/* Plan name & price */}
      <div>
        <p className="text-sm font-semibold mb-2" style={{ color: 'var(--c-text-2)' }}>
          {plan.name}
        </p>
        <div className="flex items-end gap-1">
          <span className="text-4xl font-bold font-display" style={{ color: 'var(--c-text)' }}>
            ${plan.price}
          </span>
          <span className="text-sm mb-1" style={{ color: 'var(--c-text-3)' }}>
            /{plan.period}
          </span>
        </div>
        <p className="text-xs mt-1" style={{ color: 'var(--c-text-3)' }}>
          Pago vía WhatsApp · Activación manual 24h
        </p>
      </div>

      {/* Stats rápidos */}
      <div
        className="grid grid-cols-3 gap-2 rounded-xl p-3"
        style={{ background: 'rgba(255,255,255,0.03)' }}
      >
        {[
          { label: 'Storage',     value: plan.storage },
          { label: 'Dispositivos',value: String(plan.devices) },
          { label: 'Pres.',       value: plan.presentations.replace(' presentaciones','') },
        ].map(s => (
          <div key={s.label} className="text-center">
            <div className="font-bold text-sm" style={{ color: 'var(--c-text)' }}>{s.value}</div>
            <div className="text-xs" style={{ color: 'var(--c-text-3)' }}>{s.label}</div>
          </div>
        ))}
      </div>

      {/* Features */}
      <ul className="feature-list flex-1">
        {plan.features.map(f => (
          <li key={f}>
            <CheckIcon />
            <span>{f}</span>
          </li>
        ))}
      </ul>

      {/* CTA Button — WhatsApp */}
      <a
        href={waUrl}
        target="_blank"
        rel="noopener noreferrer"
        id={`btn-subscribe-${plan.id}`}
        className={`btn w-full ${isPop ? 'btn-wa pulse-ring' : 'btn-outline'}`}
        style={isPop ? {} : { borderColor: 'var(--c-wa)', color: 'var(--c-wa)' }}
      >
        {/* WhatsApp icon */}
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z"/>
        </svg>
        Suscribirme por WhatsApp
      </a>

      <p className="text-xs text-center" style={{ color: 'var(--c-text-3)' }}>
        Sin compromisos · Cancela en cualquier momento
      </p>
    </div>
  )
}

export function PricingSection() {
  const [userEmail, setUserEmail] = useState<string>()

  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      if (data.user?.email) setUserEmail(data.user.email)
    })
  }, [])

  return (
    <section id="pricing" className="py-24" style={{ background: 'var(--c-bg-2)' }}>
      <div className="container-page">

        {/* Header */}
        <div className="text-center mb-16">
          <span
            className="inline-block px-4 py-1 rounded-full text-sm font-medium mb-4"
            style={{ background: 'rgba(37,211,102,0.12)', color: 'var(--c-wa)' }}
          >
            💬 Suscripción vía WhatsApp
          </span>
          <h2 className="font-display text-4xl md:text-5xl font-bold mb-5">
            Planes simples y{' '}
            <span className="text-gradient-primary">transparentes</span>
          </h2>
          <p className="text-lg max-w-xl mx-auto" style={{ color: 'var(--c-text-2)' }}>
            Elige tu plan y contáctanos directamente por WhatsApp.
            Sin tarjeta de crédito, sin formularios complicados.
          </p>
        </div>

        {/* How it works */}
        <div
          className="glass rounded-2xl p-6 mb-12 max-w-3xl mx-auto"
          style={{ borderColor: 'rgba(37,211,102,0.2)' }}
        >
          <p className="text-center text-sm font-semibold mb-4" style={{ color: 'var(--c-wa)' }}>
            ¿Cómo funciona el proceso?
          </p>
          <div className="flex flex-col md:flex-row gap-4 justify-center">
            {[
              { n: '1', t: 'Elige tu plan', d: 'Selecciona el plan que mejor se adapte a tus necesidades' },
              { n: '2', t: 'Escríbenos',    d: 'El botón abre WhatsApp con el mensaje ya pre-llenado' },
              { n: '3', t: 'Paga y listo',  d: 'Acordamos el método de pago y activamos tu cuenta en 24h' },
            ].map(s => (
              <div key={s.n} className="flex-1 text-center">
                <div
                  className="w-9 h-9 rounded-full mx-auto mb-2 flex items-center justify-center font-bold text-sm"
                  style={{ background: 'var(--g-wa)', color: '#fff' }}
                >
                  {s.n}
                </div>
                <p className="font-semibold text-sm" style={{ color: 'var(--c-text)' }}>{s.t}</p>
                <p className="text-xs mt-1" style={{ color: 'var(--c-text-3)' }}>{s.d}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Plans grid */}
        <div className="grid md:grid-cols-3 gap-6 max-w-5xl mx-auto">
          {PLANS.map(plan => (
            <PlanCard key={plan.id} plan={plan} userEmail={userEmail} />
          ))}
        </div>

        {/* Note at bottom */}
        <p className="text-center text-sm mt-10" style={{ color: 'var(--c-text-3)' }}>
          ¿Tienes preguntas? Escríbenos directamente a{' '}
          <a
            href={`https://wa.me/${process.env.NEXT_PUBLIC_WHATSAPP_NUMBER}`}
            target="_blank"
            rel="noopener noreferrer"
            style={{ color: 'var(--c-wa)' }}
            className="hover:underline"
          >
            WhatsApp
          </a>
          {' '}y con gusto te ayudamos. · Los precios están en USD.
        </p>
      </div>
    </section>
  )
}
