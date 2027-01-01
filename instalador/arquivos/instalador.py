"""Instalador do Jarvis (Mark-LVIII), com janela no estilo Ultron.

    python instalador.py                        janela
    python instalador.py --sem-janela [opções]  terminal; a chave vem de NVIDIA_API_KEY
"""
from __future__ import annotations

import argparse
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import reparar

AQUI = Path(__file__).resolve().parent
REPO = "https://github.com/FatihMakes/Mark-LVIII.git"
# Versao em que este instalador foi testado. Um "git pull" na pasta atualiza.
VERSAO = "87ae1c6c50acbbee19020fe646b0f04512a70635"
PROGRAMA = reparar.CASA / "programa"
# O .gitignore do projeto tem comentários na mesma linha das regras, e por isso o Git
# as ignora: a chave e a memória apareceriam num "git add". Isto fecha o buraco.
PRIVADOS = ("config/api_keys.json*", "config/certs/", "config/whatsapp_web/",
            "memory/long_term.json", "memory/routines.json", "memory/*.db",
            "token*.json", "client_secret*.json", "*credentials*.json", ".env", ".env.*",
            ".venv/", ".venv-antigo-*/", "plugins/autorreparo.py")


@dataclass
class Opcoes:
    pasta: Path
    chave: str = ""
    atalho: bool = True
    iniciar: bool = False
    navegadores: bool = True


def executar(args: list, log, entrada: str | None = None, **kw) -> int:
    amb = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    p = subprocess.Popen([str(a) for a in args], env=amb, text=True, encoding="utf-8",
                         errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL,
                         **reparar.SEM_JANELA, **kw)
    if entrada is not None:
        p.stdin.write(entrada + "\n")
        p.stdin.close()
    for linha in p.stdout:
        if linha.strip():
            log(linha.rstrip())
    return p.wait()


def precisa(args: list, log, erro: str, **kw) -> None:
    if executar(args, log, **kw):
        raise RuntimeError(erro)


def passo_git(o: Opcoes, log) -> None:
    if reparar.achar_git():
        return log("Git encontrado.")
    if not (reparar.WINDOWS and shutil.which("winget")):
        raise RuntimeError("Instale o Git (https://git-scm.com) e tente de novo.")
    log("Instalando o Git...")
    executar(["winget", "install", "-e", "--id", "Git.Git", "--silent",
              "--accept-source-agreements", "--accept-package-agreements"], log)
    if not reparar.achar_git():
        raise RuntimeError("O Git não foi instalado. Baixe em https://git-scm.com.")


def passo_baixar(o: Opcoes, log) -> None:
    git = reparar.achar_git()
    if (o.pasta / ".git").exists():
        log(f"Já existe um Jarvis em {o.pasta}: vou aproveitar.")
    else:
        if o.pasta.exists() and any(o.pasta.iterdir()):
            raise RuntimeError(f"A pasta {o.pasta} já tem outros arquivos. Escolha outra.")
        precisa([git, "clone", "--no-checkout", REPO, o.pasta], log,
                "Não consegui baixar o Jarvis. Confira a internet.")
        precisa([git, "-C", o.pasta, "checkout", "-q", "-B", "main", VERSAO], log,
                "Não consegui preparar os arquivos do Jarvis.")
    exclui = o.pasta / ".git" / "info" / "exclude"
    exclui.parent.mkdir(exist_ok=True)
    texto = exclui.read_text(encoding="utf-8") if exclui.exists() else ""
    novos = [x for x in PRIVADOS if x not in texto.splitlines()]
    if novos:
        exclui.write_text(texto.rstrip("\n") + "\n" + "\n".join(novos) + "\n",
                          encoding="utf-8")


