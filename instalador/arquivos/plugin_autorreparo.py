"""Plugin: pede ao Jarvis, por voz ou texto, para verificar e consertar a si mesmo."""
import os
import subprocess
import sys
import threading
from pathlib import Path

PLUGIN = {
    "name": "autorreparo",
    "description": (
        "Checks and repairs THIS assistant's own installation: damaged app files, "
        "corrupted settings or memory, missing packages. Use when the user says "
        "'se repare', 'se conserte', 'autorreparo', 'verifique seus erros', "
        "'repair yourself', in any language. NOT for fixing the user's own code or "
        "projects (dev_agent) and NOT for the computer's status (system_status)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "so_verificar": {"type": "BOOLEAN",
                             "description": "true = only report problems, repair nothing"},
        },
        "required": [],
    },
}

_PASTA = Path(__file__).resolve().parent.parent
_ocupado = threading.Lock()


def _trabalhar(so_verificar, player):
    try:
        casa = Path(os.environ.get("JARVIS_CASA") or Path.home() / ".jarvis-mark")
        args = [sys.executable, str(casa / "programa" / "reparar.py"), "--pasta", str(_PASTA)]
        # Com o app aberto o Windows não deixa trocar os pacotes em uso.
        args += ["--diagnostico"] if so_verificar else ["--consertar", "--sem-pacotes"]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, timeout=600)
        texto = (r.stdout.strip() or r.stderr.strip() or "Sem resposta.")[-3500:]
        if r.returncode and not so_verificar:
            texto += ("\n\nPara consertar os pacotes, rode o atalho 'Reparar Jarvis' "
                      "com o Jarvis encerrado.")
        elif "Consertado:" in texto:
            texto += "\n\nFeche e abra o Jarvis para usar os arquivos consertados."
    except Exception as e:
        texto = f"O autorreparo falhou: {e}"
    finally:
        _ocupado.release()
    if player:
        try:
            player.write_log("SYS: Autorreparo terminou.")
            player.show_content("Autorreparo", texto)
        except Exception as e:
            print(f"[autorreparo] {e}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    if not _ocupado.acquire(blocking=False):
        return "O autorreparo já está em andamento."
    so_verificar = bool((parameters or {}).get("so_verificar"))
    threading.Thread(target=_trabalhar, args=(so_verificar, player), daemon=True).start()
    return "Comecei a verificação. O resultado vai aparecer na tela em instantes."
