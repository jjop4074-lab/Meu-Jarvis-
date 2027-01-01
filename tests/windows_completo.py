"""Teste real no Windows, depois de instalar. Roda no GitHub Actions."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ARQ = Path(__file__).resolve().parents[1] / "instalador" / "arquivos"
sys.path.insert(0, str(ARQ))
import instalador
import reparar

APP = Path.home() / "Mark-LVIII"
PY = reparar.python_do_app(APP)


class Nvidia(BaseHTTPRequestHandler):
    """Imita a API da NVIDIA: nenhuma chave de verdade entra no teste."""
    def log_message(self, *a): pass

    def responder(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.responder({"data": [{"id": "meta/llama-3.3-70b-instruct"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.responder({"choices": [{"message": {"tool_calls": [
            {"function": {"name": "ver_hora", "arguments": "{}"}}]}}]})


def app_rodando():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "(Get-CimInstance Win32_Process | Where-Object { $_.Name -like "
                        "'python*' -and $_.CommandLine -like '*segundo_plano.py*' }).ProcessId"],
                       capture_output=True, text=True)
    return r.stdout.split()


def abrir_pelo_atalho(pasta_windows, nome):
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    f"Start-Process (Join-Path ([Environment]::GetFolderPath('{pasta_windows}')) "
                    f"'{nome}.lnk')"], check=True)


def encerrar():
    for pid in app_rodando():
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
    time.sleep(4)


def log():
    return (reparar.CASA / "reparos.log").read_text(encoding="utf-8")


def confere(nome, ok, extra=""):
    print(("PASSOU  " if ok else "FALHOU  ") + nome, extra, flush=True)
    if not ok:
        for f in ("reparos.log", "ultimo_erro.txt"):
            p = reparar.CASA / f
            print(f"--- {f}\n", p.read_text(encoding="utf-8")[-3000:] if p.exists() else "-")
        raise SystemExit(1)


srv = ThreadingHTTPServer(("127.0.0.1", 8899), Nvidia)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JARVIS_NVIDIA_URL"] = "http://127.0.0.1:8899/v1"
saida = []
instalador.passo_cerebro(instalador.Opcoes(APP, "nvapi-teste"),
                         lambda t: (saida.append(t), print(t, flush=True)))
confere("cerebro e voz configurados", any("Voz em português pronta" in t for t in saida))
reparar.copiar_dados(APP)

r = subprocess.run([str(PY), "-c", """
import sys, asyncio, numpy as np, wave, io
sys.path.insert(0, sys.argv[1])
from piper import PiperVoice
from providers.tts_piper import _VOICE_DIR
from faster_whisper import WhisperModel
v = PiperVoice.load(next(_VOICE_DIR.glob('pt_BR*.onnx')))
b = io.BytesIO()
with wave.open(b, 'wb') as w: v.synthesize_wav('Bom dia, abra a calculadora por favor.', w)
b.seek(0)
t, _ = WhisperModel('small', device='cpu', compute_type='int8').transcribe(b, language='pt')
print(' '.join(s.text for s in t).encode('ascii', 'replace').decode())
""", str(APP)], capture_output=True, text=True)
confere("fala e escuta em portugues", "calculadora" in r.stdout.lower(),
        r.stdout.strip() + r.stderr[-800:])

abrir_pelo_atalho("Desktop", "Jarvis")
time.sleep(40)
confere("abre pelo atalho e continua aberto", bool(app_rodando()) and "caiu" not in log())
encerrar()
confere("encerrado de proposito nao reabre", not app_rodando())

(APP / "core" / "echo.py").unlink()
(APP / "config" / "api_keys.json").write_text("{", encoding="utf-8")
alvo = APP / "core" / "viseme.py"
alvo.write_text(alvo.read_text(encoding="utf-8") + "\nraise RuntimeError('quebrado')\n",
                encoding="utf-8")
(APP / ".venv" / "Lib" / "site-packages" / "fastapi" / "routing.py").unlink()
abrir_pelo_atalho("Startup", "Jarvis")
time.sleep(75)
confere("se conserta sozinho e volta a abrir", bool(app_rodando()))
confere("pacote, arquivo e configuracao recuperados",
        (APP / "core" / "echo.py").exists() and "quebrado" not in alvo.read_text(encoding="utf-8")
        and "providers" in json.loads((APP / "config/api_keys.json").read_text(encoding="utf-8"))
        and (APP / ".venv/Lib/site-packages/fastapi/routing.py").exists())
encerrar()
