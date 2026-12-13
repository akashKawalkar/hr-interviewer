"""Downloads the voice models (about 130 MB) once. Run: python get_models.py"""

import httpx

from app.voice import MODELS_DIR

HF = "https://huggingface.co"
FILES = {
    "kokoro-v1.0.int8.onnx": f"{HF}/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/onnx/model_quantized.onnx",
    "voices-v1.0.bin": f"{HF}/fastrtc/kokoro-onnx/resolve/main/voices-v1.0.bin",
    "smart-turn-v3.2-cpu.onnx": f"{HF}/pipecat-ai/smart-turn-v3/resolve/main/smart-turn-v3.2-cpu.onnx",
}


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True)
    for name, url in FILES.items():
        target = MODELS_DIR / name
        if target.exists():
            print(f"{name}: already there")
            continue
        print(f"{name}: downloading...")
        part = target.with_suffix(".part")  # renamed only when complete
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
            response.raise_for_status()
            with part.open("wb") as out:
                for chunk in response.iter_bytes(1 << 20):
                    out.write(chunk)
        part.replace(target)
    print("Done.")


if __name__ == "__main__":
    main()
