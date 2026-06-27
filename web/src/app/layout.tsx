import type { Metadata } from 'next'
import './globals.css'
import { Navbar }   from '@/components/Navbar'
import { WaFab }    from '@/components/WaFab'

export const metadata: Metadata = {
  title:       'GestureOS — Control Gestual de Presentaciones',
  description: 'Controla tus presentaciones con gestos naturales de manos. Sin ratón, sin teclado. Solo tú, tu cámara y el movimiento.',
  keywords:    'gestos, presentaciones, control gestual, sin ratón, MediaPipe, proyector',
  openGraph: {
    title:       'GestureOS',
    description: 'Control gestual de presentaciones en tiempo real',
    type:        'website',
  },
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <body>
        <Navbar />
        <main>{children}</main>
        <WaFab />
      </body>
    </html>
  )
}
