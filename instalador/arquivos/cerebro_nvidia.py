"""Liga a chave da NVIDIA como cérebro do Jarvis.

Roda com o Python do app. A chave chega pela entrada padrão, nunca pela linha de
comando, e e gravada pelo próprio app em config/api_keys.json.
"""
import json
import os
import platform
import sys
import time
from pathlib import Path

ENDERECO = os.environ.get("JARVIS_NVIDIA_URL") or "https://integrate.api.nvidia.com/v1"
LLM = "openai_compat@custom"
VOZ = "pt_BR-faber-medium"
# Ordem de preferência. O catálogo muda: só entra quem existe hoje e passa no teste.
PREFERIDOS = ("nvidia/nemotron-3.5-lightning-30b-a3b",
              "nvidia/nemotron-3-super-120b-a12b", "openai/gpt-oss-120b",
              "meta/llama-3.3-70b-instruct", "nvidia/nemotron-3-nano-30b-a3b",
              "openai/gpt-oss-20b", "nvidia/nemotron-3.5-bolt-e4b", "meta/llama-3.1-70b-instruct",
              "meta/llama-3.1-8b-instruct")


class ChaveRecusada(RuntimeError):
    pass


def escolher_modelo(chave: str, log=print) -> str:
    import httpx
    cab = {"Authorization": f"Bearer {chave}"}
    with httpx.Client(headers=cab, timeout=45.0) as c:
        r = c.get(f"{ENDERECO}/models")
        if r.status_code in (401, 403):
            raise ChaveRecusada("a NVIDIA recusou a chave")
        r.raise_for_status()
        existem = [m["id"] for m in r.json().get("data", [])]
        fila = [m for m in PREFERIDOS if m in existem]
        fila += [m for m in existem if m not in fila
                 and any(t in m for t in ("nemotron", "llama-3", "llama-4", "qwen3", "mistral"))
                 and not any(t in m for t in ("embed", "guard", "safety", "reward", "rerank",
                                              "parse", "vision", "-vl", "base", "coder"))]
        for modelo in fila[:8]:
            log(f"Testando {modelo}...")
            t0 = time.monotonic()
            try:
                r = c.post(f"{ENDERECO}/chat/completions", json={
                    "model": modelo, "max_tokens": 1024,
                    "messages": [{"role": "user",
                                  "content": "Que horas são agora? Use a ferramenta."}],
                    "tools": [{"type": "function", "function": {
                        "name": "ver_hora", "description": "Mostra a hora atual",
                        "parameters": {"type": "object", "properties": {}}}}]})
                if r.status_code in (401, 403):
                    raise ChaveRecusada("a NVIDIA recusou a chave")
                if r.status_code >= 400:
                    log(f"  não serve: erro {r.status_code}")
                    continue
                chamadas = r.json()["choices"][0]["message"].get("tool_calls") or []
            except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
                log(f"  não serve: {type(e).__name__}")
                continue
            if any(x.get("function", {}).get("name") == "ver_hora" for x in chamadas):
                log(f"  aprovado em {time.monotonic() - t0:.1f}s")
                return modelo
            log("  respondeu, mas não usou a ferramenta")
    raise RuntimeError("nenhum modelo da NVIDIA passou no teste agora")


def gravar(chave: str, modelo: str) -> None:
    from memory import config_manager as cm
    sistema = {"Windows": "windows", "Darwin": "mac"}.get(platform.system(), "linux")
    atual = cm.load_api_keys()
    cm.update_config(os_system=atual.get("os_system") or sistema,
                     local_only=not atual.get("gemini_api_key"))
    cm.save_providers(
        mode="pipeline",
        pipeline={"stt": "whisper@local", "llm": LLM, "tts": "piper@piper"},
        creds={LLM: {"catalog": "custom", "base_url": ENDERECO, "model": modelo,
                     "api_key": chave},
               "whisper@local": {"catalog": "local", "backend": "local", "model": "small",
                                 "device": "cpu", "language": "pt"},
               "piper@piper": {"catalog": "piper", "voice": VOZ, "follow_language": "1"}},
        sidecar=LLM, sidecar_first=True, coding=LLM)


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    chave = sys.stdin.readline().strip()
    try:
        modelo = escolher_modelo(chave)
    except Exception as e:
        print(f"ERRO: {e}")
        return 1
    gravar(chave, modelo)
    print(f"Cerebro NVIDIA ligado: {modelo}")
    try:
        from providers.tts_piper import download
        download(VOZ, print)
        from faster_whisper import WhisperModel
        print("Baixando o reconhecimento de fala (cerca de 500 MB, uma vez)...")
        WhisperModel("small", device="cpu", compute_type="int8")
        print("Voz em português pronta.")
    except Exception as e:
        print(f"AVISO: a voz será baixada quando o Jarvis abrir ({type(e).__name__}: {e})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
