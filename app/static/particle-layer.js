// Six samples per particle, newest first. Each vec4 packs two Mercator positions.
const TRAIL_POINTS = 6;
const STRIDE = (TRAIL_POINTS * 2 + 1) * Float32Array.BYTES_PER_ELEMENT;
const ATTRIBUTES = `
layout(location=0) in vec4 newest;
layout(location=1) in vec4 middle;
layout(location=2) in vec4 oldest;
layout(location=3) in float life;`;

const UPDATE = `#version 300 es
precision highp float;
precision highp int;
${ATTRIBUTES}
uniform highp isampler2D wind;
uniform vec4 grid;                  // lon0, lat0, signed dlon, dlat
uniform float scaleFactor;
uniform vec2 origin;                // common-space origin, 512 units per world
uniform vec4 bounds;                // visible part of the grid relative to origin
uniform float dt, speedScale;
uniform bool reset;
uniform uint tick;
out vec4 nextNewest, nextMiddle, nextOldest;
out float nextLife;

float random01(uint n) {
  n = (n ^ (n >> 16u)) * 0x7feb352du;
  n = (n ^ (n >> 15u)) * 0x846ca68bu;
  return float(n ^ (n >> 16u)) / 4294967296.0;
}
bool sampleWind(vec2 coord, out vec2 velocity) {
  ivec2 hi = textureSize(wind, 0) - 1;
  if (any(lessThan(coord, vec2(0))) || any(greaterThan(coord, vec2(hi)))) return false;
  ivec2 a = min(ivec2(floor(coord)), hi - 1);
  vec2 f = coord - vec2(a);
  ivec2 a00 = texelFetch(wind, a, 0).rg;
  ivec2 a10 = texelFetch(wind, a + ivec2(1, 0), 0).rg;
  ivec2 a01 = texelFetch(wind, a + ivec2(0, 1), 0).rg;
  ivec2 a11 = texelFetch(wind, a + ivec2(1, 1), 0).rg;
  if (any(equal(min(min(a00, a10), min(a01, a11)), ivec2(-32768)))) return false;
  velocity = mix(mix(vec2(a00), vec2(a10), f.x), mix(vec2(a01), vec2(a11), f.x), f.y) * scaleFactor;
  return true;
}
void main() {
  gl_Position = vec4(0, 0, 0, 1);
  vec2 world = (origin + newest.xy) / 512.0 - 0.5;
  float latitude = atan(sinh(world.y * 6.28318530718));
  vec2 coord = (vec2(world.x * 360.0, degrees(latitude)) - grid.xy) / grid.zw;
  vec2 velocity;
  if (!reset && life > dt && sampleWind(coord, velocity)) {
    vec2 p = newest.xy + velocity * (dt * speedScale * 512.0 / (40075016.7 * cos(latitude)));
    if (all(greaterThanEqual(p, bounds.xy)) && all(lessThanEqual(p, bounds.zw))) {
      nextNewest = vec4(p, newest.xy);
      nextMiddle = vec4(newest.zw, middle.xy);
      nextOldest = vec4(middle.zw, oldest.xy);
      nextLife = life - dt;
      return;
    }
  }
  uint seed = uint(gl_VertexID) * 1664525u + tick * 1013904223u;
  vec2 p = mix(bounds.xy, bounds.zw, vec2(random01(seed), random01(seed + 1u)));
  nextNewest = nextMiddle = nextOldest = vec4(p, p);
  nextLife = 1.0 + 4.0 * random01(seed + 2u);
}`;

const DRAW = `#version 300 es
precision highp float;
${ATTRIBUTES}
uniform mat4 viewProjection;
out float intensity;
void main() {
  vec2 points[6] = vec2[6](newest.xy, newest.zw, middle.xy, middle.zw, oldest.xy, oldest.zw);
  gl_Position = viewProjection * vec4(points[gl_VertexID], 0, 1);
  intensity = 1.0 - float(gl_VertexID) / 5.0;
}`;
const COLOR = `#version 300 es
precision highp float;
in float intensity;
out vec4 color;
void main() {
  color = vec4(mix(vec3(0.74, 0.94, 0.93), vec3(0.018, 0.16, 0.21), intensity),
               0.12 + 0.80 * intensity);
}`;
const DISCARD = `#version 300 es
precision highp float;
out vec4 color;
void main() { color = vec4(0); }`;

