import { useEffect, useRef, type MutableRefObject } from 'react'
import './particle-agent.css'

type PointerState = { x: number; y: number; on: boolean }
type ParticleAgentProps = { className?: string; state?: 'idle' | 'thinking'; followCursor?: boolean; pointerRef?: MutableRefObject<PointerState> }
type Particle = { x: number; y: number; z: number; nx: number; ny: number; nz: number; scatter: number; size: number; phase: number }

type Vec3 = [number, number, number]
type Shape = { pos: Float32Array; nor: Float32Array }
const BUST_TOP = 1
const BUST_BOTTOM = -1.1
const BUST_LIFT = 0.05
const NECK = 0.16
const SHOULDER = 1.0
const COLLAR = -0.1

function mulberry(seed: number) {
  let a = seed
  return () => {
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const clamp01 = (x: number) => Math.min(1, Math.max(0, x))
function smooth(a: number, b: number, x: number) {
  const t = clamp01((x - a) / (b - a))
  return t * t * (3 - 2 * t)
}
function smoothMax(a: number, b: number, k: number) {
  const h = Math.max(k - Math.abs(a - b), 0) / k
  return Math.max(a, b) + h * h * k * 0.25
}
function normalize(v: Vec3): Vec3 {
  const l = Math.hypot(v[0], v[1], v[2]) || 1
  return [v[0] / l, v[1] / l, v[2] / l]
}
function collect(count: number, each: (i: number) => [Vec3, Vec3]): Shape {
  const pos = new Float32Array(count * 3)
  const nor = new Float32Array(count * 3)
  for (let i = 0; i < count; i++) {
    const [p, n] = each(i)
    pos.set(p, i * 3)
    nor.set(n, i * 3)
  }
  return { pos, nor }
}

function section(y: number) {
  const t = (y - 0.5) / 0.5
  let hx = 0
  let hz = 0
  if (Math.abs(t) < 1) {
    const c = Math.sqrt(1 - t * t)
    hx = 0.37 * c * (1 + 0.3 * t)
    hz = 0.42 * c * (1 + 0.2 * t)
  }
  let bx = 0
  let bz = 0
  if (y < 0.3) {
    const slope = NECK + (COLLAR - y) * 1.9
    bx = -smoothMax(-smoothMax(NECK, slope, 0.16), -SHOULDER, 0.3)
    bz = NECK + 0.14 * smooth(COLLAR, COLLAR - 0.5, y)
  }
  return {
    rx: smoothMax(hx, bx, 0.03),
    rz: smoothMax(hz, bz, 0.03),
    cz: -0.03 + 0.07 * smooth(-0.1, 0.25, y),
    n: 2 + 0.6 * smooth(COLLAR - 0.05, COLLAR - 0.55, y),
  }
}

function bustPoint(y: number, theta: number): Vec3 {
  const { rx, rz, cz, n } = section(y)
  const c = Math.cos(theta)
  const s = Math.sin(theta)
  const e = 2 / n
  return [rx * Math.sign(c) * Math.abs(c) ** e, y, cz + rz * Math.sign(s) * Math.abs(s) ** e]
}

function buildBust(count: number): Shape {
  const rand = mulberry(7)
  const STEPS = 600
  const dy = (BUST_TOP - BUST_BOTTOM) / STEPS
  const cdf = new Float32Array(STEPS)
  let total = 0
  for (let i = 0; i < STEPS; i++) {
    const a = section(BUST_TOP - i * dy)
    const b = section(BUST_TOP - (i + 1) * dy)
    const girth = a.rx + a.rz + b.rx + b.rz
    const slope = Math.hypot(dy, (b.rx + b.rz - a.rx - a.rz) / 2)
    total += girth * slope
    cdf[i] = total
  }
  const EPS = 0.004
  return collect(count, () => {
    const pick = rand() * total
    let lo = 0
    let hi = STEPS - 1
    while (lo < hi) {
      const mid = (lo + hi) >> 1
      if (cdf[mid] < pick) lo = mid + 1
      else hi = mid
    }
    const y = BUST_TOP - (lo + rand()) * dy
    const { rx, rz } = section(y)
    const big = Math.max(rx, rz) || 1
    let theta = 0
    for (let tries = 0; tries < 12; tries++) {
      theta = rand() * Math.PI * 2
      const speed = Math.hypot(rx * Math.sin(theta), rz * Math.cos(theta))
      if (rand() * big <= speed) break
    }
    const p = bustPoint(y, theta)
    const a = bustPoint(y, theta + EPS)
    const b = bustPoint(y, theta - EPS)
    const c = bustPoint(y + EPS, theta)
    const d = bustPoint(y - EPS, theta)
    const tu: Vec3 = [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
    const tv: Vec3 = [c[0] - d[0], c[1] - d[1], c[2] - d[2]]
    let n = normalize([tu[1] * tv[2] - tu[2] * tv[1], tu[2] * tv[0] - tu[0] * tv[2], tu[0] * tv[1] - tu[1] * tv[0]])
    const out = p[0] * n[0] + (Math.max(0, y - 0.5) + 0.05) * n[1] + (p[2] - section(y).cz) * n[2]
    if (out < 0) n = [-n[0], -n[1], -n[2]]
    p[1] += BUST_LIFT
    return [p, n]
  })
}

const VERTEX_SHADER = `
attribute vec3 aPosition;
attribute vec3 aNormal;
attribute float aScatter;
attribute float aSize;
attribute float aPhase;
uniform float uTime;
uniform float uProgress;
uniform vec2 uCenter;
uniform vec2 uScale;
uniform float uSize;
uniform vec3 uPointer;
uniform vec2 uHead;
uniform float uReducedMotion;
varying float vAlpha;
vec3 turn(vec3 v, vec2 by) {
  float cy = cos(by.x);
  float sy = sin(by.x);
  float cp = cos(by.y);
  float sp = sin(by.y);
  vec3 a = vec3(cy * v.x + sy * v.z, v.y, -sy * v.x + cy * v.z);
  return vec3(a.x, cp * a.y - sp * a.z, sp * a.y + cp * a.z);
}
void main() {
  float settle = uProgress * uProgress * (3.0 - 2.0 * uProgress);
  vec3 scattered = aPosition + vec3(sin(aPhase * 7.0) * 1.5, cos(aPhase * 4.7) * 1.5, sin(aPhase * 9.1) * 1.2) * (1.0 - settle) * aScatter;
  float breathe = sin(uTime * 0.72 + aPhase) * 0.006 * (1.0 - uReducedMotion);
  vec3 p = mix(scattered, aPosition, settle);
  p.x += breathe + sin(aPhase * 2.0 + uTime * 0.4) * 0.003 * (1.0 - uReducedMotion);
  float hy = aPosition.y - 0.05;
  float bend = smoothstep(-0.05, 0.3, hy);
  vec3 pivot = vec3(0.0, 0.07, 0.0);
  vec3 n = normalize(aNormal);
  p = turn(p - pivot, uHead * bend) + pivot;
  n = turn(n, uHead * bend);
  vec2 body = vec2(sin(uTime * 0.4) * 0.05, sin(uTime * 0.31) * 0.02) * (1.0 - uReducedMotion);
  p = turn(p, body);
  n = turn(n, body);
  float perspective = 5.0 / (5.0 - p.z);
  vec2 screen = p.xy * perspective;
  vec2 away = screen - uPointer.xy;
  float near = exp(-dot(away, away) * 14.0) * uPointer.z;
  screen += normalize(away + 0.0001) * near * 0.09;
  gl_Position = vec4(uCenter + screen * uScale, 0.0, 1.0);
  vec3 toCamera = normalize(vec3(-p.xy, 5.0 - p.z));
  float facing = dot(n, toCamera);
  float rim = pow(1.0 - clamp(abs(facing), 0.0, 1.0), 2.4);
  float key = max(dot(n, normalize(vec3(-0.5, 0.8, 0.55))), 0.0);
  float bounce = max(dot(n, normalize(vec3(0.0, -0.85, 0.5))), 0.0);
  float light = 0.07 + 0.45 * key * key + 1.1 * rim + 0.7 * pow(bounce, 3.0);
  light += near * 0.45;
  light *= mix(0.1, 1.0, smoothstep(-0.2, 0.15, facing));
  float hemY = aPosition.y;
  float hem = smoothstep(-1.0, -0.3, hemY);
  light *= hem;
  light *= 0.85 + 0.15 * sin(uTime * 1.3 + aPhase * 40.0);
  vAlpha = clamp(light, 0.0, 1.0);
  gl_PointSize = max(1.0, uSize * (0.8 + 0.7 * light) * perspective * (0.75 + 0.5 * aSize));
}`

const FRAGMENT_SHADER = `
precision mediump float;
varying float vAlpha;
void main() {
  vec2 point = gl_PointCoord - vec2(0.5);
  float radius = length(point);
  float alpha = smoothstep(0.5, 0.25, radius) * vAlpha;
  gl_FragColor = vec4(vec3(alpha), alpha);
}`

function makeParticles() {
  const count = window.innerWidth < 640 ? 30000 : 70000
  const bust = buildBust(count)
  const particles: Particle[] = []
  const rand = mulberry(29)
  for (let i = 0; i < count; i += 1) {
    const offset = i * 3
    particles.push({ x: bust.pos[offset], y: bust.pos[offset + 1], z: bust.pos[offset + 2], nx: bust.nor[offset], ny: bust.nor[offset + 1], nz: bust.nor[offset + 2], scatter: .28 + rand() * .67, size: 1 + rand() * .42, phase: rand() * 12 })
  }
  return particles
}

function compileShader(gl: WebGLRenderingContext, type: number, source: string) {
  const shader = gl.createShader(type)
  if (!shader) throw new Error('WebGL shader allocation failed')
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const message = gl.getShaderInfoLog(shader) ?? 'Particle shader compilation failed'
    gl.deleteShader(shader)
    throw new Error(message)
  }
  return shader
}

function makeProgram(gl: WebGLRenderingContext) {
  const vertex = compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER)
  const fragment = compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER)
  const program = gl.createProgram()
  if (!program) throw new Error('WebGL program allocation failed')
  gl.attachShader(program, vertex)
  gl.attachShader(program, fragment)
  gl.linkProgram(program)
  gl.deleteShader(vertex)
  gl.deleteShader(fragment)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    const message = gl.getProgramInfoLog(program) ?? 'Particle program linking failed'
    gl.deleteProgram(program)
    throw new Error(message)
  }
  return program
}

