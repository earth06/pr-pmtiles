const byId = id => document.getElementById(id);
const clock = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo", hour: "2-digit", minute: "2-digit", hourCycle: "h23"
});
const calendar = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo", year: "numeric", month: "2-digit", day: "2-digit"
});

function showError(message, error) {
  console.error(error);
  byId("status").textContent = message;
  byId("status").hidden = false;
}

function createRainLayer(archive, header, metadata) {
  // Each horizontal atlas holds the same XYZ tile at successive times.
  // Only its horizontal texture coordinates change when stepping through time.
  const atlasUniforms = {
    name: "atlas",
    vs: "uniform atlasUniforms { float frame; float count; } atlas;",
    uniformTypes: {frame: "f32", count: "f32"},
    inject: {"vs:#main-end": "vTexCoord.x = (atlas.frame + vTexCoord.x) / atlas.count;"}
  };
  class AtlasBitmapLayer extends deck.BitmapLayer {
    static layerName = "AtlasBitmapLayer";
    getShaders() {
      const shaders = super.getShaders();
      shaders.modules = [...shaders.modules, atlasUniforms];
      return shaders;
    }
    draw(options) {
      this.state.model.shaderInputs.setProps({atlas: {frame: this.props.frame, count: metadata.times.length}});
      super.draw(options);
    }
  }
  const getTileData = async ({index: {z, x, y}, signal}) => {
    const tile = await archive.getZxy(z, x, y, signal);
    if (!tile || signal.aborted) return null;
    return createImageBitmap(new Blob([tile.data], {type: "image/png"}), {premultiplyAlpha: "none"});
  };
  return frame => new deck.TileLayer({
    id: "rain",
    tileSize: metadata.tile_size,
    minZoom: header.minZoom,
    maxZoom: header.maxZoom,
    extent: [header.minLon, header.minLat, header.maxLon, header.maxLat],
    maxCacheSize: 64,
    refinementStrategy: "no-overlap",
    getTileData,
    onTileUnload: tile => tile.content?.close(),
    onTileError: error => showError("降水タイルを読み込めませんでした。", error),
    updateTriggers: {renderSubLayers: [frame]},
    renderSubLayers: ({id, tile, data}) => data && new AtlasBitmapLayer({
      id, image: data, frame, bounds: tile.boundingBox.flat(),
      textureParameters: {minFilter: "nearest", magFilter: "nearest", mipmapFilter: "nearest"}
    })
  });
}

function showLegend({levels, colors}) {
  levels.forEach((lower, i) => {
    const item = document.createElement("li");
    const upper = levels[i + 1];
    item.title = i === 0 ? "0超〜1未満 mm/h"
      : upper ? `${lower}以上〜${upper}未満 mm/h` : `${lower}以上 mm/h`;
    item.setAttribute("aria-label", item.title);
    const swatch = document.createElement("b");
    swatch.style.backgroundColor = `rgb(${colors[i].join(" ")})`;
    item.append(swatch, i === 0 ? "<1" : upper ? String(lower) : `${lower}+`);
    byId("scale").append(item);
  });
  byId("legend").hidden = false;
}

function showTimeline(timestamps, render) {
  const times = timestamps.map(value => new Date(value));
  const last = times.length - 1;
  const play = byId("play");
  let frame = 0;
  let timer = null;

  function stop() {
    clearInterval(timer);
    timer = null;
    play.classList.remove("playing");
    play.title = "連続再生";
    play.setAttribute("aria-label", play.title);
    play.lastElementChild.textContent = "再生";
  }
  function select(index) {
    frame = index;
    const current = byId("valid-time");
    current.dateTime = timestamps[index];
    current.textContent = clock.format(times[index]);
    current.title = `${calendar.format(times[index])} ${current.textContent} JST`;
    byId("kind").textContent = index === 0 ? "解析雨量" : `${index}時間予報`;
    byId("prev").disabled = index === 0;
    byId("next").disabled = index === last;
    Array.from(byId("frames").children).forEach((button, i) =>
      button.setAttribute("aria-pressed", String(i === index)));
    render(index, timer !== null);
  }
  function step(index) {
    stop();
    select(index);
  }
  times.forEach((time, i) => {
    const button = document.createElement("button");
    button.textContent = clock.format(time);
    button.setAttribute("aria-label", `${calendar.format(time)} ${button.textContent} 日本時間`);
    button.onclick = () => step(i);
    byId("frames").append(button);
  });
  byId("prev").onclick = () => step(frame - 1);
  byId("next").onclick = () => step(frame + 1);
  play.onclick = () => {
    if (timer !== null) {
      stop();
      render(frame, false);
      return;
    }
    play.classList.add("playing");
    play.title = "一時停止";
    play.setAttribute("aria-label", play.title);
    play.lastElementChild.textContent = "停止";
    timer = setInterval(() => select((frame + 1) % times.length), 1000);
    select((frame + 1) % times.length);
  };
  const base = byId("base-time");
  base.dateTime = timestamps[0];
  base.textContent = `${calendar.format(times[0])} ${clock.format(times[0])}`;
  select(0);
  byId("timeline").hidden = false;
}

async function start() {
  if (!window.maplibregl || !window.deck || !window.pmtiles) {
    throw new Error("表示ライブラリを取得できません。インターネット接続を確認してください。");
  }
  const map = new maplibregl.Map({
    container: "map", center: [139.5, 36.3], zoom: 5.3, minZoom: 4, maxZoom: 17,
    maxPitch: 0, dragRotate: false, touchPitch: false, renderWorldCopies: false,
    attributionControl: {compact: false},
    style: {
      version: 8,
      sources: {
        gsi: {
          type: "raster", tileSize: 256, minzoom: 5, maxzoom: 18,
          tiles: ["https://cyberjapandata.gsi.go.jp/xyz/std/{z}/{x}/{y}.png"],
          attribution: '<a href="https://maps.gsi.go.jp/development/ichiran.html#std">国土地理院（標準地図）</a>'
        }
      },
      layers: [
        {id: "background", type: "background", paint: {"background-color": "#e1edf3"}},
        {id: "base", type: "raster", source: "gsi"}
      ]
    }
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({showCompass: false}), "top-right");
  map.addControl(new maplibregl.ScaleControl({unit: "metric"}), "bottom-left");
  map.on("error", event => {
    if (event.sourceId === "gsi" && event.error?.status !== 404) {
      showError("背景地図を読み込めません。インターネット接続を確認してください。", event.error);
    }
  });

  const archive = new pmtiles.PMTiles(new URL("/rain.pmtiles", location.href).href);
  const [header, metadata] = await Promise.all([archive.getHeader(), archive.getMetadata()]);
  const overlay = new deck.MapboxOverlay({interleaved: false, layers: []});
  map.addControl(overlay);
  const rainLayer = createRainLayer(archive, header, metadata);
  byId("status").hidden = true;
  showLegend(metadata);
  showTimeline(metadata.times, windTimeline(overlay, rainLayer, metadata.times));
}

start().catch(error => {
  const message = String(error.message).includes("404")
    ? "降水タイルがありません。uv run python -m lib.precipitation で生成してください。"
    : `地図を表示できませんでした。 ${error.message}`;
  showError(message, error);
});
