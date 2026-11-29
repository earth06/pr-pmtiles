// Fetch complete time slices. Each request is tied to the metadata generation.
class WindStore {
  constructor() {
    this.entries = new Map();
  }

  async metadata() {
    if (!this.opening) {
      this.opening = fetch("/wind.zarr/zarr.json").then(async response => {
        if (!response.ok) throw Error("風データを取得できません。uv run python -m lib.wind で生成してください。");
        const meta = await response.json();
        const {origin, spacing, scale_factor, generation, times} = meta.attributes;
        const [, height, width] = meta.shape;
        const end = [origin[0] + spacing[0] * (width - 1), origin[1] + spacing[1] * (height - 1)];
        const extent = [Math.min(origin[0], end[0]), Math.min(origin[1], end[1]),
          Math.max(origin[0], end[0]), Math.max(origin[1], end[1])];
        return {width, height, grid: [...origin, ...spacing], scale: scale_factor, extent,
          generation, index: new Map(times.map((t, i) => [Date.parse(t), i]))};
      }).catch(error => {
        this.opening = null;
        throw error;
      });
    }
    return this.opening;
  }

  keep(indices) {
    for (const [index, entry] of this.entries) {
      if (!indices.includes(index)) {
        entry.controller.abort();
        this.entries.delete(index);
      }
    }
  }

  frame(meta, index) {
    if (this.entries.has(index)) return this.entries.get(index).promise;
    const controller = new AbortController();
    const promise = (async () => {
      const url = `/wind.zarr/c/${index}/0/0/0?version=${meta.generation}`;
      const response = await fetch(url, {signal: controller.signal});
      if (!response.ok) throw Error("選択した時刻の風を取得できません。");
      const decoded = response.body.pipeThrough(new DecompressionStream("gzip"));
      const bytes = await new Response(decoded).arrayBuffer();
      if (bytes.byteLength !== meta.width * meta.height * 4) throw Error("風の格子サイズが一致しません。");
      return {...meta, values: new Int16Array(bytes)};
    })().catch(error => {
      if (this.entries.get(index)?.controller === controller) this.entries.delete(index);
      throw error;
    });
    this.entries.set(index, {controller, promise});
    return promise;
  }
}

function windTimeline(overlay, rainLayer, times) {
  const store = new WindStore();
  const toggle = byId("wind-toggle"), status = byId("wind-status");
  const mobile = matchMedia("(max-width: 600px)");
  let revision = 0, frame = 0, playing = false;

  async function select(index = frame, playback = playing) {
    frame = index;
    playing = playback;
    const request = ++revision;
    const rain = rainLayer(index);
    status.textContent = "";
    if (!toggle.checked || document.hidden) {
      store.keep([]);
      overlay.setProps({layers: [rain]});
      return;
    }
    const fail = error => {
      if (request !== revision) return;
      status.textContent = error.message || "風を描画できませんでした。";
      overlay.setProps({layers: [rain]});
      console.error(error);
    };
    // Keep deck's GPU programs and buffers across forecast hours. A hidden layer
    // prevents displaying a previous forecast while the next texture is loading.
    const show = field => overlay.setProps({layers: [rain, new ParticleLayer({
      id: "surface-wind", visible: Boolean(field), field,
      count: mobile.matches ? 1024 : 2048, onWindError: fail
    })]});
    show(null);
    try {
      const meta = await store.metadata();
      if (request !== revision) return;
      const step = meta.index.get(Date.parse(times[index]));
      const next = playback ? meta.index.get(Date.parse(times[(index + 1) % times.length])) : undefined;
      store.keep([step, next]);
      if (step === undefined) throw Error("この有効時刻の風データはありません。");
      status.textContent = "風を読み込み中…";
      const field = await store.frame(meta, step);
      if (request !== revision) return;
      status.textContent = "";
      show(field);
      if (next !== undefined) store.frame(meta, next).catch(() => {});
    } catch (error) {
      fail(error);
    }
  }
  toggle.onchange = () => select();
  document.addEventListener("visibilitychange", () => select());
  mobile.addEventListener("change", () => select());
  return select;
}