function program(gl, vertex, fragment, feedback, uniforms) {
  const handle = gl.createProgram();
  try {
    for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(handle, shader);
      gl.deleteShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
    }
    if (feedback) gl.transformFeedbackVaryings(handle, feedback, gl.INTERLEAVED_ATTRIBS);
    gl.linkProgram(handle);
    if (!gl.getProgramParameter(handle, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(handle));
    return {handle, ...Object.fromEntries(uniforms.map(k => [k, gl.getUniformLocation(handle, k)]))};
  } catch (error) {
    gl.deleteProgram(handle);
    throw error;
  }
}

class WindParticles {
  constructor(gl, count) {
    this.gl = gl;
    this.count = count;
    this.slots = [];
    this.input = 0;
    this.tick = 0;
    try {
      this.update = program(gl, UPDATE, DISCARD, ["nextNewest", "nextMiddle", "nextOldest", "nextLife"],
        ["wind", "grid", "scaleFactor", "origin", "bounds", "dt", "speedScale", "reset", "tick"]);
      this.lines = program(gl, DRAW, COLOR, null, ["viewProjection"]);
      this.texture = gl.createTexture();
      for (let i = 0; i < 2; i++) {
        const slot = {buffer: gl.createBuffer(), feedback: gl.createTransformFeedback()};
        this.slots.push(slot);
        gl.bindBuffer(gl.ARRAY_BUFFER, slot.buffer);
        gl.bufferData(gl.ARRAY_BUFFER, count * STRIDE, gl.DYNAMIC_COPY);
        for (const [key, divisor] of [["update", 0], ["draw", 1]]) {
          slot[key] = gl.createVertexArray();
          gl.bindVertexArray(slot[key]);
          for (let attr = 0; attr < 4; attr++) {
            gl.enableVertexAttribArray(attr);
            gl.vertexAttribPointer(attr, attr === 3 ? 1 : 4, gl.FLOAT, false, STRIDE, attr * 16);
            gl.vertexAttribDivisor(attr, divisor);
          }
        }
        gl.bindTransformFeedback(gl.TRANSFORM_FEEDBACK, slot.feedback);
        gl.bindBufferBase(gl.TRANSFORM_FEEDBACK_BUFFER, 0, slot.buffer);
      }
      gl.bindTransformFeedback(gl.TRANSFORM_FEEDBACK, null);
      gl.bindBuffer(gl.TRANSFORM_FEEDBACK_BUFFER, null);
      gl.bindVertexArray(null);
      gl.bindBuffer(gl.ARRAY_BUFFER, null);
    } catch (error) {
      this.destroy();
      throw error;
    }
  }