def passo_ambiente(o: Opcoes, log) -> None:
    py = reparar.python_do_app(o.pasta)
    if not py.exists():
        precisa([reparar.python_base(), "-m", "venv", o.pasta / ".venv"], log,
                "Não consegui criar o ambiente do Python.")
    log("Baixando os componentes. Pode levar vários minutos.")
    precisa([py, "-m", "pip", "install", "--disable-pip-version-check", "-r",
             o.pasta / "requirements.txt"], log, "Falha ao instalar os componentes.")
    if o.navegadores and executar(
            [py, "-m", "playwright", "install", "chromium", "firefox"], log):
        log("AVISO: os navegadores não foram baixados; só o controle do navegador "
            "fica sem funcionar.")


def passo_autorreparo(o: Opcoes, log) -> None:
    PROGRAMA.mkdir(parents=True, exist_ok=True)
    for nome in ("reparar.py", "segundo_plano.py", "cerebro_nvidia.py", "portugues.py",
                 "portugues.txt"):
        shutil.copy2(AQUI / nome, PROGRAMA / nome)
    shutil.copy2(AQUI / "plugin_autorreparo.py", o.pasta / "plugins" / "autorreparo.py")
    log("Autorreparo e segundo plano instalados.")


def tem_cerebro(pasta: Path) -> bool:
    try:
        d = json.loads((pasta / "config" / "api_keys.json").read_text(encoding="utf-8"))
        return bool(d.get("gemini_api_key") or (d.get("providers") or {}).get("pipeline"))
    except (OSError, ValueError, AttributeError):
        return False


def passo_cerebro(o: Opcoes, log) -> None:
    if not o.chave and tem_cerebro(o.pasta):
        return log("Mantive o cérebro que já estava configurado.")
    if not o.chave:
        return log("Sem chave da NVIDIA: o Jarvis vai pedir a configuração ao abrir.")
    py = reparar.python_do_app(o.pasta)
    precisa([py, "-m", "pip", "install", "--disable-pip-version-check",
             "faster-whisper<2", "piper-tts<2"], log, "Falha ao instalar a voz.")
    precisa([py, PROGRAMA / "cerebro_nvidia.py", o.pasta], log,
            "O cérebro NVIDIA não foi ligado. Confira a chave e clique em INSTALAR de novo.",
            entrada=o.chave)


_ATALHO = """
$ErrorActionPreference = 'Stop'
$dir = [Environment]::GetFolderPath($env:J_LUGAR)
$alvo = Join-Path $dir $env:J_NOME
if ($env:J_APAGAR -eq '1') { if (Test-Path $alvo) { Remove-Item $alvo }; exit 0 }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($alvo)
$s.TargetPath = $env:J_EXE
$s.Arguments = $env:J_ARGS
$s.WorkingDirectory = $env:J_PASTA
$s.IconLocation = $env:J_ICONE
$s.Save()
"""


def atalho(o: Opcoes, log, lugar: str, nome: str, extra: str = "", console=False,
           apagar=False) -> None:
    exe = Path(reparar.python_base())
    if not console:
        exe = exe.with_name("pythonw.exe")
    amb = {**os.environ, "J_LUGAR": lugar, "J_NOME": nome + ".lnk", "J_EXE": str(exe),
           "J_ARGS": f'"{PROGRAMA / "reparar.py"}" --pasta "{o.pasta}" {extra}'.strip(),
           "J_PASTA": str(PROGRAMA), "J_APAGAR": "1" if apagar else "0",
           "J_ICONE": str(o.pasta / "config" / "jarvis.ico")}
    r = subprocess.run(["powershell", "-NoProfile", "-Command", _ATALHO], env=amb,
                       capture_output=True, text=True, errors="replace",
                       **reparar.SEM_JANELA)
    if r.returncode:
        raise RuntimeError(f"Não consegui criar o atalho {nome}: {r.stderr.strip()[-300:]}")
    if not apagar:
        log(f"Atalho criado: {nome}")


def passo_atalhos(o: Opcoes, log) -> None:
    if not reparar.WINDOWS:
        return log("Atalhos são criados só no Windows.")
    if o.atalho:
        atalho(o, log, "Desktop", "Jarvis")
    atalho(o, log, "Programs", "Jarvis")
    atalho(o, log, "Programs", "Reparar Jarvis", "--consertar", console=True)
    atalho(o, log, "Startup", "Jarvis", "--oculto", apagar=not o.iniciar)


