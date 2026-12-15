import { createContext } from "react";

export const ProgramStatus = createContext<((ok: boolean) => void) | null>(null);

let spare: Worker | undefined;
let timer: number;
const create = () => new Worker("/forma-program-v1.js");

// Start loading QuickJS during generation. Never reuse a worker that ran guest code.
export function prepareProgram() {
  if (spare || typeof Worker === "undefined") return;
  try {
    const worker = create();
    spare = worker;
    const discard = () => {
      if (spare !== worker) return;
      worker.terminate();
      spare = undefined;
    };
    worker.onerror = discard;
    timer = window.setTimeout(discard, 60000);
  } catch { /* Optional warmup must never block submission. */ }
}

export function takeProgramWorker() {
  if (!spare) return create();
  window.clearTimeout(timer);
  const worker = spare;
  spare = undefined;
  worker.onerror = null;
  return worker;
}
