/**
 * Discovers models from any OpenAI-compatible provider's /v1/models endpoint
 * and enriches each with capabilities from models.dev. Replaces the npm
 * `opencode-models-discovery` plugin.
 *
 * Why a custom matcher: the provider's id prefix (ollama/, cli-proxy/) is the
 * gateway, not the lab. models.dev keys by lab (zhipuai/, deepseek/, ...), so
 * the prefix never matches. We compare the model part only, with a tokenizer
 * that normalizes ollama's `:tag` to `-` and splits letter/digit boundaries
 * (gemma4 -> gemma-4). See MATCH.md rationale in the matcher below.
 *
 * Enable per provider in opencode.json:
 *   "options": { "baseURL": "...", "modelsDiscovery": { "enabled": true } }
 *
 * @typedef {import("@opencode-ai/plugin").Plugin} Plugin
 * @typedef {import("@opencode-ai/plugin").PluginInput} PluginInput
 */

import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

const MODELS_DEV_URL = "https://models.dev/models.json";
const DISCOVERY_TIMEOUT_MS = 8000;

/** @type {Promise<Map<string, any>> | null} */
let modelsDevCache = null;

/**
 * Split a model id into a comparable token set.
 *
 *   ":" is ollama's tag separator; models.dev uses "-". Convert rather than
 *   strip, so "gpt-oss:20b" keeps the "20b" token that disambiguates it from
 *   "gpt-oss-120b".
 *
 *   Then split on "-", "_", ".", and at letter<->digit boundaries, so "gemma4"
 *   becomes ["gemma","4"] (matches "gemma-4-...") and "qwen3.5" becomes
 *   ["qwen","3","5"].
 */
function tokenize(id) {
  const modelPart = id.includes("/") ? id.slice(id.indexOf("/") + 1) : id;
  const sep = modelPart
    .toLowerCase()
    .replace(/[:_.]/g, "-")
    .replace(/([a-z])(\d)/g, "$1-$2")
    .replace(/(\d)([a-z])/g, "$1-$2");
  return new Set(sep.split("-").filter((t) => t.length > 0));
}

/**
 * Match a provider model id to the best models.dev key.
 *
 * The provider id is typically a subset of the lab's full id
 * ("nemotron-3-super" vs "nemotron-3-super-120b-a12b"), so we score by
 * COVERAGE of the query's tokens in the candidate, not pure Jaccard --
 * Jaccard unfairly penalizes the extra size tokens the candidate carries.
 *
 * coverage >= 0.8: all or all-but-one query token must appear in the candidate.
 * Rank by coverage desc, then by fewer extra candidate tokens (specificity).
 * A tie at the top returns null -- ambiguity is worse than no match.
 *
 * @param {string} providerId
 * @param {Map<string, any>} modelsDev
 * @returns {{ key: string, info: any } | null}
 */
function matchModel(providerId, modelsDev) {
  const want = tokenize(providerId);
  let bestKey = null;
  let bestCov = 0;
  let bestExtra = Infinity;
  let tie = false;

  for (const [key, info] of modelsDev) {
    const cand = tokenize(key);
    let inter = 0;
    for (const t of want) if (cand.has(t)) inter++;
    const cov = inter / want.size;
    if (cov < 0.8) continue;
    const extra = cand.size - inter;
    if (cov > bestCov || (cov === bestCov && extra < bestExtra)) {
      if (cov === bestCov && extra === bestExtra) tie = true;
      else { tie = false; bestKey = key; bestCov = cov; bestExtra = extra; }
    }
  }
  if (tie || !bestKey) return null;
  return { key: bestKey, info: modelsDev.get(bestKey) };
}

async function fetchModelsDev() {
  if (modelsDevCache) return modelsDevCache;
  modelsDevCache = (async () => {
    const res = await fetch(MODELS_DEV_URL, { signal: AbortSignal.timeout(DISCOVERY_TIMEOUT_MS) });
    if (!res.ok) throw new Error(`models.dev ${res.status}`);
    const json = await res.json();
    return new Map(Object.entries(json));
  })();
  return modelsDevCache;
}

/**
 * Read the provider's API key from the opencode auth store.
 * Mirrors opencode-models-discovery's path: $XDG_DATA_HOME/opencode/auth.json
 * (default ~/.local/share/opencode/auth.json), keyed by provider id, type "api".
 * @param {string} providerId
 * @returns {Promise<string | undefined>}
 */
async function readApiKey(providerId) {
  const dataDir = process.env.XDG_DATA_HOME || path.join(os.homedir(), ".local/share");
  try {
    const raw = await fs.readFile(path.join(dataDir, "opencode", "auth.json"), "utf8");
    const auths = JSON.parse(raw);
    const auth = auths[providerId];
    if (auth?.type === "api" && typeof auth.key === "string" && auth.key.trim()) {
      return auth.key;
    }
  } catch {
    // Missing auth store or not yet configured via /connect -- nothing to send.
  }
  return undefined;
}

/**
 * Fetch /v1/models from an OpenAI-compatible endpoint.
 * @returns {Promise<string[]>} model ids
 */
async function discoverModels(baseURL, apiKey) {
  const url = baseURL.replace(/\/$/, "") + "/models";
  const headers = {};
  if (apiKey) headers["Authorization"] = `Bearer ${apiKey}`;
  const res = await fetch(url, { headers, signal: AbortSignal.timeout(DISCOVERY_TIMEOUT_MS) });
  if (!res.ok) throw new Error(`${url} ${res.status}`);
  const json = await res.json();
  const data = Array.isArray(json.data) ? json.data : [];
  return data.map((m) => m.id).filter(Boolean);
}

