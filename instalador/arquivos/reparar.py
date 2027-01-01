"""Vigia e autorreparo do Jarvis Mark-LVIII.

Fica FORA do app de propósito: um app quebrado não consegue abrir para se consertar.

    python reparar.py --pasta PASTA                abre, vigia e conserta se cair
    python reparar.py --pasta PASTA --oculto       abre direto perto do relógio
    python reparar.py --pasta PASTA --diagnostico  só mostra os problemas
    python reparar.py --pasta PASTA --consertar    conserta e sai
Usa somente a biblioteca padrão do Python.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

WINDOWS = os.name == "nt"
CASA = Path(os.environ.get("JARVIS_CASA") or Path.home() / ".jarvis-mark")
AQUI = Path(__file__).resolve().parent
DADOS = ("config/api_keys.json", "memory/long_term.json", "memory/routines.json")
MAX_QUEDAS = 3
SEM_JANELA = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
# Encerrado de propósito: Gerenciador de Tarefas, Ctrl+C, fim da sessão do Windows.
ENCERRADO = {-15, -9, -2, 0xC000013A, 0x40010004}


@dataclass
class Problema:
    texto: str
    conserto: Optional[Callable[[], None]] = None
    pacotes: bool = False


def registrar(msg: str) -> None:
    linha = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    try:
        CASA.mkdir(parents=True, exist_ok=True)
        log = CASA / "reparos.log"
        if log.exists() and log.stat().st_size > 1_000_000:
            os.replace(log, CASA / "reparos.antigo.log")
        with log.open("a", encoding="utf-8") as f:
            f.write(linha + "\n")
    except OSError:
        pass
    if sys.stdout is not None:
        print(msg, flush=True)


def rodar(args: list, prazo: int = 120, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(a) for a in args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                          timeout=prazo, **SEM_JANELA, **kw)


def exigir(args: list, prazo: int = 1800, **kw) -> None:
    r = rodar(args, prazo, **kw)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-600:] or f"código {r.returncode}")


def achar_git() -> Optional[str]:
    achado = shutil.which("git")
    if achado or not WINDOWS:
        return achado
    for base in ("ProgramFiles", "LocalAppData"):
        for meio in ("Git", "Programs/Git"):
            p = Path(os.environ.get(base, "")) / meio / "cmd" / "git.exe"
            if p.is_file():
                return str(p)
    return None


def python_do_app(pasta: Path) -> Path:
    return pasta / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def python_base() -> str:
    """O Python instalado no sistema, mesmo que este código rode num ambiente virtual."""
    exe = Path(getattr(sys, "_base_executable", "") or sys.executable)
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    return str(exe)


def guardar_de_lado(pasta: Path, rel: str) -> Path:
    destino = CASA / "quarentena" / time.strftime("%Y%m%d-%H%M%S") / rel
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pasta / rel, destino)
    return destino


# ---------- ambiente Python ----------

def ver_ambiente(pasta: Path) -> list[Problema]:
    py = python_do_app(pasta)
    if py.exists():
        try:
            if rodar([py, "-c", "import sys, pip"], 60).returncode == 0:
                return []
        except (OSError, subprocess.TimeoutExpired):
            pass

    def recriar() -> None:
        venv = pasta / ".venv"
        if venv.exists() and not (venv / "pyvenv.cfg").exists():
            os.replace(venv, pasta / f".venv-antigo-{int(time.time())}")
        exigir([python_base(), "-m", "venv", "--clear", venv], 600)
        instalar_pacotes(pasta)
    return [Problema("o ambiente Python do Jarvis está ausente ou quebrado", recriar, True)]


def instalar_pacotes(pasta: Path) -> None:
    exigir([python_do_app(pasta), "-m", "pip", "install", "--disable-pip-version-check",
            "-r", pasta / "requirements.txt"], 3600, cwd=casa_segura())


def casa_segura() -> str:
    CASA.mkdir(parents=True, exist_ok=True)
    return str(CASA)


# Roda com o Python do app. Confere o que está instalado contra o requirements.txt
# (incluindo dependências das dependências) e os arquivos de cada pacote.
_CONFERE = r'''
import csv, json, re, sys
from importlib import metadata as md
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.utils import canonicalize_name as nome
completo = sys.argv[2] == "1"
instalados = {}
for d in md.distributions():
    try: instalados.setdefault(nome(d.metadata["Name"]), d)
    except Exception: pass
fila, vistos, faltam = [], set(), []
for linha in open(sys.argv[1], encoding="utf-8"):
    linha = re.sub(r"(^|\s)#.*$", "", linha).strip()
    if linha: fila.append((Requirement(linha), ("",)))
while fila:
    r, extras = fila.pop()
    if r.marker and not any(r.marker.evaluate({"extra": e}) for e in extras): continue
    chave = (nome(r.name), tuple(sorted(r.extras)), str(r.specifier))
    if chave in vistos: continue
    vistos.add(chave)
    d = instalados.get(chave[0])
    if d is None or not r.specifier.contains(d.version, prereleases=True):
        faltam.append(str(r).split(";")[0].strip()); continue
    for dep in d.requires or ():
        fila.append((Requirement(dep), ("",) + tuple(r.extras)))
ruins = []
if completo:
    for n, d in instalados.items():
        if n in ("pip", "setuptools"): continue
        # RECORD direto: d.files esconde justamente os arquivos que sumiram.
        for f, _, tam in (x for x in csv.reader((d.read_text("RECORD") or "").splitlines())
                          if len(x) == 3):
            if f.endswith(".pyc") or f.startswith(".."): continue
            try: tamanho = d.locate_file(f).stat().st_size
            except OSError: tamanho = -1
            if tamanho < 0 or (tamanho == 0 and tam not in ("", "0")):
                ruins.append(n + "==" + d.version); break
print("@@" + json.dumps({"faltam": sorted(set(faltam)), "ruins": sorted(set(ruins))}))
'''

# Um import por processo interromperia o teste num travamento; por isso cada nome e
# anunciado antes de ser importado.
_IMPORTA = r'''
import importlib, sys
for m in sys.argv[1:]:
    print("@@TENTA " + m, flush=True)
    try: importlib.import_module(m); print("@@OK " + m, flush=True)
    except BaseException as e: print("@@ERRO " + m + " " + repr(e)[:200], flush=True)
'''
MODULOS = {"PyQt6.QtWidgets": ("PyQt6", "PyQt6-Qt6", "PyQt6-sip"), "numpy": ("numpy",),
           "sounddevice": ("sounddevice",), "google.genai": ("google-genai",),
           "httpx": ("httpx",), "PIL.Image": ("pillow",), "cv2": ("opencv-python",),
           "psutil": ("psutil",), "fastapi": ("fastapi",),
           "cryptography.fernet": ("cryptography",)}


def ver_pacotes(pasta: Path, completo: bool) -> list[Problema]:
    py = python_do_app(pasta)
    r = rodar([py, "-c", _CONFERE, pasta / "requirements.txt", int(completo)], 300,
              cwd=casa_segura())
    linha = next((x for x in r.stdout.splitlines() if x.startswith("@@")), "")
    if not linha:
        return [Problema("não consegui conferir os pacotes do Python: "
                         + r.stderr.strip()[-200:], lambda: instalar_pacotes(pasta), True)]
    dados = json.loads(linha[2:])
    saida = []
    if dados["faltam"]:
        saida.append(Problema("pacotes ausentes ou em versão errada: "
                              + ", ".join(dados["faltam"]),
                              lambda: instalar_pacotes(pasta), True))

    def reinstalar(lista):
        return lambda: exigir([py, "-m", "pip", "install", "--disable-pip-version-check",
                               "--force-reinstall", "--no-deps", *lista], 3600,
                              cwd=casa_segura())
    if dados["ruins"]:
        saida.append(Problema("pacotes com arquivos faltando: " + ", ".join(dados["ruins"]),
                              reinstalar(dados["ruins"]), True))
    if completo and not saida:
        r = rodar([py, "-c", _IMPORTA, *MODULOS], 300, cwd=casa_segura())
        tentou, ok, erros = [], set(), {}
        for x in r.stdout.splitlines():
            if x.startswith("@@"):
                tipo, modulo, *resto = x[2:].split(" ", 2)
                if tipo == "TENTA":
                    tentou.append(modulo)
                elif tipo == "OK":
                    ok.add(modulo)
                else:
                    erros[modulo] = resto[0] if resto else ""
        if tentou and tentou[-1] not in ok and tentou[-1] not in erros:
            erros[tentou[-1]] = "travou ao carregar"
        for modulo, erro in erros.items():
            r2 = rodar([py, "-m", "pip", "list", "--format=json",
                        "--disable-pip-version-check"], 120, cwd=casa_segura())
            versoes = {p["name"].lower(): p["version"] for p in json.loads(r2.stdout or "[]")}
            lista = [f"{p}=={versoes[p.lower()]}" if p.lower() in versoes else p
                     for p in MODULOS[modulo]]
            saida.append(Problema(f"{modulo} não carrega: {erro}", reinstalar(lista), True))
    return saida


# ---------- arquivos do app ----------

def git(pasta: Path, *args) -> Optional[str]:
    exe = achar_git()
    if not exe or not (pasta / ".git").exists():
        return None
    r = rodar([exe, "-C", pasta, *args], 120)
    return r.stdout if r.returncode == 0 else None


def mudados(pasta: Path, filtro: str = "") -> Optional[set[str]]:
    extra = [f"--diff-filter={filtro}"] if filtro else []
    saida = git(pasta, "diff", "--name-only", "-z", *extra, "HEAD")
    return None if saida is None else {x for x in saida.split("\0") if x}


def restaurar(pasta: Path, rel: str) -> None:
    if (pasta / rel).exists():
        registrar(f"cópia da versão com defeito: {guardar_de_lado(pasta, rel)}")
    if git(pasta, "checkout", "HEAD", "--", rel) is None:
        raise RuntimeError(f"o Git não conseguiu restaurar {rel}")


def ver_arquivos(pasta: Path, culpado: str = "") -> list[Problema]:
    """So mexe em arquivo apagado, vazio, com erro de sintaxe ou apontado como culpado
    pela queda. Uma alteração sua que funciona fica como está."""
    apagados, alterados = mudados(pasta, "D"), mudados(pasta, "M")
    if apagados is None or alterados is None:
        return [Problema("não consigo conferir os arquivos do app (Git ausente ou pasta "
                         "baixada sem o git clone)")]
    ruins = {rel: "foi apagado" for rel in apagados}
    for rel in alterados:
        arq = pasta / rel
        if arq.stat().st_size == 0:
            ruins[rel] = "ficou vazio"
        elif rel == culpado:
            ruins[rel] = "foi alterado e derrubou o app"
        elif rel.endswith(".py"):
            try:
                compile(arq.read_bytes(), rel, "exec", dont_inherit=True)
            except (SyntaxError, ValueError) as e:
                ruins[rel] = f"está com erro de sintaxe ({e})"
    return [Problema(f"{rel} {motivo}", lambda rel=rel: restaurar(pasta, rel))
            for rel, motivo in sorted(ruins.items())]


# ---------- configurações e memória ----------

def json_bom(arq: Path) -> bool:
    for _ in range(3):           # o app pode estar gravando neste instante
        try:
            if isinstance(json.loads(arq.read_text(encoding="utf-8")), dict):
                return True
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    return False


def ver_dados(pasta: Path) -> list[Problema]:
    saida = []
    for rel in DADOS:
        arq, copia = pasta / rel, CASA / "copias" / rel
        if not arq.exists() or json_bom(arq):
            continue

        def consertar(rel=rel, arq=arq, copia=copia) -> None:
            guardar_de_lado(pasta, rel)
            if copia.exists() and json_bom(copia):
                shutil.copy2(copia, arq)
            else:
                arq.unlink()     # o app cria um novo; o estragado ficou na quarentena
        saida.append(Problema(f"{rel} está corrompido", consertar))
    return saida


def copiar_dados(pasta: Path) -> None:
    for rel in DADOS:
        arq, copia = pasta / rel, CASA / "copias" / rel
        if arq.exists() and json_bom(arq):
            try:
                copia.parent.mkdir(parents=True, exist_ok=True)
                tmp = copia.with_name(copia.name + ".tmp")
                shutil.copy2(arq, tmp)
                if not WINDOWS:
                    tmp.chmod(0o600)
                os.replace(tmp, copia)
            except OSError as e:
                registrar(f"não consegui guardar a cópia de {rel}: {e}")


# ---------- diagnóstico e conserto ----------

def diagnosticar(pasta: Path, completo: bool = True, culpado: str = "") -> list[Problema]:
    problemas = ver_arquivos(pasta, culpado) + ver_dados(pasta)
    ambiente = ver_ambiente(pasta)
    return problemas + (ambiente or ver_pacotes(pasta, completo))


def consertar(pasta: Path, completo: bool = True, culpado: str = "",
              mexer_em_pacotes: bool = True) -> tuple[list[str], list[str]]:
    """Devolve (o que foi consertado, o que continua com problema)."""
    vistos: dict[str, None] = {}
    sem_sucesso: dict[str, str] = {}
    problemas: list[Problema] = []
    for _ in range(3):
        problemas = diagnosticar(pasta, completo, culpado)
        fila = [p for p in problemas if p.conserto and p.texto not in vistos
                and (mexer_em_pacotes or not p.pacotes)]
        if not fila:
            break
        for p in fila:
            registrar(f"problema: {p.texto}")
            vistos[p.texto] = None
            try:
                p.conserto()
            except Exception as e:
                sem_sucesso[p.texto] = str(e)
                registrar(f"não consegui consertar: {e}")
    else:
        problemas = diagnosticar(pasta, completo, culpado)
    # So conta como consertado o que sumiu no novo diagnóstico.
    restam = [p.texto for p in problemas]
    feitos = [t for t in vistos if t not in restam]
    for t in feitos:
        registrar(f"consertado: {t}")
    return feitos, [t + (f" - {sem_sucesso[t]}" if t in sem_sucesso else "") for t in restam]


def achar_culpado(pasta: Path, erro: str) -> str:
    """O último arquivo do app citado no erro, se ele foi alterado."""
    alterados = mudados(pasta, "M") or set()
    for nome in reversed(re.findall(r'File "([^"]+)", line \d+', erro)):
        try:
            rel = Path(nome).resolve().relative_to(pasta.resolve()).as_posix()
        except (ValueError, OSError):
            continue
        if not rel.startswith(".venv/"):
            return rel if rel in alterados else ""
    return ""


# ---------- abrir e vigiar ----------

def travar(nome: str):
    """Uma cópia por vez. O sistema solta a trava sozinho se o programa morrer."""
    CASA.mkdir(parents=True, exist_ok=True)
    f = open(CASA / nome, "a+")
    try:
        if WINDOWS:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def avisar(texto: str) -> None:
    registrar(texto)
    if WINDOWS and sys.stdout is None:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, texto, "Jarvis - autorreparo", 0x30)


def abrir_app(pasta: Path, oculto: bool) -> tuple[int, str]:
    args = [str(python_do_app(pasta)), str(AQUI / "segundo_plano.py"), str(pasta)]
    if oculto:
        args.append("--oculto")
    amb = {**os.environ, "PYTHONIOENCODING": "utf-8", "JARVIS_CASA": str(CASA)}
    p = subprocess.Popen(args, cwd=pasta, env=amb, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace", **SEM_JANELA)
    linhas: deque[str] = deque(maxlen=400)
    leitor = threading.Thread(target=lambda: linhas.extend(p.stderr), daemon=True)
    leitor.start()
    while True:
        try:
            codigo = p.wait(timeout=600)
            break
        except subprocess.TimeoutExpired:
            copiar_dados(pasta)
    leitor.join(5)
    return codigo, "".join(linhas)


def vigiar(pasta: Path, oculto: bool = False) -> int:
    trava = travar("vigia.trava")
    if trava is None:
        (CASA / "mostrar").touch()      # já está aberto: só mostra a janela
        return 0
    with trava:
        consertar(pasta, completo=False)
        copiar_dados(pasta)
        quedas = 0
        while True:
            inicio = time.monotonic()
            try:
                codigo, erro = abrir_app(pasta, oculto)
            except OSError as e:
                codigo, erro = 99, f"Traceback: {e}"
            deu_erro = "Traceback" in erro or "Fatal Python error" in erro
            if codigo == 0 or codigo in ENCERRADO or (codigo == 1 and not deu_erro):
                copiar_dados(pasta)
                return 0
            quedas = 1 if time.monotonic() - inicio > 600 else quedas + 1
            (CASA / "ultimo_erro.txt").write_text(erro, encoding="utf-8")
            registrar(f"o Jarvis caiu (código {codigo}, queda {quedas} de {MAX_QUEDAS})")
            _, restam = consertar(pasta, True, achar_culpado(pasta, erro))
            if quedas >= MAX_QUEDAS:
                fim = erro.strip().splitlines()[-1:] or ["sem mensagem"]
                avisar("O Jarvis continua caindo e não consegui consertar sozinho.\n\n"
                       + "\n".join(restam + fim)
                       + f"\n\nDetalhes: {CASA / 'ultimo_erro.txt'}")
                return 1
            time.sleep(2)


def main(argv: Optional[list[str]] = None) -> int:
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Abre, vigia e conserta o Jarvis.")
    ap.add_argument("--pasta", type=Path, default=Path.home() / "Mark-LVIII")
    ap.add_argument("--oculto", action="store_true")
    ap.add_argument("--diagnostico", action="store_true")
    ap.add_argument("--consertar", action="store_true")
    ap.add_argument("--sem-pacotes", action="store_true",
                    help="não mexe nos pacotes (para usar com o app aberto)")
    a = ap.parse_args(argv)
    pasta = a.pasta.resolve()
    if not (pasta / "requirements.txt").is_file() or not (
            (pasta / "main.py").is_file() or (pasta / ".git").exists()):
        avisar(f"Não achei o Jarvis em {pasta}. Rode o instalador de novo.")
        return 2
    if a.diagnostico:
        problemas = diagnosticar(pasta)
        for p in problemas:
            print("- " + p.texto)
        if not problemas:
            print("Nenhum problema encontrado.")
        return int(bool(problemas))
    if a.consertar:
        feitos, restam = consertar(pasta, mexer_em_pacotes=not a.sem_pacotes)
        for t in feitos:
            print("Consertado: " + t)
        for t in restam:
            print("Pendente: " + t)
        if not feitos and not restam:
            print("Nenhum problema encontrado.")
        return int(bool(restam))
    return vigiar(pasta, a.oculto)


if __name__ == "__main__":
    raise SystemExit(main())
