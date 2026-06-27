import { createClient } from '@supabase/supabase-js'

const supabaseUrl  = process.env.NEXT_PUBLIC_SUPABASE_URL!
const supabaseKey  = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!

export const supabase = createClient(supabaseUrl, supabaseKey)

// ── Tipos de base de datos ──────────────────────────────────────────────────
export type Plan   = 'free' | 'basic' | 'pro' | 'enterprise'
export type PlanStatus = 'pending' | 'active' | 'expired' | 'cancelled'

export interface Profile {
  id:               string
  email:            string
  full_name?:       string
  avatar_url?:      string
  plan:             Plan
  plan_status:      PlanStatus
  plan_started_at?: string
  plan_expires_at?: string
  payment_method?:  string
  max_presentations: number
  max_storage_mb:   number
  max_devices:      number
  country?:         string
  whatsapp_phone?:  string
  created_at:       string
  updated_at:       string
}

export interface Presentation {
  id:           string
  user_id:      string
  title:        string
  description?: string
  thumbnail_url?: string
  file_count:   number
  total_size_mb: number
  type:         'slideshow' | 'gallery' | 'video' | 'mixed'
  is_public:    boolean
  view_count:   number
  created_at:   string
  updated_at:   string
}

export interface SubscriptionRequest {
  id:               string
  user_id?:         string
  email:            string
  plan_requested:   string
  price_usd?:       number
  whatsapp_phone?:  string
  user_message?:    string
  status:           'pending' | 'contacted' | 'paid' | 'activated' | 'rejected'
  admin_notes?:     string
  payment_reference?: string
  created_at:       string
}

// ── Helpers de autenticación ────────────────────────────────────────────────
export async function getProfile(): Promise<Profile | null> {
  const { data: { user } } = await supabase.auth.getUser()
  if (!user) return null
  const { data } = await supabase
    .from('profiles')
    .select('*')
    .eq('id', user.id)
    .single()
  return data
}

export function isPlanActive(profile: Profile | null): boolean {
  if (!profile) return false
  if (profile.plan_status !== 'active') return false
  if (profile.plan_expires_at) {
    return new Date(profile.plan_expires_at) > new Date()
  }
  return true
}
