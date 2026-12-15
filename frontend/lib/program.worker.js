// No host functions or handles are exported to the guest. Fresh VM per event.
import variant from "@jitl/quickjs-singlefile-browser-release-sync";
import { newQuickJSWASMModuleFromVariant } from "quickjs-emscripten-core";

// QuickJS has no Intl. Install a decimal fallback inside the guest only.
// Keep unsupported formats and locales on their native path.
const decimalFallback = String.raw`
if (typeof Intl === "undefined") {
  const native = Number.prototype.toLocaleString;
  Number.prototype.toLocaleString = function(locale, options) {
    const n = this.valueOf();
    const lang = String(locale || "").split("-")[0].toLowerCase();
    const {style, minimumFractionDigits: min = 0,
      maximumFractionDigits: max = Math.max(min, 3), useGrouping = true} = options || {};
    if (!["ru","en"].includes(lang) || (style && style !== "decimal") ||
        !Number.isFinite(n) || Math.abs(n) >= 1e21 ||
        !Number.isInteger(min) || !Number.isInteger(max) || min < 0 || min > max || max > 20) {
      return native.call(this, locale, options);
    }
    let [whole, fraction = ""] = n.toFixed(max).split(".");
    while (fraction.length > min && fraction.endsWith("0")) fraction = fraction.slice(0,-1);
    if (useGrouping) whole = whole.replace(/\B(?=(\d{3})+(?!\d))/g, lang === "ru" ? "\u00a0" : ",");
    return whole + (fraction ? (lang === "ru" ? "," : ".") + fraction : "");
  };
}
`;

const engine = newQuickJSWASMModuleFromVariant(variant);
self.onmessage = async ({data: {source, state, action, fields}}) => {
  try {
    const module = await engine;
    const end = performance.now() + 180;
    const result = module.evalCode(`
      "use strict";
      ${decimalFallback}
      const run = function(s, action, f, esc) {
        ${source}
      };
      const data = JSON.parse(${JSON.stringify(state)});
      const escapeText = x => String(x ?? "").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
      const html = run(data, ${JSON.stringify(action)}, JSON.parse(${JSON.stringify(JSON.stringify(fields))}), escapeText);
      JSON.stringify([data, html])
    `, {memoryLimitBytes: 12 * 1024 * 1024, maxStackSizeBytes: 256 * 1024,
        shouldInterrupt: () => performance.now() > end});
    if (typeof result !== "string" || result.length > 96000) throw Error();
    const [next, html] = JSON.parse(result);
    if (!next || Array.isArray(next) || typeof next !== "object" || typeof html !== "string" ||
        !html.trim() || JSON.stringify(next).length > 32000) throw Error();
    self.postMessage({state: JSON.stringify(next), html});
  } catch {
    self.postMessage(null);
  }
};
