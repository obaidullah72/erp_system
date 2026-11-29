import { useEffect, useRef } from 'react'

export default function RadialPulseLoader({
  size = 112, color = '#0d9488', text = 'Preparing your workspace…', showText = true, fullScreen = false,
  description = 'Connecting to your business workspace.',
  decorative = false,
}) {
  const canvasRef = useRef(null)
  const animationRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    if (!ctx) return

    const ratio = window.devicePixelRatio || 1
    canvas.width = size * ratio
    canvas.height = size * ratio
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
    let start = null

    function animate(timestamp) {
      if (start === null) start = timestamp
      const time = motion.matches ? 0 : (timestamp - start) * 0.06
      const center = size / 2
      ctx.clearRect(0, 0, size, size)
      for (let i = 0; i < 8; i++) {
        const angle = (i / 8) * Math.PI * 2
        const wave = Math.sin(time * 0.03 + i * 0.5)
        const pulse = wave * (size * 0.2) + size * 0.25
        const x = center + Math.cos(angle) * pulse
        const y = center + Math.sin(angle) * pulse
        ctx.beginPath()
        ctx.moveTo(center, center)
        ctx.lineTo(x, y)
        ctx.globalAlpha = Math.max(0.15, Math.min(1, 0.5 + wave * 0.5))
        ctx.strokeStyle = color
        ctx.lineWidth = 1.6
        ctx.stroke()
        ctx.globalAlpha = 1
        ctx.beginPath()
        ctx.arc(x, y, 2.5, 0, Math.PI * 2)
        ctx.fillStyle = color
        ctx.fill()
      }
      ctx.beginPath()
      ctx.arc(center, center, 3.5, 0, Math.PI * 2)
      ctx.fillStyle = color
      ctx.fill()
      if (!motion.matches) animationRef.current = requestAnimationFrame(animate)
    }

    function restart() {
      if (animationRef.current !== null) cancelAnimationFrame(animationRef.current)
      animationRef.current = null
      start = null
      animate(performance.now())
    }
    restart()
    motion.addEventListener('change', restart)
    return () => {
      if (animationRef.current !== null) cancelAnimationFrame(animationRef.current)
      motion.removeEventListener('change', restart)
    }
  }, [size, color])

  return <div className={`radial-pulse-loader${fullScreen ? ' radial-pulse-loader-screen' : ''}`} role={decorative ? undefined : 'status'} aria-live={decorative ? undefined : 'polite'} aria-busy={decorative ? undefined : true}>
    <div className="loader-orbit" aria-hidden="true"><canvas ref={canvasRef} style={{ width: size, height: size }} /></div>
    {!decorative && <div className={showText ? 'loader-copy' : 'sr-only'}>
      <p className="loader-text">{text}</p>
      {description && <p className="loader-description">{description}</p>}
    </div>}
  </div>
}