function hasUsableNumber(v) {
  return typeof v === "number" && Number.isFinite(v) && v > 0;
}

/**
 * Build an opencode model config entry from a models.dev info object.
 * Unmatched models get a text-only default.
 * @param {string} modelId
 * @param {any} info
 * @returns {Record<string, any>}
 */
function buildModelEntry(modelId, info) {
  if (!info) {
    return {
      name: modelId,
      modalities: { input: ["text"], output: ["text"] },
    };
  }
  const entry = {
    name: info.name ?? modelId,
  };
  const ctx = hasUsableNumber(info.limit?.context) ? info.limit.context : info.limit?.input;
  const out = info.limit?.output;
  if (hasUsableNumber(ctx)) {
    entry.limit = {
      context: ctx,
      output: hasUsableNumber(out) ? out : 0,
    };
  }
  if (typeof info.attachment === "boolean") entry.attachment = info.attachment;
  if (typeof info.reasoning === "boolean") entry.reasoning = info.reasoning;
  if (typeof info.tool_call === "boolean") entry.tool_call = info.tool_call;
  if (typeof info.temperature === "boolean") entry.temperature = info.temperature;
  if (info.modalities?.input?.length || info.modalities?.output?.length) {
    entry.modalities = {
      ...(info.modalities.input?.length ? { input: info.modalities.input } : {}),
      ...(info.modalities.output?.length ? { output: info.modalities.output } : {}),
    };
  }
  return entry;
}

/**
 * @param {PluginInput} input
 * @type {Plugin}
 */
export const ModelsDiscovery = async ({ client }) => {
  return {
    config: async (config) => {
      const providers = config.provider;
      if (!providers || typeof providers !== "object") return;

      let modelsDev;
      try {
        modelsDev = await fetchModelsDev();
      } catch (err) {
        console.error("[models-discovery] models.dev fetch failed:", err?.message);
        return;
      }

      for (const [providerId, provider] of Object.entries(providers)) {
        const opts = provider?.options;
        if (!opts?.modelsDiscovery?.enabled) continue;
        const baseURL = opts.baseURL;
        if (!baseURL) continue;

        let ids;
        try {
          const apiKey = await readApiKey(providerId);
          ids = await discoverModels(baseURL, apiKey);
        } catch (err) {
          console.error(`[models-discovery] ${providerId} /v1/models failed:`, err?.message);
          continue;
        }

        const models = provider.models ?? {};
        const added = [];
        for (const id of ids) {
          // Config-wins: an explicit entry in opencode.json overrides discovery.
          if (models[id] && Object.keys(models[id]).length > 0) continue;
          const m = matchModel(id, modelsDev);
          models[id] = buildModelEntry(id, m?.info);
          added.push(id);
        }
        // Two gateways (ollama, cli-proxy) can surface the same lab model under
        // different ids, and one gateway can expose a base model plus a variant
        // (e.g. claude-opus-4-6 and -thinking) that fuzzy-match the same
        // models.dev entry. Group by display name and disambiguate:
        //  - cross-gateway group: append "(gateway)".
        //  - single-gateway group: drop the common prefix of the gateway-
        //    stripped ids and append the differing suffix (leading separators
        //    stripped), so the base keeps its clean name and "-thinking"
        //    becomes "(thinking)".
        const byName = new Map();
        for (const id of added) {
          const n = models[id].name;
          if (!byName.has(n)) byName.set(n, []);
          byName.get(n).push(id);
        }
        const gwOf = (id) => (id.includes("/") ? id.slice(0, id.indexOf("/")) : id);
        const modelPart = (id) => (id.includes("/") ? id.slice(id.indexOf("/") + 1) : id);
        const commonPrefix = (arr) => {
          let p = arr[0];
          for (const s of arr) {
            let i = 0;
            while (i < p.length && i < s.length && p[i] === s[i]) i++;
            p = p.slice(0, i);
            if (!p) break;
          }
          return p;
        };
        for (const ids of byName.values()) {
          if (ids.length < 2) continue;
          if (new Set(ids.map(gwOf)).size > 1) {
            for (const id of ids) models[id].name = `${models[id].name} (${gwOf(id)})`;
          } else {
            // Single gateway. Prefer a preset list of known variant markers
            // (thinking, low, high, ...) so "gemini-3.5-flash-low" tags as
            // "(low)" and its unmarked sibling "gemini-3-flash" keeps a clean
            // name, instead of diffing into "(flash)" / "(5-flash-low)".
            // Fall back to the common-prefix diff for unknown suffixes (date
            // tags like 0813, or anything not in the preset).
            const MARKERS = new Set([
              "thinking", "low", "high", "xhigh", "max", "medium", "preview", "mini", "nano", "fast", "turbo",
            ]);
            const lastSeg = (id) => {
              const p = modelPart(id);
              const segs = p.split(/[-:]/);
              return segs[segs.length - 1].toLowerCase();
            };
            let marked = false;
            for (const id of ids) {
              const seg = lastSeg(id);
              if (MARKERS.has(seg)) {
                models[id].name = `${models[id].name} (${seg})`;
                marked = true;
              }
            }
            if (marked) continue;
            const parts = ids.map(modelPart);
            const prefix = commonPrefix(parts);
            for (const id of ids) {
              const suffix = modelPart(id).slice(prefix.length).replace(/^[-._:]+/, "");
              if (suffix) models[id].name = `${models[id].name} (${suffix})`;
            }
          }
        }
        provider.models = models;
      }
    },
  };
};
