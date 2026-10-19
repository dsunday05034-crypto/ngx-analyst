/**
 * SideRays WebGL2 Component (React Bits port for Vanilla JS & Jinja2)
 * High-performance, GPU-accelerated volumetric light rays with mouse tracking and shimmer.
 */

(function (global) {
  'use strict';

  const PIXEL_BUDGET = 2.4e6;
  const TAU = Math.PI * 2;

  const ORIGINS = {
    'top-right': { flipX: 0, flipY: 0, side: 0 },
    'top-left': { flipX: 1, flipY: 0, side: 0 },
    'bottom-right': { flipX: 0, flipY: 1, side: 0 },
    'bottom-left': { flipX: 1, flipY: 1, side: 0 },
    right: { flipX: 0, flipY: 0, side: 1 },
    left: { flipX: 1, flipY: 0, side: 1 }
  };

  const VERTEX = `#version 300 es
const vec2 corners[3] = vec2[3](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
void main() {
  gl_Position = vec4(corners[gl_VertexID], 0.0, 1.0);
}`;

  const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 uResolution;
uniform float uTime;
uniform vec3 uColorA;
uniform vec3 uColorB;
uniform float uBlend;
uniform float uIntensity;
uniform float uSpread;
uniform float uDensity;
uniform float uSharpness;
uniform float uFalloff;
uniform float uGlow;
uniform float uSaturation;
uniform float uDust;
uniform float uOpacity;
uniform float uReveal;
uniform float uLight;
uniform vec3 uFrame;
uniform float uAim;
uniform vec3 uFocus;
uniform float uSway;
out vec4 fragColor;

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = p - i;
  vec2 w = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  float a = hash(i);
  float b = hash(i + vec2(1.0, 0.0));
  float c = hash(i + vec2(0.0, 1.0));
  float d = hash(i + vec2(1.0, 1.0));
  return mix(mix(a, b, w.x), mix(c, d, w.x), w.y);
}

float shafts(float u, float t, float seed, float aa) {
  float sway = (0.4 * sin(t * 0.31 + seed) + 0.24 * sin(t * 0.17 + seed * 2.3)) * uSway;
  float n = 0.7 * noise(vec2(u + sway + seed, t * 0.3)) + 0.3 * noise(vec2(u * 2.4 + sway * 1.5 + seed * 1.7, t * 0.45 + 3.0));
  float width = mix(0.5, 0.1, uSharpness);
  float s = mix(smoothstep(0.5 - width, 0.5 + width, n), 0.5, aa);
  return mix(0.05, 1.0, s);
}

float motes(vec2 p, float cell, float t, float seed) {
  p += vec2(t * 0.021, -t * 0.013) + seed * 7.31;
  vec2 grid = p / cell;
  vec2 id = floor(grid);
  vec2 f = grid - id;
  float h = hash(id + seed);
  if (h > 0.5) return 0.0;
  vec2 center = 0.25 + 0.5 * vec2(hash(id + 1.7 + seed), hash(id + 3.1 + seed));
  center += 0.1 * vec2(sin(t * 0.7 + h * 31.0), cos(t * 0.6 + h * 23.0));
  float size = mix(0.035, 0.09, hash(id + 5.3 + seed));
  float edge = length(fwidth(grid)) * 0.7;
  float twinkle = 0.55 + 0.45 * sin(t * 1.9 + h * 41.0);
  return (1.0 - smoothstep(size - edge, size + edge, length(f - center))) * twinkle;
}

void main() {
  float aspect = uResolution.x / uResolution.y;
  vec2 q = (gl_FragCoord.xy - 0.5 * uResolution) / uResolution.y;
  if (uFrame.x > 0.5) q.x = -q.x;
  if (uFrame.y > 0.5) q.y = -q.y;
  vec2 source = uFrame.z > 0.5 ? vec2(aspect * 0.5 + 0.42, 0.3) : vec2(aspect * 0.5 + 0.1, 0.62);
  float heading = (uFrame.z > 0.5 ? 3.42 : -2.48) + uAim + 0.035 * sin(uTime * 0.21) * uSway;
  vec2 v = q - source;
  float r = length(v);
  float angle = mod(atan(v.y, v.x) - heading + 3.14159265, 6.28318531) - 3.14159265;
  float t = uTime;
  float u = angle * uDensity;
  float aa = smoothstep(0.12, 0.45, fwidth(u));
  float offset = uSpread * 0.22;
  float fanA = exp(-pow((angle + offset) / uSpread, 2.0) * 1.4);
  float fanB = exp(-pow((angle - offset) / (uSpread * 1.15), 2.0) * 1.4);
  float focus = 1.0 + uFocus.z * exp(-pow((angle - uFocus.x) / uFocus.y, 2.0));
  float lightA = fanA * shafts(u, t, 0.0, aa) * focus;
  float lightB = fanB * shafts(u * 0.83, t * 0.6, 17.0, aa) * focus;
  float reach = 1.0 / (1.0 + pow(r / 0.4, uFalloff));
  vec3 glowColor = mix(uColorA, uColorB, uBlend);
  vec3 light = (uColorA * lightA * (1.0 - uBlend) + uColorB * lightB * uBlend) * 2.0 * reach;
  light += glowColor * uGlow * exp(-pow(r / 0.4, 2.0));
  if (uDust > 0.0) {
    float sparkle = motes(q, 0.06, t, 0.0) + 0.7 * motes(q, 0.038, t * 0.8, 9.0);
    light += mix(glowColor, vec3(1.0), 0.6) * sparkle * (lightA + lightB) * reach * uDust * 2.5;
  }
  light *= uIntensity * (1.0 - smoothstep(uReveal * 2.6 - 0.45, uReveal * 2.6, r)) * smoothstep(0.0, 0.35, uReveal);
  float gray = dot(light, vec3(0.2126, 0.7152, 0.0722));
  light = max(mix(vec3(gray), light, uSaturation), 0.0);
  float peak = max(light.r, max(light.g, light.b));
  float grain = (fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5) / 255.0;
  if (uLight > 0.5) {
    vec3 ink = pow(light / max(peak, 1e-4), vec3(2.0)) * 0.75;
    float alpha = clamp(pow(1.0 - exp(-peak * 2.6), 2.5) * 0.9 * uOpacity + grain, 0.0, 1.0);
    fragColor = vec4(pow(ink, vec3(1.0 / 2.2)) * alpha, alpha);
    return;
  }
  float mapped = 1.0 - exp(-peak);
  vec3 tone = light * (mapped / max(peak, 1e-4));
  tone = mix(tone, vec3(mapped), smoothstep(0.7, 1.0, mapped) * 0.55);
  vec3 shown = clamp(tone * uOpacity, 0.0, 1.0);
  float alpha = max(shown.r, max(shown.g, shown.b));
  vec3 color = clamp(shown * alpha + grain, 0.0, 1.0);
  fragColor = vec4(min(color, vec3(alpha)), alpha);
}`;

  const clamp = (val, min, max) => Math.min(max, Math.max(min, val));
  const wrapAngle = angle => ((((angle + Math.PI) % TAU) + TAU) % TAU) - Math.PI;

  const parseColor = value => {
    const text = String(value || '').trim();
    const hex = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(text);
    if (hex) {
      const full = hex[1].length === 3 ? hex[1].replace(/./g, d => d + d) : hex[1];
      return [0, 2, 4].map(idx => parseInt(full.slice(idx, idx + 2), 16) / 255);
    }
    const rgb = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)/i.exec(text);
    if (rgb) return [rgb[1], rgb[2], rgb[3]].map(ch => clamp(parseFloat(ch) / 255, 0, 1));
    return [1, 1, 1];
  };

  const geometryFor = (frame, aspect) => ({
    source: frame.side ? [aspect * 0.5 + 0.42, 0.3] : [aspect * 0.5 + 0.1, 0.62],
    heading: frame.side ? 3.42 : -2.48
  });

  const compile = (gl, type, source) => {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      console.error(gl.getShaderInfoLog(shader));
      gl.deleteShader(shader);
      return null;
    }
    return shader;
  };

  const link = gl => {
    const vertex = compile(gl, gl.VERTEX_SHADER, VERTEX);
    const fragment = compile(gl, gl.FRAGMENT_SHADER, FRAGMENT);
    const program = vertex && fragment ? gl.createProgram() : null;
    if (!vertex || !fragment || !program) {
      if (vertex) gl.deleteShader(vertex);
      if (fragment) gl.deleteShader(fragment);
      return null;
    }
    gl.attachShader(program, vertex);
    gl.attachShader(program, fragment);
    gl.linkProgram(program);
    gl.deleteShader(vertex);
    gl.deleteShader(fragment);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      console.error(gl.getProgramInfoLog(program));
      gl.deleteProgram(program);
      return null;
    }
    const uniforms = {};
    const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS);
    for (let index = 0; index < count; index++) {
      const info = gl.getActiveUniform(program, index);
      if (info) uniforms[info.name] = gl.getUniformLocation(program, info.name);
    }
    return { program, uniforms };
  };

  class SideRays {
    constructor(options = {}) {
      this.container = typeof options.container === 'string'
        ? document.querySelector(options.container)
        : options.container;

      if (!this.container) {
        console.warn('SideRays: container element not found.');
        return;
      }

      this.options = Object.assign({
        rayColor1: '#FFC46B',
        rayColor2: '#96c8ff',
        blend: 0.6,
        origin: 'top-right',
        speed: 2.5,
        intensity: 2,
        spread: 2,
        density: 5,
        sharpness: 0.5,
        tilt: 0,
        falloff: 1.6,
        glow: 1,
        saturation: 1,
        dust: 0,
        followMouse: true,
        mouseInfluence: 0.5,
        intro: true,
        lightMode: false,
        opacity: 1,
        maxDevicePixelRatio: 2
      }, options);

      this.init();
    }

    init() {
      // Create canvas if not already in container
      let canvas = this.container.querySelector('canvas.side-rays__canvas');
      if (!canvas) {
        canvas = document.createElement('canvas');
        canvas.className = 'side-rays__canvas';
        canvas.setAttribute('aria-hidden', 'true');
        canvas.style.position = 'absolute';
        canvas.style.inset = '0';
        canvas.style.display = 'block';
        canvas.style.width = '100%';
        canvas.style.height = '100%';
        canvas.style.pointerEvents = 'none';
        this.container.appendChild(canvas);
      }
      this.canvas = canvas;

      this.gl = canvas.getContext('webgl2', {
        alpha: true,
        premultipliedAlpha: true,
        antialias: false,
        depth: false,
        stencil: false,
        powerPreference: 'high-performance'
      });

      if (!this.gl) {
        console.warn('SideRays: WebGL2 not supported in this browser.');
        return;
      }

      this.shader = link(this.gl);
      if (!this.shader) return;

      this.updateSettings();
      this.setupState();
      this.bindEvents();
      this.resize();
      this.wake();
    }

    updateSettings(newOpts = {}) {
      Object.assign(this.options, newOpts);
      const o = this.options;
      this.settings = {
        colorA: parseColor(o.rayColor1),
        colorB: parseColor(o.rayColor2),
        blend: clamp(o.blend, 0, 1),
        frame: ORIGINS[o.origin] ?? ORIGINS['top-right'],
        speed: Math.max(0, o.speed) * 0.4,
        intensity: Math.max(0, o.intensity) * 0.75,
        spread: clamp(o.spread, 0.1, 8) * 0.225,
        density: clamp(o.density, 1, 40),
        sharpness: clamp(o.sharpness, 0, 1),
        tilt: (clamp(o.tilt, -180, 180) * Math.PI) / 180,
        falloff: clamp(o.falloff, 0.2, 6),
        glow: Math.max(0, o.glow) * 1.2,
        saturation: Math.max(0, o.saturation),
        dust: clamp(o.dust, 0, 1),
        followMouse: o.followMouse,
        mouseInfluence: clamp(o.mouseInfluence, 0, 1),
        intro: o.intro,
        light: o.lightMode,
        opacity: clamp(o.opacity, 0, 1),
        maxRatio: clamp(o.maxDevicePixelRatio, 0.5, 3)
      };
    }

    setupState() {
      const gl = this.gl;
      this.reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      this.vao = gl.createVertexArray();
      this.size = { width: 1, height: 1 };
      this.pointer = { x: 0, y: 0, inside: false };
      this.aim = { value: 0, velocity: 0 };
      this.focus = { angle: 0, strength: 0 };
      this.time = Math.random() * 100;
      this.reveal = this.settings.intro && !this.reduced ? 0 : 1;
      this.raf = 0;
      this.last = 0;
      this.visible = true;
      this.pageVisible = document.visibilityState !== 'hidden';
      this.lost = false;
    }

    resize() {
      if (!this.container || !this.canvas) return;
      const s = this.settings;
      const rect = this.container.getBoundingClientRect();
      const cssWidth = Math.max(1, rect.width);
      const cssHeight = Math.max(1, rect.height);
      const ratio = Math.min(
        window.devicePixelRatio || 1,
        s.maxRatio,
        Math.sqrt(PIXEL_BUDGET / (cssWidth * cssHeight))
      );
      const width = Math.max(1, Math.round(cssWidth * ratio));
      const height = Math.max(1, Math.round(cssHeight * ratio));
      if (this.canvas.width !== width || this.canvas.height !== height) {
        this.canvas.width = width;
        this.canvas.height = height;
      }
      this.size.width = cssWidth;
      this.size.height = cssHeight;
    }

    pointerAngle(s) {
      let x = (this.pointer.x - this.size.width / 2) / this.size.height;
      let y = (this.size.height / 2 - this.pointer.y) / this.size.height;
      if (s.frame.flipX) x = -x;
      if (s.frame.flipY) y = -y;
      const { source, heading } = geometryFor(s.frame, this.size.width / this.size.height);
      return wrapAngle(Math.atan2(y - source[1], x - source[0]) - heading - s.tilt);
    }

    frame(now) {
      this.raf = 0;
      if (this.lost || !this.gl || !this.shader) return;
      const s = this.settings;
      const gl = this.gl;
      const dt = clamp((now - this.last) / 1000 || 0, 0, 0.05);
      this.last = Math.max(this.last, now);
      this.time += dt * s.speed * (this.reduced ? 0.3 : 1);
      if (this.reveal < 1) this.reveal = Math.min(1, this.reveal + dt / 1.6);

      const tracking = s.followMouse && this.pointer.inside && !this.reduced;
      const pointed = tracking ? this.pointerAngle(s) : 0;
      const target = tracking ? clamp(pointed, -s.spread, s.spread) * s.mouseInfluence : 0;
      const focusTarget = tracking ? s.mouseInfluence : 0;
      const ease = 1 - Math.exp(-dt * 6);
      if (tracking) {
        this.focus.angle += (clamp(pointed - this.aim.value, -s.spread * 1.5, s.spread * 1.5) - this.focus.angle) * ease;
      }
      this.focus.strength += (focusTarget - this.focus.strength) * ease;
      const stiffness = 18;
      const damping = 2 * Math.sqrt(stiffness);
      this.aim.velocity += ((target - this.aim.value) * stiffness - this.aim.velocity * damping) * dt;
      this.aim.value += this.aim.velocity * dt;

      gl.viewport(0, 0, this.canvas.width, this.canvas.height);
      gl.useProgram(this.shader.program);
      gl.bindVertexArray(this.vao);
      const u = this.shader.uniforms;
      gl.uniform2f(u.uResolution, this.canvas.width, this.canvas.height);
      gl.uniform1f(u.uTime, this.time);
      gl.uniform3f(u.uColorA, s.colorA[0], s.colorA[1], s.colorA[2]);
      gl.uniform3f(u.uColorB, s.colorB[0], s.colorB[1], s.colorB[2]);
      gl.uniform1f(u.uBlend, s.blend);
      gl.uniform1f(u.uIntensity, s.intensity);
      gl.uniform1f(u.uSpread, s.spread);
      gl.uniform1f(u.uDensity, s.density);
      gl.uniform1f(u.uSharpness, s.sharpness);
      gl.uniform1f(u.uFalloff, s.falloff);
      gl.uniform1f(u.uGlow, s.glow);
      gl.uniform1f(u.uSaturation, s.saturation);
      gl.uniform1f(u.uDust, s.dust);
      gl.uniform1f(u.uOpacity, s.opacity);
      gl.uniform1f(u.uReveal, 1 - Math.pow(1 - this.reveal, 3));
      gl.uniform1f(u.uLight, s.light ? 1 : 0);
      gl.uniform3f(u.uFrame, s.frame.flipX, s.frame.flipY, s.frame.side);
      gl.uniform1f(u.uAim, s.tilt + this.aim.value);
      gl.uniform3f(u.uFocus, this.focus.angle, Math.max(0.06, s.spread * 0.25), this.focus.strength * 1.4);
      gl.uniform1f(u.uSway, this.reduced ? 0 : 1);
      gl.drawArrays(gl.TRIANGLES, 0, 3);

      const settling =
        Math.abs(target - this.aim.value) > 1e-4 ||
        Math.abs(this.aim.velocity) > 1e-4 ||
        Math.abs(focusTarget - this.focus.strength) > 1e-3;
      const busy = (s.speed > 0 && !this.reduced) || this.reveal < 1 || settling;
      if (busy && this.visible && this.pageVisible) {
        this.raf = requestAnimationFrame(this.frame.bind(this));
      }
    }

    wake() {
      if (this.raf || this.lost || !this.visible || !this.pageVisible) return;
      this.last = performance.now();
      this.raf = requestAnimationFrame(this.frame.bind(this));
    }

    bindEvents() {
      this._onPointerMove = event => {
        const rect = this.container.getBoundingClientRect();
        this.pointer.x = event.clientX - rect.left;
        this.pointer.y = event.clientY - rect.top;
        this.pointer.inside =
          event.clientX >= rect.left &&
          event.clientX <= rect.right &&
          event.clientY >= rect.top &&
          event.clientY <= rect.bottom;
        this.wake();
      };

      this._onLeave = () => {
        this.pointer.inside = false;
        this.wake();
      };

      this._onPointerUp = event => {
        if (event.pointerType !== 'mouse') this._onLeave();
      };

      window.addEventListener('pointermove', this._onPointerMove, { passive: true });
      window.addEventListener('pointerup', this._onPointerUp, { passive: true });
      window.addEventListener('pointercancel', this._onPointerUp, { passive: true });
      document.documentElement.addEventListener('pointerleave', this._onLeave);

      this._onLost = event => {
        event.preventDefault();
        this.lost = true;
        cancelAnimationFrame(this.raf);
        this.raf = 0;
      };

      this._onRestored = () => {
        this.lost = false;
        this.init();
      };

      this.canvas.addEventListener('webglcontextlost', this._onLost);
      this.canvas.addEventListener('webglcontextrestored', this._onRestored);

      this.resizeObserver = new ResizeObserver(() => {
        this.resize();
        this.wake();
      });
      this.resizeObserver.observe(this.container);

      this.intersectionObserver = new IntersectionObserver(entries => {
        this.visible = entries.some(entry => entry.isIntersecting);
        this.wake();
      });
      this.intersectionObserver.observe(this.container);

      this._onVisibility = () => {
        this.pageVisible = document.visibilityState !== 'hidden';
        this.wake();
      };
      document.addEventListener('visibilitychange', this._onVisibility);
    }

    destroy() {
      cancelAnimationFrame(this.raf);
      if (this.resizeObserver) this.resizeObserver.disconnect();
      if (this.intersectionObserver) this.intersectionObserver.disconnect();
      window.removeEventListener('pointermove', this._onPointerMove);
      window.removeEventListener('pointerup', this._onPointerUp);
      window.removeEventListener('pointercancel', this._onPointerUp);
      document.documentElement.removeEventListener('pointerleave', this._onLeave);
      document.removeEventListener('visibilitychange', this._onVisibility);
      if (this.gl && !this.gl.isContextLost()) {
        if (this.vao) this.gl.deleteVertexArray(this.vao);
        if (this.shader && this.shader.program) this.gl.deleteProgram(this.shader.program);
      }
    }
  }

  global.SideRays = SideRays;
})(typeof window !== 'undefined' ? window : this);