  setField(field) {
    const gl = this.gl;
    gl.activeTexture(gl.TEXTURE7);
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RG16I, field.width, field.height, 0,
      gl.RG_INTEGER, gl.SHORT, field.values);
    gl.bindTexture(gl.TEXTURE_2D, null);
    gl.activeTexture(gl.TEXTURE0);
    this.field = field;
    this.anchor = null;
  }

  advance(bounds, dt, speedScale, reset) {
    const gl = this.gl, u = this.update;
    const src = this.slots[this.input], dst = this.slots[1 - this.input];
    gl.useProgram(u.handle);
    gl.activeTexture(gl.TEXTURE7);
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    gl.uniform1i(u.wind, 7);
    gl.uniform4fv(u.grid, this.field.grid);
    gl.uniform1f(u.scaleFactor, this.field.scale);
    gl.uniform2fv(u.origin, this.anchor);
    gl.uniform4fv(u.bounds, bounds);
    gl.uniform1f(u.dt, dt);
    gl.uniform1f(u.speedScale, speedScale);
    gl.uniform1i(u.reset, reset);
    gl.uniform1ui(u.tick, ++this.tick);
    gl.bindVertexArray(src.update);
    gl.bindTransformFeedback(gl.TRANSFORM_FEEDBACK, dst.feedback);
    gl.enable(gl.RASTERIZER_DISCARD);
    gl.beginTransformFeedback(gl.POINTS);
    gl.drawArrays(gl.POINTS, 0, this.count);
    gl.endTransformFeedback();
    gl.disable(gl.RASTERIZER_DISCARD);
    gl.bindTransformFeedback(gl.TRANSFORM_FEEDBACK, null);
    gl.bindTexture(gl.TEXTURE_2D, null);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindVertexArray(null);
    this.input = 1 - this.input;
  }

  paint(view, now) {
    const [w, s, e, n] = view.getBounds();
    const [west, south, east, north] = this.field.extent;
    if (w >= east || s >= north || e <= west || n <= south) {
      this.anchor = null;
      return false;
    }
    const low = view.projectFlat([Math.max(w, west), Math.max(s, south)]);
    const high = view.projectFlat([Math.min(e, east), Math.min(n, north)]);
    const center = view.projectFlat([view.longitude, view.latitude]);
    // Keep GPU positions near zero, including when zoomed in to street level.
    const reset = !this.anchor || center.some((c, i) => Math.abs(c - this.anchor[i]) > high[i] - low[i]);
    if (reset) this.anchor = center;
    const [ax, ay] = this.anchor;
    const bounds = [low[0] - ax, low[1] - ay, high[0] - ax, high[1] - ay];
    const dt = Math.min(0.1, Math.max(0, (now - (this.lastTime ?? now)) / 1000));
    const metersPerPixel = 40075016.7 * Math.cos(view.latitude * Math.PI / 180) / (512 * view.scale);
    this.advance(bounds, dt, metersPerPixel * 4, reset);
    this.lastTime = now;

    const gl = this.gl, matrix = view.viewProjectionMatrix;
    const relative = new Float32Array(matrix);
    for (let i = 0; i < 4; i++) relative[12 + i] = matrix[12 + i] + ax * matrix[i] + ay * matrix[4 + i];
    gl.useProgram(this.lines.handle);
    gl.uniformMatrix4fv(this.lines.viewProjection, false, relative);
    gl.bindVertexArray(this.slots[this.input].draw);
    gl.drawArraysInstanced(gl.LINE_STRIP, 0, TRAIL_POINTS, this.count);
    gl.bindVertexArray(null);
    gl.useProgram(null);
    return true;
  }

  destroy() {
    const gl = this.gl;
    for (const slot of this.slots) {
      gl.deleteVertexArray(slot.update);
      gl.deleteVertexArray(slot.draw);
      gl.deleteTransformFeedback(slot.feedback);
      gl.deleteBuffer(slot.buffer);
    }
    if (this.texture) gl.deleteTexture(this.texture);
    if (this.update) gl.deleteProgram(this.update.handle);
    if (this.lines) gl.deleteProgram(this.lines.handle);
  }
}

class ParticleLayer extends deck.Layer {
  static layerName = "ParticleLayer";

  initializeState() {
    this.setState({particles: null, timer: null, failed: false});
  }

  draw() {
    const {device, viewport} = this.context;
    const {field, count, onWindError} = this.props;
    if (!field || document.hidden || this.state.failed) return;
    try {
      if (!this.state.particles || this.state.particles.count !== count) {
        this.state.particles?.destroy();
        this.state.particles = new WindParticles(device.gl, count);
      }
      const particles = this.state.particles;
      if (particles.field !== field) particles.setField(field);
      const gl = device.gl;
      const visible = device.withParametersWebGL({
        [gl.DEPTH_TEST]: false, [gl.BLEND]: true,
        blendFunc: [gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA]
      }, () => particles.paint(viewport, performance.now()));
      if (visible && this.state.timer === null) {
        this.state.timer = setTimeout(() => {
          this.state.timer = null;
          const layer = this.getCurrentLayer();
          if (!document.hidden && layer?.props.visible) layer.setNeedsRedraw();
        }, 25);
      }
    } catch (error) {
      this.state.failed = true;
      queueMicrotask(() => onWindError(error));
    }
  }

  finalizeState(context) {
    clearTimeout(this.state.timer);
    this.state.particles?.destroy();
    super.finalizeState(context);
  }
}
