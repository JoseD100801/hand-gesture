-- GestureOS — Supabase Schema v1.0
-- Ejecutar en el SQL Editor de Supabase Dashboard
-- https://supabase.com/dashboard → SQL Editor → New Query

-- ─────────────────────────────────────────────────────────────────────────────
-- EXTENSIONES
-- ─────────────────────────────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ─────────────────────────────────────────────────────────────────────────────
-- TABLA: profiles
-- Extiende auth.users con datos de suscripción y plan.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.profiles (
  id              UUID        PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  email           TEXT        UNIQUE NOT NULL,
  full_name       TEXT,
  avatar_url      TEXT,

  -- Plan y suscripción (gestionados manualmente por el admin via WhatsApp)
  plan            TEXT        NOT NULL DEFAULT 'free'
                              CHECK (plan IN ('free', 'basic', 'pro', 'enterprise')),
  plan_status     TEXT        NOT NULL DEFAULT 'pending'
                              CHECK (plan_status IN ('pending', 'active', 'expired', 'cancelled')),
  plan_started_at TIMESTAMPTZ,
  plan_expires_at TIMESTAMPTZ,
  payment_method  TEXT        DEFAULT 'whatsapp',
  payment_notes   TEXT,       -- Notas internas del admin (referencia de pago, etc.)

  -- Límites según plan
  max_presentations INT       DEFAULT 5,
  max_storage_mb    INT       DEFAULT 500,
  max_devices       INT       DEFAULT 1,

  -- Metadata
  country         TEXT        DEFAULT 'VE',
  whatsapp_phone  TEXT,       -- Teléfono del usuario para contacto
  created_at      TIMESTAMPTZ DEFAULT NOW(),
  updated_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- TABLA: presentations
-- Metadatos de cada presentación del usuario
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.presentations (
  id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id         UUID        NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
  title           TEXT        NOT NULL DEFAULT 'Sin título',
  description     TEXT,
  thumbnail_url   TEXT,
  file_count      INT         DEFAULT 0,
  total_size_mb   FLOAT       DEFAULT 0,
  folder_path     TEXT,       -- Ruta en Supabase Storage: {user_id}/presentations/{id}/

  -- Tipo de presentación
  type            TEXT        DEFAULT 'slideshow'
                              CHECK (type IN ('slideshow', 'gallery', 'video', 'mixed')),

  -- Configuración de gestos específica de esta presentación
  gesture_profile TEXT        DEFAULT 'default',

  -- Estado
  is_public       BOOLEAN     DEFAULT FALSE,
  view_count      INT         DEFAULT 0,

  created_at      TIMESTAMPTZ DEFAULT NOW(),
  updated_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- TABLA: media_files
-- Archivos individuales de cada presentación
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.media_files (
  id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
  presentation_id UUID        NOT NULL REFERENCES public.presentations(id) ON DELETE CASCADE,
  user_id         UUID        NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,

  name            TEXT        NOT NULL,
  storage_path    TEXT        NOT NULL,   -- path en Supabase Storage
  file_url        TEXT,
  mime_type       TEXT,
  size_bytes      BIGINT      DEFAULT 0,
  width           INT,
  height          INT,
  duration_sec    FLOAT,      -- Para videos
  sort_order      INT         DEFAULT 0,

  created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- TABLA: subscription_requests
-- Log de todas las solicitudes de suscripción via WhatsApp
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.subscription_requests (
  id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id         UUID        REFERENCES public.profiles(id) ON DELETE SET NULL,
  email           TEXT        NOT NULL,
  plan_requested  TEXT        NOT NULL,
  price_usd       DECIMAL(10,2),

  -- Datos de contacto
  whatsapp_phone  TEXT,
  user_message    TEXT,

  -- Estado del admin
  status          TEXT        DEFAULT 'pending'
                              CHECK (status IN ('pending', 'contacted', 'paid', 'activated', 'rejected')),
  admin_notes     TEXT,
  activated_at    TIMESTAMPTZ,
  activated_by    TEXT,       -- email del admin que activó

  -- Referencia del pago
  payment_reference TEXT,     -- Nro de confirmación, referencia de transferencia, etc.
  payment_method    TEXT      DEFAULT 'whatsapp',

  created_at      TIMESTAMPTZ DEFAULT NOW(),
  updated_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- TABLA: devices
-- Dispositivos registrados por usuario (límite según plan)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.devices (
  id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id         UUID        NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
  device_name     TEXT        NOT NULL,
  device_type     TEXT        DEFAULT 'desktop',
  os              TEXT,
  last_seen       TIMESTAMPTZ DEFAULT NOW(),
  is_active       BOOLEAN     DEFAULT TRUE,
  api_token       TEXT        UNIQUE DEFAULT encode(gen_random_bytes(32), 'hex'),
  created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- FUNCIONES Y TRIGGERS
-- ─────────────────────────────────────────────────────────────────────────────

-- Crear perfil automáticamente al registrarse
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER AS $$
BEGIN
  INSERT INTO public.profiles (id, email, full_name, avatar_url)
  VALUES (
    NEW.id,
    NEW.email,
    NEW.raw_user_meta_data->>'full_name',
    NEW.raw_user_meta_data->>'avatar_url'
  );
  RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
  AFTER INSERT ON auth.users
  FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- Actualizar updated_at automáticamente
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER set_profiles_updated_at
  BEFORE UPDATE ON public.profiles
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

CREATE TRIGGER set_presentations_updated_at
  BEFORE UPDATE ON public.presentations
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

CREATE TRIGGER set_subscription_requests_updated_at
  BEFORE UPDATE ON public.subscription_requests
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Función para activar plan (usada por el Admin Panel)
CREATE OR REPLACE FUNCTION public.activate_plan(
  p_user_id     UUID,
  p_plan        TEXT,
  p_days        INT,
  p_notes       TEXT DEFAULT ''
)
RETURNS VOID AS $$
DECLARE
  v_max_pres INT;
  v_max_stor INT;
  v_max_dev  INT;
BEGIN
  -- Límites según plan
  IF p_plan = 'basic' THEN
    v_max_pres := 5;   v_max_stor := 500;   v_max_dev := 1;
  ELSIF p_plan = 'pro' THEN
    v_max_pres := 30;  v_max_stor := 5120;  v_max_dev := 3;
  ELSIF p_plan = 'enterprise' THEN
    v_max_pres := 9999; v_max_stor := 51200; v_max_dev := 10;
  ELSE
    v_max_pres := 5;   v_max_stor := 500;   v_max_dev := 1;
  END IF;

  UPDATE public.profiles SET
    plan              = p_plan,
    plan_status       = 'active',
    plan_started_at   = NOW(),
    plan_expires_at   = NOW() + (p_days || ' days')::INTERVAL,
    max_presentations = v_max_pres,
    max_storage_mb    = v_max_stor,
    max_devices       = v_max_dev,
    payment_notes     = p_notes
  WHERE id = p_user_id;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- ─────────────────────────────────────────────────────────────────────────────
-- ROW LEVEL SECURITY (RLS)
-- ─────────────────────────────────────────────────────────────────────────────
ALTER TABLE public.profiles             ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.presentations        ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.media_files          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.subscription_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.devices              ENABLE ROW LEVEL SECURITY;

-- profiles: cada usuario solo ve/edita el suyo
CREATE POLICY "Users can view own profile"   ON public.profiles FOR SELECT USING (auth.uid() = id);
CREATE POLICY "Users can update own profile" ON public.profiles FOR UPDATE USING (auth.uid() = id);

-- presentations: CRUD solo del propietario
CREATE POLICY "Users manage own presentations" ON public.presentations
  FOR ALL USING (auth.uid() = user_id);

-- media_files: CRUD solo del propietario
CREATE POLICY "Users manage own media" ON public.media_files
  FOR ALL USING (auth.uid() = user_id);

-- subscription_requests: el usuario puede insertar y ver las suyas
CREATE POLICY "Users insert own requests" ON public.subscription_requests
  FOR INSERT WITH CHECK (auth.uid() = user_id OR user_id IS NULL);
CREATE POLICY "Users view own requests" ON public.subscription_requests
  FOR SELECT USING (auth.uid() = user_id);

-- devices: CRUD solo del propietario
CREATE POLICY "Users manage own devices" ON public.devices
  FOR ALL USING (auth.uid() = user_id);

-- ─────────────────────────────────────────────────────────────────────────────
-- STORAGE BUCKETS
-- Ejecutar después del schema
-- ─────────────────────────────────────────────────────────────────────────────
-- En Supabase Dashboard → Storage → New Bucket:
--
-- Bucket: "presentations"
--   - Public: FALSE (archivos privados)
--   - File size limit: 500MB por archivo
--   - Allowed MIME types: image/*, video/*, application/pdf
--
-- Bucket: "avatars"
--   - Public: TRUE
--   - File size limit: 2MB

-- ─────────────────────────────────────────────────────────────────────────────
-- ÍNDICES para performance
-- ─────────────────────────────────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_presentations_user_id  ON public.presentations(user_id);
CREATE INDEX IF NOT EXISTS idx_media_files_pres_id    ON public.media_files(presentation_id);
CREATE INDEX IF NOT EXISTS idx_sub_requests_status    ON public.subscription_requests(status);
CREATE INDEX IF NOT EXISTS idx_sub_requests_email     ON public.subscription_requests(email);
CREATE INDEX IF NOT EXISTS idx_profiles_plan_status   ON public.profiles(plan_status);

-- ─────────────────────────────────────────────────────────────────────────────
-- DATOS DE PRUEBA (opcional - comentar en producción)
-- ─────────────────────────────────────────────────────────────────────────────
-- Para probar el Admin Panel sin usuarios reales:
-- INSERT INTO public.subscription_requests (email, plan_requested, price_usd, whatsapp_phone, status)
-- VALUES ('test@ejemplo.com', 'pro', 24.99, '+584141234567', 'pending');
