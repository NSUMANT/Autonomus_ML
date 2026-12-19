type BrandLogoProps = {
  variant?: 'black' | 'white'
  size?: 'sidebar' | 'auth' | 'hero'
  className?: string
  label?: string
}

const sourceByVariant = {
  black: '/brand/orbit-black.png',
  white: '/brand/orbit-white.png',
} as const

/** The official Android orbital mark, hosted locally by Vite and the web image. */
export function BrandLogo({ variant = 'black', size = 'sidebar', className = '', label = 'Autonomous ML orbital sphere' }: BrandLogoProps) {
  return (
    <img
      className={`brand-logo brand-logo-${size} ${className}`.trim()}
      src={sourceByVariant[variant]}
      alt={label}
      width="512"
      height="512"
      decoding="async"
    />
  )
}
