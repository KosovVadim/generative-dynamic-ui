// No host functions or handles are exported to the guest. Fresh VM per event.
import variant from "@jitl/quickjs-singlefile-browser-release-sync";
import { newQuickJSWASMModuleFromVariant } from "quickjs-emscripten-core";

const engine = newQuickJSWASMModuleFromVariant(variant);
self.onmessage = async ({data: {source, state, action, fields}}) => {
  try {
    const module = await engine;
    const end = performance.now() + 180;
    const result = module.evalCode(`
      "use strict";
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