def passo_conferir(o: Opcoes, log) -> None:
    _, restam = reparar.consertar(o.pasta)
    if restam:
        raise RuntimeError("Ainda há problemas: " + "; ".join(restam))
    reparar.copiar_dados(o.pasta)
    log("Nenhum problema encontrado.")


PASSOS = (("Preparando o Git", passo_git), ("Baixando o Jarvis", passo_baixar),
          ("Instalando componentes", passo_ambiente),
          ("Ativando o autorreparo", passo_autorreparo),
          ("Ligando o cérebro", passo_cerebro), ("Criando atalhos", passo_atalhos),
          ("Conferindo tudo", passo_conferir))


def instalar(o: Opcoes, log, andamento=lambda i, nome: None) -> None:
    for i, (nome, passo) in enumerate(PASSOS):
        andamento(i, nome)
        log(f"[{i + 1}/{len(PASSOS)}] {nome}")
        passo(o, log)
    andamento(len(PASSOS), "Concluído")


def abrir_jarvis(pasta: Path) -> None:
    exe = Path(reparar.python_base())
    if reparar.WINDOWS:
        exe = exe.with_name("pythonw.exe")
    subprocess.Popen([str(exe), str(PROGRAMA / "reparar.py"), "--pasta", str(pasta)],
                     cwd=PROGRAMA, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


# ---------- janela ----------

PRETO, PAINEL, VERMELHO, BRASA, CINZA, CLARO = (
    "#070506", "#140a0c", "#ff1e2d", "#5c0d14", "#8d7b7e", "#f3e9ea")


def janela() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    raiz = tk.Tk()
    raiz.title("Instalador do Jarvis")
    raiz.configure(bg=PRETO)
    raiz.resizable(False, False)
    fila: queue.Queue = queue.Queue()
    estado = {"rodando": False, "pronto": False, "passo": 0, "t": 0.0}
    mono, texto = ("Consolas", 9), ("Segoe UI", 10)

    tela = tk.Canvas(raiz, width=300, height=560, bg=PRETO, highlightthickness=0)
    tela.grid(row=0, column=0, rowspan=2)
    corpo = tk.Frame(raiz, bg=PRETO)
    corpo.grid(row=0, column=1, sticky="nsew", padx=(8, 28), pady=(26, 0))

    def rotulo(pai, t, cor=CINZA, fonte=texto, **kw):
        r = tk.Label(pai, text=t, bg=pai["bg"], fg=cor, font=fonte, anchor="w",
                     justify="left", **kw)
        r.pack(fill="x")
        return r

    def campo(valor="", **kw):
        linha = tk.Frame(corpo, bg=PRETO)
        linha.pack(fill="x", pady=(3, 12))
        e = tk.Entry(linha, bg=PAINEL, fg=CLARO, insertbackground=VERMELHO, relief="flat",
                     font=texto, highlightthickness=1, highlightbackground=BRASA,
                     highlightcolor=VERMELHO, disabledbackground=PAINEL,
                     disabledforeground=CINZA, **kw)
        e.insert(0, valor)
        e.pack(side="left", fill="x", expand=True, ipady=6)
        return linha, e

    def botao(pai, t, acao, cheio=False):
        return tk.Button(pai, text=t, command=acao, relief="flat", cursor="hand2",
                         bg=VERMELHO if cheio else PAINEL, fg=PRETO if cheio else CLARO,
                         activebackground=CLARO, activeforeground=PRETO,
                         disabledforeground=CINZA, font=("Segoe UI", 10, "bold"),
                         padx=14, pady=7, bd=0)

    rotulo(corpo, "J.A.R.V.I.S.", CLARO, ("Segoe UI", 24, "bold"))
    rotulo(corpo, "MARK LVIII  //  INSTALADOR", VERMELHO, ("Consolas", 10, "bold"))
    rotulo(corpo, "").configure(font=("Segoe UI", 4))

    rotulo(corpo, "Pasta de instalação")
    linha, pasta = campo(str(Path.home() / "Mark-LVIII"), width=50)

    def procurar():
        d = filedialog.askdirectory(parent=raiz)
        if d:
            pasta.delete(0, "end")
            pasta.insert(0, str(Path(d) / "Mark-LVIII"))
    b_pasta = botao(linha, "...", procurar)
    b_pasta.pack(side="left", padx=(6, 0))

    rotulo(corpo, "Chave da NVIDIA, o cérebro do Jarvis (começa com nvapi-)")
    linha, chave = campo(show="\u2022")
    rotulo(corpo, "Crie em build.nvidia.com. Para atualizar, deixe vazio e mantenha a atual.",
           fonte=("Segoe UI", 8))

    v_atalho, v_iniciar = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
    caixas = []
    for t, v in (("Criar atalho na área de trabalho", v_atalho),
                 ("Iniciar com o Windows, em segundo plano", v_iniciar)):
        c = tk.Checkbutton(corpo, text=t, variable=v, bg=PRETO, fg=CLARO, selectcolor=PAINEL,
                           activebackground=PRETO, activeforeground=VERMELHO, font=texto,
                           anchor="w", bd=0, highlightthickness=0)
        c.pack(fill="x", pady=(6, 0))
        caixas.append(c)

    saida = tk.Text(corpo, height=8, bg=PAINEL, fg=CINZA, font=mono, relief="flat", bd=0,
                    wrap="word", width=60, padx=10, pady=8, state="disabled")
    saida.pack(fill="x", pady=(14, 0))

    rodape = tk.Frame(raiz, bg=PRETO)
    rodape.grid(row=1, column=1, sticky="ew", padx=(8, 28), pady=(10, 22))
    situacao = tk.Label(rodape, text="Pronto para instalar.", bg=PRETO, fg=CINZA, font=texto,
                        anchor="w")
    situacao.pack(side="left", fill="x", expand=True)

    def escrever(t):
        saida.configure(state="normal")
        saida.insert("end", t + "\n")
        if int(saida.index("end").split(".")[0]) > 600:
            saida.delete("1.0", "200.0")
        saida.see("end")
        saida.configure(state="disabled")

    def travar(sim):
        for w in (pasta, chave, b_pasta, b_ir, *caixas):
            w.configure(state="disabled" if sim else "normal")

    def trabalhar(o):
        try:
            instalar(o, lambda t: fila.put(("log", t)),
                     lambda i, nome: fila.put(("passo", (i, nome))))
            fila.put(("fim", ""))
        except Exception as e:
            fila.put(("erro", str(e)))

    def ir():
        if estado["pronto"]:
            abrir_jarvis(Path(pasta.get()).expanduser().resolve())
            return raiz.destroy()
        o = Opcoes(Path(pasta.get().strip()).expanduser().resolve(), chave.get().strip(),
                   v_atalho.get(), v_iniciar.get())
        if not o.chave and not tem_cerebro(o.pasta) and not messagebox.askyesno(
                "Sem chave", "Instalar sem a chave da NVIDIA? O Jarvis só conversa depois "
                "que você configurar um cérebro.", parent=raiz):
            return
        estado["rodando"] = True
        travar(True)
        threading.Thread(target=trabalhar, args=(o,), daemon=True).start()

    b_ir = botao(rodape, "INSTALAR", ir, cheio=True)
    b_ir.pack(side="right")

    def ler_fila():
        while not fila.empty():
            tipo, valor = fila.get()
            if tipo == "log":
                escrever(valor)
            elif tipo == "passo":
                estado["passo"], nome = valor
                situacao.configure(text=nome + "...", fg=CLARO)
            else:
                estado["rodando"] = False
                travar(False)
                if tipo == "fim":
                    estado["pronto"] = True
                    b_ir.configure(text="ABRIR JARVIS")
                    situacao.configure(text="Instalação concluída.", fg=CLARO)
                else:
                    escrever("ERRO: " + valor)
                    b_ir.configure(text="TENTAR DE NOVO")
                    situacao.configure(text="A instalação parou. Veja o erro acima.",
                                       fg=VERMELHO)
        raiz.after(100, ler_fila)

    def desenhar():
        estado["t"] += 0.05 if estado["rodando"] else 0.018
        t, x, y = estado["t"], 150, 215
        tela.delete("all")
        for i in range(-4, 16):
            tela.create_line(0, i * 46, 300, i * 46 + 110, fill="#12080a")
        pulso = 0.5 + 0.5 * math.sin(t * 2.2)
        for raio, n, giro, largura, cor in ((118, 3, 14, 2, BRASA), (102, 5, -22, 6, BRASA),
                                            (84, 2, 34, 3, VERMELHO)):
            for k in range(n):
                tela.create_arc(x - raio, y - raio, x + raio, y + raio, style="arc",
                                start=t * giro + k * 360 / n, extent=230 / n, width=largura,
                                outline=cor)
        # Máscara: placas angulares, olhos e boca acesos.
        tela.create_polygon(x - 46, y - 58, x, y - 70, x + 46, y - 58, x + 54, y - 8,
                            x + 36, y + 42, x + 14, y + 66, x - 14, y + 66, x - 36, y + 42,
                            x - 54, y - 8, fill="#1d1013", outline=BRASA, width=2)
        brilho = f"#ff{int(20 + 70 * pulso):02x}{int(30 + 60 * pulso):02x}"
        for s in (-1, 1):
            tela.create_line(x + s * 10, y - 66, x + s * 20, y - 24, x + s * 50, y - 30,
                             fill=BRASA, width=2)
            tela.create_polygon(x + s * 9, y - 4, x + s * 40, y - 20, x + s * 36, y - 5,
                                x + s * 14, y + 5, fill=brilho, outline="")
            tela.create_line(x + s * 38, y + 38, x + s * 20, y + 20, x + s * 6, y + 14,
                             fill=BRASA, width=2)
        tela.create_polygon(x - 22, y + 32, x + 22, y + 32, x + 13, y + 44, x - 13, y + 44,
                            fill=brilho, outline="")
        for k in range(-2, 3):
            tela.create_line(x + k * 8, y + 30, x + k * 6, y + 46, fill="#1d1013", width=2)
        for i, (nome, _) in enumerate(PASSOS):
            feito, atual = i < estado["passo"], i == estado["passo"] and estado["rodando"]
            cor = VERMELHO if feito else CLARO if atual else "#6b5558"
            ly = 372 + i * 23
            tela.create_rectangle(40, ly - 4, 48, ly + 4, outline=cor,
                                  fill=cor if feito or atual and pulso > 0.5 else PRETO)
            tela.create_text(60, ly, text=nome, anchor="w", fill=cor, font=mono)
        raiz.after(40, desenhar)

    def fechar():
        if not estado["rodando"] or messagebox.askyesno(
                "Instalando", "A instalação ainda não terminou. Sair mesmo assim?",
                parent=raiz):
            raiz.destroy()
    raiz.protocol("WM_DELETE_WINDOW", fechar)
    ler_fila()
    desenhar()
    raiz.mainloop()


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        if s is not None:
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-janela", action="store_true")
    ap.add_argument("--pasta", type=Path, default=Path.home() / "Mark-LVIII")
    ap.add_argument("--iniciar-com-windows", action="store_true")
    ap.add_argument("--sem-atalho", action="store_true")
    ap.add_argument("--sem-navegadores", action="store_true")
    a = ap.parse_args()
    if not (3, 11) <= sys.version_info[:2] <= (3, 13):
        print("Este instalador precisa do Python 3.11, 3.12 ou 3.13.")
        return 2
    if not a.sem_janela:
        janela()
        return 0
    try:
        instalar(Opcoes(a.pasta.resolve(), os.environ.get("NVIDIA_API_KEY", ""),
                        not a.sem_atalho, a.iniciar_com_windows, not a.sem_navegadores), print)
    except RuntimeError as e:
        print(f"ERRO: {e}")
        return 1
    print("Instalação concluída.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