const UNITS_PER_SLOT = 2.25

export function ParticleAgent({ className = '', state = 'idle', followCursor = true, pointerRef }: ParticleAgentProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const slotRef = useRef<HTMLDivElement>(null)
  const localPointer = useRef<PointerState>({ x: 0, y: 0, on: false })

  useEffect(() => {
    const canvas = canvasRef.current
    const slot = slotRef.current
    if (!canvas || !slot) return
    const gl = canvas.getContext('webgl', { alpha: true, antialias: true, powerPreference: 'low-power', premultipliedAlpha: true })
    if (!gl) return

    let program: WebGLProgram | null = null
    let particleBuffer: WebGLBuffer | null = null
    let frame = 0
    let disposed = false
    let contextLost = false
    let reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
    let progress = 0
    let startTime = 0
    const pointer = pointerRef ?? localPointer
    let dpr = Math.min(window.devicePixelRatio || 1, 2)
    let frameGeometry = { cx: 0, cy: 0, unit: 1 }
    let pointerX = 0
    let pointerY = 0
    let presence = 0
    let lookX = 0
    let lookY = 0
    let previousFrame = 0
    let renderFrame: ((now: number) => void) | null = null

    try {
      const liveProgram = makeProgram(gl)
      program = liveProgram
      const particles = makeParticles()
      const data = new Float32Array(particles.length * 9)
      particles.forEach((particle, index) => {
        const offset = index * 9
        data.set([particle.x, particle.y, particle.z, particle.nx, particle.ny, particle.nz, particle.scatter, particle.size, particle.phase], offset)
      })
      particleBuffer = gl.createBuffer()
      if (!particleBuffer) throw new Error('Particle buffer allocation failed')
      gl.bindBuffer(gl.ARRAY_BUFFER, particleBuffer)
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW)
      gl.useProgram(liveProgram)
      const stride = 9 * Float32Array.BYTES_PER_ELEMENT
      const attributes = [
        ['aPosition', 3, 0], ['aNormal', 3, 3], ['aScatter', 1, 6], ['aSize', 1, 7], ['aPhase', 1, 8],
      ] as const
      for (const [name, size, offset] of attributes) {
        const location = gl.getAttribLocation(liveProgram, name)
        if (location < 0) continue
        gl.enableVertexAttribArray(location)
        gl.vertexAttribPointer(location, size, gl.FLOAT, false, stride, offset * Float32Array.BYTES_PER_ELEMENT)
      }
      gl.enable(gl.BLEND)
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
      gl.clearColor(0, 0, 0, 0)
      gl.uniform1f(gl.getUniformLocation(liveProgram, 'uProgress'), 0)
      const uniforms = {
        center: gl.getUniformLocation(liveProgram, 'uCenter'),
        scale: gl.getUniformLocation(liveProgram, 'uScale'),
        size: gl.getUniformLocation(liveProgram, 'uSize'),
        pointer: gl.getUniformLocation(liveProgram, 'uPointer'),
        head: gl.getUniformLocation(liveProgram, 'uHead'),
        time: gl.getUniformLocation(liveProgram, 'uTime'),
        progress: gl.getUniformLocation(liveProgram, 'uProgress'),
        reduced: gl.getUniformLocation(liveProgram, 'uReducedMotion'),
      }
      gl.uniform3f(uniforms.pointer, 0, 0, 0)
      gl.uniform2f(uniforms.head, 0, 0)
      gl.uniform1f(uniforms.reduced, reducedMotion.matches ? 1 : 0)

      const resize = () => {
        if (!canvas || disposed) return
        dpr = Math.min(window.devicePixelRatio || 1, 2)
        const rect = canvas.getBoundingClientRect()
        const slotRect = slot.getBoundingClientRect()
        const width = Math.max(1, Math.round(rect.width * dpr))
        const height = Math.max(1, Math.round(rect.height * dpr))
        if (canvas.width !== width || canvas.height !== height) {
          canvas.width = width
          canvas.height = height
          gl.viewport(0, 0, width, height)
        }
        gl.useProgram(liveProgram)
        frameGeometry = {
          cx: slotRect.left - rect.left + slotRect.width / 2,
          cy: slotRect.top - rect.top + slotRect.height / 2,
          unit: slotRect.height / UNITS_PER_SLOT,
        }
        gl.uniform2f(uniforms.center, frameGeometry.cx / rect.width * 2 - 1, 1 - frameGeometry.cy / rect.height * 2)
        gl.uniform2f(uniforms.scale, frameGeometry.unit * 2 / rect.width, frameGeometry.unit * 2 / rect.height)
        gl.uniform1f(uniforms.size, Math.max(1, frameGeometry.unit * 0.0052) * dpr)
        if (reducedMotion.matches && renderFrame && !frame && !document.hidden) frame = requestAnimationFrame(renderFrame)
      }
      const observer = new ResizeObserver(resize)
      observer.observe(canvas)
      observer.observe(slot)
      resize()

      const onVisibility = () => {
        if (document.hidden) { cancelAnimationFrame(frame); frame = 0 }
        else if (!frame && !contextLost && !disposed) frame = requestAnimationFrame(render)
      }
      const onReducedMotion = (event: MediaQueryListEvent) => {
        gl.uniform1f(uniforms.reduced, event.matches ? 1 : 0)
        if (event.matches) {
          cancelAnimationFrame(frame)
          frame = 0
          startTime = 0
          previousFrame = 0
          if (!document.hidden && renderFrame) frame = requestAnimationFrame(renderFrame)
        } else if (!document.hidden && !frame) {
          startTime = 0
          previousFrame = 0
          frame = requestAnimationFrame(render)
        }
      }
      window.addEventListener('resize', resize)
      document.addEventListener('visibilitychange', onVisibility)
      reducedMotion.addEventListener('change', onReducedMotion)

      const render = (now: number) => {
        frame = 0
        if (disposed || contextLost || document.hidden) return
        if (!startTime) startTime = now
        const elapsed = reducedMotion.matches ? 0 : (now - startTime) / 1000
        const dt = previousFrame ? Math.min(0.033, (now - previousFrame) / 1000) : 1 / 60
        previousFrame = now
        const rect = canvas.getBoundingClientRect()
        if (!reducedMotion.matches) {
          const ux = (pointer.current.x - rect.left - frameGeometry.cx) / frameGeometry.unit
          const uy = -(pointer.current.y - rect.top - frameGeometry.cy) / frameGeometry.unit
          const quick = Math.min(1, dt * 12)
          const lazy = Math.min(1, dt * 3)
          presence += ((pointer.current.on ? 1 : 0) - presence) * Math.min(1, dt * 5)
          if (pointer.current.on) {
            pointerX += (ux - pointerX) * quick
            pointerY += (uy - pointerY) * quick
          }
          lookX += ((pointer.current.on ? Math.max(-1, Math.min(1, ux / 3.5)) : 0) - lookX) * lazy
          lookY += ((pointer.current.on ? Math.max(-1, Math.min(1, -uy / 3)) : 0) - lookY) * lazy
        } else {
          presence = 0
          lookX = 0
          lookY = 0
        }
        const follow = followCursor && state === 'idle' ? 1 : 0
        progress = reducedMotion.matches ? 1 : Math.min(1, elapsed / 1.35)
        gl.clear(gl.COLOR_BUFFER_BIT)
        gl.useProgram(liveProgram)
        gl.uniform1f(uniforms.time, state === 'thinking' ? elapsed * 1.35 : elapsed)
        gl.uniform1f(uniforms.progress, progress)
        gl.uniform3f(uniforms.pointer, pointerX, pointerY, presence)
        gl.uniform2f(uniforms.head, lookX * 0.5 * follow, lookY * 0.24 * follow)
        gl.uniform1f(uniforms.reduced, reducedMotion.matches ? 1 : 0)
        gl.drawArrays(gl.POINTS, 0, particles.length)
        if (!reducedMotion.matches) frame = requestAnimationFrame(render)
      }
      renderFrame = render
      if (!document.hidden) frame = requestAnimationFrame(render)

      return () => {
        disposed = true
        cancelAnimationFrame(frame)
        observer.disconnect()
        window.removeEventListener('resize', resize)
        document.removeEventListener('visibilitychange', onVisibility)
        reducedMotion.removeEventListener('change', onReducedMotion)
        if (particleBuffer) gl.deleteBuffer(particleBuffer)
        if (program) gl.deleteProgram(program)
      }
    } catch {
      if (particleBuffer) gl.deleteBuffer(particleBuffer)
      if (program) gl.deleteProgram(program)
      return
    }
  }, [followCursor, state, pointerRef])

  return <div className={`particle-agent ${className}`.trim()} aria-label="Animated particle portrait of an ML engineer" role="img" onPointerMove={(event) => { if (!pointerRef && event.pointerType !== 'touch') localPointer.current = { x: event.clientX, y: event.clientY, on: followCursor && state === 'idle' } }} onPointerLeave={() => { if (!pointerRef) localPointer.current = { ...localPointer.current, on: false } }}>
    <canvas ref={canvasRef} className="particle-agent-canvas" aria-hidden="true" />
    <div className="particle-agent-slot-wrap"><div ref={slotRef} className="particle-agent-slot" /></div>
  </div>
}

export default ParticleAgent
