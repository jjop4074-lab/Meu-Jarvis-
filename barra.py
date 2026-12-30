"""Barra no topo da tela: aparece quando o Jarvis acorda e some quando ele dorme.

Roda em um processo separado, porque a janela (tkinter) e a conversa por voz
precisam, cada uma, do seu proprio laco principal. Sem tkinter, o Jarvis
funciona normalmente, so que sem a barra.
"""
from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading

ESTADOS = {
    "ouvindo": ("#34d399", "Ouvindo"),
    "pensando": ("#fbbf24", "Pensando"),
    "falando": ("#60a5fa", "Jarvis"),
}
LARGURA, ALTURA, LIMITE = 560, 52, 58
FUNDO = "#111827"


class Barra:
    """Lado do Jarvis: manda o estado para a janela."""

    def __init__(self) -> None:
        self._janela = subprocess.Popen(
            [sys.executable, __file__], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True,
        )

    def mostrar(self, estado: str, texto: str = "") -> None:
        try:
            self._janela.stdin.write(json.dumps([estado, texto]) + "\n")
            self._janela.stdin.flush()
        except (OSError, ValueError):
            pass  # a janela fechou ou nao abriu: a voz continua

    def fechar(self) -> None:
        try:
            self._janela.stdin.close()
        except OSError:
            pass


def resumir(texto: str) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= LIMITE else texto[: LIMITE - 1].rstrip() + "…"


def janela() -> None:
    import tkinter as tk

    raiz = tk.Tk()
    raiz.withdraw()
    raiz.overrideredirect(True)
    raiz.attributes("-topmost", True)
    raiz.configure(bg=FUNDO)
    raiz.geometry(f"{LARGURA}x{ALTURA}+{(raiz.winfo_screenwidth() - LARGURA) // 2}+8")
    ponto = tk.Label(raiz, text="●", bg=FUNDO, font=("Segoe UI", 14))
    ponto.pack(side="left", padx=(18, 8))
    titulo = tk.Label(raiz, bg=FUNDO, fg="white", font=("Segoe UI", 11, "bold"))
    titulo.pack(side="left")
    fala = tk.Label(raiz, bg=FUNDO, fg="#d1d5db", font=("Segoe UI", 11), anchor="w")
    fala.pack(side="left", padx=12, fill="x", expand=True)

    fila: queue.Queue = queue.Queue()

    def ler() -> None:
        for linha in sys.stdin:
            fila.put(json.loads(linha))
        fila.put(None)  # o Jarvis encerrou

    threading.Thread(target=ler, daemon=True).start()

    def atualizar() -> None:
        try:
            while True:
                item = fila.get_nowait()
                if item is None:
                    raiz.destroy()
                    return
                estado, texto = item
                if estado not in ESTADOS:
                    raiz.withdraw()
                    continue
                cor, nome = ESTADOS[estado]
                ponto.config(fg=cor)
                titulo.config(text=nome)
                fala.config(text=resumir(texto))
                raiz.deiconify()
                raiz.lift()
        except queue.Empty:
            pass
        raiz.after(80, atualizar)

    atualizar()
    raiz.mainloop()


if __name__ == "__main__":
    janela()
