// lib/whatsapp.ts
// Utilidades para generar links de WhatsApp con mensajes pre-llenados

export const WHATSAPP_NUMBER = process.env.NEXT_PUBLIC_WHATSAPP_NUMBER || '584121234567'
export const WHATSAPP_NAME   = process.env.NEXT_PUBLIC_WHATSAPP_NAME   || 'GestureOS'

export interface PlanInfo {
  id:           string
  name:         string
  price:        number
  currency:     string
  period:       string
  storage:      string
  devices:      number
  presentations: string
  features:     string[]
  popular?:     boolean
}

export const PLANS: PlanInfo[] = [
  {
    id:            'basic',
    name:          'Básico',
    price:         9.99,
    currency:      'USD',
    period:        'mes',
    storage:       '500 MB',
    devices:       1,
    presentations: '5 presentaciones',
    features: [
      '5 presentaciones activas',
      '500 MB de almacenamiento',
      '1 dispositivo',
      'Control gestual completo',
      'Soporte via WhatsApp',
    ],
  },
  {
    id:            'pro',
    name:          'Pro',
    price:         24.99,
    currency:      'USD',
    period:        'mes',
    storage:       '5 GB',
    devices:       3,
    presentations: '30 presentaciones',
    popular:       true,
    features: [
      '30 presentaciones activas',
      '5 GB de almacenamiento',
      '3 dispositivos',
      'Control gestual completo',
      'Monitor dual (proyector)',
      'Galería multimedia interactiva',
      'Soporte prioritario',
    ],
  },
  {
    id:            'enterprise',
    name:          'Empresa',
    price:         79.99,
    currency:      'USD',
    period:        'mes',
    storage:       '50 GB',
    devices:       10,
    presentations: 'Ilimitadas',
    features: [
      'Presentaciones ilimitadas',
      '50 GB de almacenamiento',
      '10 dispositivos',
      'Control gestual completo',
      'Monitor dual (proyector)',
      'Galería multimedia interactiva',
      'Perfiles de gestos por usuario',
      'API de sincronización',
      'Soporte dedicado',
    ],
  },
]

/**
 * Genera un mensaje pre-llenado de WhatsApp para solicitar suscripción.
 * El usuario solo necesita hacer clic en el link para abrir la conversación.
 */
export function buildWhatsAppMessage(plan: PlanInfo, userEmail?: string): string {
  const lines = [
    `¡Hola! Me interesa suscribirme a *GestureOS* 🖐️`,
    ``,
    `📦 *Plan elegido:* ${plan.name} — $${plan.price} ${plan.currency}/${plan.period}`,
    `💾 Almacenamiento: ${plan.storage}`,
    `📱 Dispositivos: ${plan.devices}`,
    userEmail ? `📧 Mi email de registro: ${userEmail}` : ``,
    ``,
    `Por favor indícame cómo proceder con el pago. ¡Gracias!`,
  ].filter(l => l !== null)

  return lines.join('\n')
}

/**
 * Genera el URL completo de WhatsApp con mensaje pre-llenado.
 * Funciona en móvil (abre app), en desktop (abre web.whatsapp.com).
 */
export function buildWhatsAppUrl(plan: PlanInfo, userEmail?: string): string {
  const message = buildWhatsAppMessage(plan, userEmail)
  const encoded = encodeURIComponent(message)
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encoded}`
}

/**
 * Versión corta del link (sin mensaje) — útil para el widget flotante.
 */
export function buildWhatsAppContactUrl(): string {
  const message = encodeURIComponent(
    `¡Hola! Tengo una pregunta sobre GestureOS 🖐️`
  )
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${message}`
}
