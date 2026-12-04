/* Modo estático (GitHub Pages): sin API ni base de datos.
 *
 * Lee los archivos que escribe `make static` en data/ y responde como la API:
 *   layers, weights, boundary  -> el archivo tal cual
 *   hexes?layer=...            -> la cuadrícula unida con los valores de esa capa
 *   score?profile=...&<pesos>  -> la misma fórmula que GET /score:
 *       base  = 100 · Σ w_k · z_k     (z ausente cuenta como 0.5; pesos reescalados a suma 1)
 *       score = base · (1 − risk)     (risk ausente cuenta como 0)
 * Las áreas de influencia no están: necesitan la red vial y la API.
 *
 * Se activa en *.github.io o con ?static en la URL (para probarlo localmente).
 */
const STATIC_MODE =
  typeof location !== "undefined" &&
  (location.hostname.endsWith("github.io") || new URLSearchParams(location.search).has("static"));

/* Como round(x::numeric, 1) en PostgreSQL: el float pasa a 15 cifras significativas y luego
 * se redondea la mitad hacia afuera; así una calificación terminada en ...5 coincide con la API. */
const round1 = (x) => {
  const t = Number((x * 10).toPrecision(15));
  return (Math.sign(t) * Math.round(Math.abs(t))) / 10;
};

/* Pesos del usuario -> pesos que suman 1 (como api/weights.py: normalize). */
function normalizeWeights(features, raw) {
  const w = Object.fromEntries(features.map((k) => [k, Number(raw[k] ?? 0)]));
  if (Object.values(w).some((v) => v < 0)) throw new Error("los pesos no pueden ser negativos");
  const total = Object.values(w).reduce((a, b) => a + b, 0);
  if (!(total > 0)) throw new Error("al menos un peso debe ser mayor que 0");
  return Object.fromEntries(features.map((k) => [k, w[k] / total]));
}

/* Calificación de cada celda: grid = FeatureCollection, rows = values.score. */
function scoreCollection(grid, rows, features, w) {
  return {
    type: "FeatureCollection",
    weights: w,
    features: grid.features.map((f) => {
      const s = rows[f.id] || {};
      const base = 100 * features.reduce((acc, k) => acc + w[k] * (s[`z_${k}`] ?? 0.5), 0);
      const risk = s.risk ?? null;
      return {
        type: "Feature", id: f.id, geometry: f.geometry,
        properties: { h3_index: f.id, score: round1(base * (1 - (risk ?? 0))), base: round1(base), risk },
      };
    }),
  };
}

const StaticAPI = {
  cache: {},
  async file(name) {
    if (!this.cache[name]) {
      this.cache[name] = fetch(`data/${name}`).then((r) => {
        if (!r.ok) throw new Error(`falta data/${name} (${r.status}): corre make static`);
        return r.json();
      });
    }
    return this.cache[name];
  },
  async get(path, params = new URLSearchParams()) {
    if (path === "layers") return this.file("layers.json");
    if (path === "weights") return this.file("weights.json");
    if (path === "boundary") return this.file("boundary.geojson");
    if (path === "meta") return this.file("meta.json");
    const [grid, values] = await Promise.all([this.file("grid.geojson"), this.file("values.json")]);
    if (path === "hexes") {
      const rows = values[params.get("layer")];
      if (!rows) throw new Error(`capa desconocida ${params.get("layer")}`);
      return {
        type: "FeatureCollection",
        features: grid.features.map((f) => ({
          ...f, properties: { ...(rows[f.id] || {}), ...f.properties },
        })),
      };
    }
    if (path === "score") {
      const meta = await this.file("weights.json");
      const profile = params.get("profile") || "retail";
      const raw = Object.fromEntries(meta.features.map((k) => [
        k, params.has(k) ? params.get(k) : meta.defaults[profile][k],
      ]));
      return scoreCollection(grid, values.score, meta.features, normalizeWeights(meta.features, raw));
    }
    throw new Error(`${path} no está disponible en la demo estática`);
  },
};

if (typeof module !== "undefined") module.exports = { normalizeWeights, scoreCollection, round1 };
