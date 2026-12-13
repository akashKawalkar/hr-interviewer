// Copies the speech detector's files to public/vad, so the browser loads them from our own server.
import { copyFileSync, mkdirSync } from "node:fs";

const vad = "node_modules/@ricky0123/vad-web/dist";
const ort = "node_modules/onnxruntime-web/dist";

mkdirSync("public/vad", { recursive: true });
for (const [from, name] of [
  [vad, "vad.worklet.bundle.min.js"],
  [vad, "silero_vad_v5.onnx"],
  [ort, "ort-wasm-simd-threaded.mjs"],
  [ort, "ort-wasm-simd-threaded.wasm"],
]) {
  copyFileSync(`${from}/${name}`, `public/vad/${name}`);
}
