/**
 * Escena WebGL2 del espectro: barras 3D con perspectiva, oleaje de barras bajas delante
 * (el pasado reciente de la música), reflejo en el suelo, haces de luz en los picos y chispas.
 * Sin dependencias. Solo dibuja: los niveles los calcula AudioSpectrum.vue.
 */
export const BARS = 48
const ROWS = 10 // fila 0 = ahora; el resto, lo que acaba de sonar
const SPARKS = 90
const FOV = Math.PI / 6

const PALETTE = `
vec3 palette(float x) {
  vec3 c[7] = vec3[7](vec3(.72,.14,1.), vec3(.16,.34,1.), vec3(.08,.76,1.), vec3(.55,.22,1.),
                      vec3(1.,.22,.46), vec3(1.,.52,.10), vec3(1.,.86,.16));
  float p = clamp(x, 0., 1.) * 5.999;
  int i = int(p);
  return mix(c[i], c[i + 1], smoothstep(0., 1., fract(p)));
}`

const BOX_VS = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
layout(location=0) in vec3 a_pos;
layout(location=1) in vec3 a_normal;
uniform sampler2D u_levels;
uniform mat4 u_view;
uniform float u_span;
uniform float u_mirror;
uniform int u_beam;
out vec2 v_uv; out vec3 v_normal; out vec3 v_color;
out float v_y; out float v_level; out float v_row;
${PALETTE}
void main() {
  int col = gl_InstanceID % ${BARS};
  int row = gl_InstanceID / ${BARS};
  float x = (float(col) + .5) / ${BARS}.;
  float level = texelFetch(u_levels, ivec2(col, row), 0).r;
  float back = float(row) / ${ROWS}.;
  float dome = pow(sin(3.14159 * x), .6);
  float height = row == 0 ? .05 + level * 1.32 : (.05 + level * .42 * (1. - back)) * mix(.5, 1., dome);
  float base = 0.;
  if (u_beam == 1) { // haz desde la barra hasta su pico, y la tapa luminosa
    float peak = texelFetch(u_levels, ivec2(col, ${ROWS}), 0).r;
    base = .05 + level * 1.32;
    height = max(.012, (peak - level) * 1.32 + .02);
    row = 0; back = 0.; level = peak;
  }
  float step_ = u_span / ${BARS}.;
  vec3 p = vec3((x - .5) * u_span + (a_pos.x - .5) * step_ * .8,
                base + a_pos.y * height,
                float(row) * .085 + (a_pos.z - .5) * .068);
  v_y = a_pos.y; v_level = level; v_row = back; v_normal = a_normal;
  v_uv = abs(a_normal.x) > .5 ? a_pos.zy : abs(a_normal.y) > .5 ? a_pos.xz : a_pos.xy;
  v_color = palette(x + back * .04);
  p.y *= u_mirror;
  gl_Position = u_view * vec4(p, 1.);
}`

const BOX_FS = `#version 300 es
precision highp float;
precision highp int;
in vec2 v_uv; in vec3 v_normal; in vec3 v_color;
in float v_y; in float v_level; in float v_row;
uniform float u_mirror;
uniform int u_beam;
out vec4 o;
void main() {
  if (u_beam == 1) {
    float cap = smoothstep(.9, 1., v_y);
    vec3 light = v_color * (.10 + .16 * v_y + cap * .9) * smoothstep(.04, .3, v_level);
    o = vec4(light, max(light.r, max(light.g, light.b)));
    return;
  }
  vec2 d = min(v_uv, 1. - v_uv) / max(fwidth(v_uv), vec2(1e-4));
  float edge = 1. - smoothstep(.4, 1.6, min(d.x, d.y));
  float shade = v_normal.y > .5 ? 1.25 : abs(v_normal.x) > .5 ? .38 : mix(.16, .95, pow(v_y, 1.3));
  vec3 color = v_color * shade * (.55 + .75 * v_level);
  color += (v_color * .75 + .12) * edge * (.35 + .65 * v_y);
  color += vec3(1.) * pow(v_y, 8.) * v_level * .28; // punta al rojo vivo
  color *= 1. - v_row * .55;
  float alpha = 1.;
  if (u_mirror < 0.) { alpha = .42 * (1. - v_y * .75) * (1. - v_row * .6); color *= alpha; }
  o = vec4(min(color, vec3(alpha)), alpha);
}`

const SPARK_VS = `#version 300 es
precision highp float;
precision highp int;
uniform mat4 u_view; uniform float u_span; uniform float u_time; uniform float u_energy; uniform float u_dpr;
out vec4 v_color;
${PALETTE}
float rnd(float n) { return fract(sin(n * 127.1) * 43758.5453); }
void main() {
  float id = float(gl_VertexID);
  float life = fract(u_time * (.08 + rnd(id) * .14) + rnd(id + 9.));
  float x = rnd(id + 3.) + sin(u_time * .6 + id) * .012;
  gl_Position = u_view * vec4((x - .5) * u_span, .05 + life * 1.35, (rnd(id + 5.) - .3) * .7, 1.);
  gl_PointSize = (1.5 + rnd(id + 7.) * 2.5) * u_dpr;
  v_color = vec4(palette(x) + .15, sin(life * 3.14159) * u_energy);
}`

const SPARK_FS = `#version 300 es
precision highp float;
precision highp int;
in vec4 v_color; out vec4 o;
void main() {
  float a = smoothstep(.5, .05, length(gl_PointCoord - .5)) * v_color.a;
  o = vec4(v_color.rgb * a, a);
}`

/** Cubo unidad: posición y normal de sus 36 vértices. */
function cube(): Float32Array<ArrayBuffer> {
  const out: number[] = []
  for (let axis = 0; axis < 3; axis += 1) {
    for (const side of [0, 1]) {
      for (const [u, v] of [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]] as const) {
        const pos = [0, 0, 0]
        pos[axis] = side
        pos[(axis + 1) % 3] = u
        pos[(axis + 2) % 3] = v
        const normal = [0, 0, 0]
        normal[axis] = side * 2 - 1
        out.push(...pos, ...normal)
      }
    }
  }
  return new Float32Array(out)
}

type Vec3 = [number, number, number]
const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
const dot = (a: Vec3, b: Vec3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const cross = (a: Vec3, b: Vec3): Vec3 => [
  a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0],
]
const unit = (a: Vec3): Vec3 => {
  const n = Math.hypot(...a)
  return [a[0] / n, a[1] / n, a[2] / n]
}

/** Proyección en perspectiva × cámara mirando a `target` (por columnas, como pide WebGL). */
function camera(eye: Vec3, target: Vec3, aspect: number): Float32Array<ArrayBuffer> {
  const z = unit(sub(eye, target))
  const x = unit(cross([0, 1, 0], z))
  const y = cross(z, x)
  const f = 1 / Math.tan(FOV / 2)
  const near = 0.1
  const far = 20
  const a = (far + near) / (near - far)
  const b = (2 * far * near) / (near - far)
  const t: Vec3 = [-dot(x, eye), -dot(y, eye), -dot(z, eye)]
  const m = new Float32Array(16)
  for (let i = 0; i < 3; i += 1) {
    m[i * 4] = (x[i]! * f) / aspect
    m[i * 4 + 1] = y[i]! * f
    m[i * 4 + 2] = z[i]! * a
    m[i * 4 + 3] = -z[i]!
  }
  m[12] = (t[0] * f) / aspect
  m[13] = t[1] * f
  m[14] = t[2] * a + b
  m[15] = -t[2]
  return m
}

export interface Scene {
  resize(width: number, height: number, dpr: number): void
  render(levels: Float32Array, peaks: Float32Array, energy: number, bass: number, seconds: number): void
  destroy(): void
}

/** null si el navegador no tiene WebGL2 (el componente dibuja entonces una versión plana). */
export function createScene(canvas: HTMLCanvasElement): Scene | null {
  const gl = canvas.getContext('webgl2', { alpha: true, antialias: true, powerPreference: 'low-power' })
  if (!gl) return null

  function build(vertex: string, fragment: string): WebGLProgram | null {
    const program = gl!.createProgram()
    for (const [type, source] of [[gl!.VERTEX_SHADER, vertex], [gl!.FRAGMENT_SHADER, fragment]] as const) {
      const shader = gl!.createShader(type)
      if (!shader) return null
      gl!.shaderSource(shader, source)
      gl!.compileShader(shader)
      gl!.attachShader(program, shader)
    }
    gl!.linkProgram(program)
    if (gl!.getProgramParameter(program, gl!.LINK_STATUS)) return program
    console.warn('Espectro 3D no disponible:', gl!.getProgramInfoLog(program))
    return null
  }
  const boxes = build(BOX_VS, BOX_FS)
  const sparks = build(SPARK_VS, SPARK_FS)
  if (!boxes || !sparks) return null

  const boxVao = gl.createVertexArray()
  gl.bindVertexArray(boxVao)
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
  gl.bufferData(gl.ARRAY_BUFFER, cube(), gl.STATIC_DRAW)
  gl.enableVertexAttribArray(0)
  gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0)
  gl.enableVertexAttribArray(1)
  gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12)
  const sparkVao = gl.createVertexArray()

  const data = new Uint8Array(BARS * (ROWS + 1)) // niveles por fila + una fila de picos
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture())
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1)
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, BARS, ROWS + 1, 0, gl.RED, gl.UNSIGNED_BYTE, data)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST)

  const box = (name: string): WebGLUniformLocation | null => gl.getUniformLocation(boxes, name)
  const spark = (name: string): WebGLUniformLocation | null => gl.getUniformLocation(sparks, name)
  const u = { view: box('u_view'), span: box('u_span'), mirror: box('u_mirror'), beam: box('u_beam') }
  const s = {
    view: spark('u_view'), span: spark('u_span'), time: spark('u_time'), energy: spark('u_energy'), dpr: spark('u_dpr'),
  }
  let aspect = 3
  let ratio = 1
  let shiftedAt = 0

  return {
    resize(width, height, dpr) {
      canvas.width = Math.round(width * dpr)
      canvas.height = Math.round(height * dpr)
      aspect = width / height
      ratio = dpr
      gl.viewport(0, 0, canvas.width, canvas.height)
    },
    render(levels, peaks, energy, bass, seconds) {
      // Cada 55 ms lo que sonaba avanza una fila hacia la cámara
      if (seconds - shiftedAt > 0.055 || seconds < shiftedAt) {
        data.copyWithin(BARS, 0, BARS * (ROWS - 1))
        shiftedAt = seconds
      }
      for (let i = 0; i < BARS; i += 1) {
        data[i] = Math.min(255, (levels[i] ?? 0) * 255)
        data[ROWS * BARS + i] = Math.min(255, (peaks[i] ?? 0) * 255)
      }
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, BARS, ROWS + 1, gl.RED, gl.UNSIGNED_BYTE, data)

      // La cámara oscila despacio y se acerca un poco con cada golpe de graves
      const distance = 4.1 - bass * 0.16
      const angle = Math.sin(seconds * 0.35) * 0.09
      const view = camera(
        [Math.sin(angle) * distance, 1.15 + Math.sin(seconds * 0.23) * 0.12, Math.cos(angle) * distance],
        [0, 0.38, 0], aspect,
      )
      const span = 2 * aspect * Math.tan(FOV / 2) * 4.1 * 0.9

      gl.depthMask(true) // antes de limpiar: si no, la profundidad del fotograma anterior se queda
      gl.clearColor(0, 0, 0, 0)
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
      gl.enable(gl.DEPTH_TEST)
      gl.enable(gl.BLEND)
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
      gl.useProgram(boxes)
      gl.bindVertexArray(boxVao)
      gl.uniformMatrix4fv(u.view, false, view)
      gl.uniform1f(u.span, span)
      gl.uniform1i(u.beam, 0)
      gl.uniform1f(u.mirror, -1)
      gl.drawArraysInstanced(gl.TRIANGLES, 0, 36, BARS * ROWS)
      gl.clear(gl.DEPTH_BUFFER_BIT)
      gl.uniform1f(u.mirror, 1)
      gl.drawArraysInstanced(gl.TRIANGLES, 0, 36, BARS * ROWS)

      // Luz aditiva: haces y chispas
      gl.depthMask(false)
      gl.blendFunc(gl.ONE, gl.ONE)
      gl.uniform1i(u.beam, 1)
      gl.drawArraysInstanced(gl.TRIANGLES, 0, 36, BARS)
      gl.useProgram(sparks)
      gl.bindVertexArray(sparkVao)
      gl.uniformMatrix4fv(s.view, false, view)
      gl.uniform1f(s.span, span)
      gl.uniform1f(s.time, seconds)
      gl.uniform1f(s.energy, energy)
      gl.uniform1f(s.dpr, ratio)
      gl.drawArrays(gl.POINTS, 0, SPARKS)
    },
    destroy() {
      gl.getExtension('WEBGL_lose_context')?.loseContext()
    },
  }
}
