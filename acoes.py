"""Acoes no computador: volume, bloquear, desligar, estado do PC, pesquisa e lembretes.

So usa a biblioteca padrao. Volume, bloqueio, desligar e bateria funcionam no Windows.
Desligar e reiniciar so acontecem depois de um "sim".
"""
from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

TECLAS = {"mudo": 0xAD, "baixar": 0xAE, "aumentar": 0xAF}  # teclas de volume do Windows
ESPERA_CONFIRMAR_S = 60
QUANTIDADES = {n: i for i, n in enumerate(
    "um dois três quatro cinco seis sete oito nove dez".split(), 1)} | {
    "uma": 1, "duas": 2, "tres": 3, "quinze": 15, "vinte": 20, "trinta": 30,
    "quarenta": 40, "cinquenta": 50, "meia": 0.5}
# Os tres grupos de cada um: quantidade/hora, unidade/minuto, vazio/periodo do dia.
DAQUI = r"(?:em|daqui a?) (\w+) (minutos?|horas?)()"
AS = r"(?:às|as|à|a) (\d{1,2})(?:(?::|h| horas? e )(\d{1,2}))?(?: ?horas?| ?h)?(?: da (manhã|manha|tarde|noite))?"


class SoWindows(OSError):
    pass


# ---------- Windows ----------

def _user32():
    if sys.platform != "win32":
        raise SoWindows
    return ctypes.windll.user32


def tecla_volume(qual: str, vezes: int) -> None:
    user32 = _user32()
    for _ in range(vezes):  # cada toque muda 2%
        user32.keybd_event(TECLAS[qual], 0, 0, 0)
        user32.keybd_event(TECLAS[qual], 0, 2, 0)


def bloquear() -> None:
    if not _user32().LockWorkStation():
        raise OSError


def energia(*opcoes: str) -> None:
    _user32()
    subprocess.run(["shutdown", *opcoes], check=True, capture_output=True, timeout=15)


class _Memoria(ctypes.Structure):
    _fields_ = [("tamanho", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [
        (f"campo{i}", ctypes.c_ulonglong) for i in range(7)]


class _Bateria(ctypes.Structure):
    _fields_ = [("tomada", ctypes.c_ubyte), ("marca", ctypes.c_ubyte),
                ("carga", ctypes.c_ubyte), ("economia", ctypes.c_ubyte),
                ("resta", ctypes.c_ulong), ("total", ctypes.c_ulong)]


def medir() -> dict:
    """Memoria em uso (%), disco livre (GB), carga da bateria (%) e se esta na tomada."""
    _user32()
    kernel = ctypes.windll.kernel32
    memoria, bateria = _Memoria(ctypes.sizeof(_Memoria)), _Bateria()
    if not (kernel.GlobalMemoryStatusEx(ctypes.byref(memoria))
            and kernel.GetSystemPowerStatus(ctypes.byref(bateria))):
        raise OSError
    return {
        "memoria": memoria.uso,
        "disco": shutil.disk_usage(Path.home()).free // 10**9,
        "bateria": bateria.carga if bateria.carga <= 100 else None,  # 255 = nao tem
        "tomada": bateria.tomada == 1,
    }


# ---------- lembretes ----------

def entender_lembrete(frase: str, agora: datetime) -> tuple[str, datetime] | None:
    """'me lembra de beber água em 10 minutos' -> ('beber água', hora do aviso)."""
    frase = frase.strip(" .!?")
    if m := re.fullmatch(r"(?:cria |coloca |liga )?(?:um )?timer (?:de|para) (\w+) (minutos?|horas?)",
                         frase, re.I):
        texto, quando = "o tempo acabou", _daqui(m[1], m[2], "", agora)
    else:
        inicio = r"(?:me )?lembr[ae](?:r)?(?:-me)? "
        for quando_re, calcular in ((DAQUI, _daqui), (AS, _as)):
            if m := re.fullmatch(rf"{inicio}(?:de |que )?(.+?),? {quando_re}", frase, re.I):
                texto, quando = m[1], calcular(m[2], m[3], m[4], agora)
                break
            if m := re.fullmatch(rf"{inicio}{quando_re},? (?:de |que )?(.+)", frase, re.I):
                texto, quando = m[4], calcular(m[1], m[2], m[3], agora)
                break
        else:
            return None
    return (texto, quando) if quando else None


def _daqui(quantidade: str, unidade: str, _periodo: str, agora: datetime) -> datetime | None:
    n = int(quantidade) if quantidade.isdecimal() else QUANTIDADES.get(quantidade.lower(), 0)
    minutos = n * (60 if unidade.lower().startswith("hora") else 1)
    return agora + timedelta(minutes=minutos) if 0 < minutos <= 7 * 24 * 60 else None


def _as(hora: str, minuto: str | None, periodo: str | None, agora: datetime) -> datetime | None:
    h = int(hora)
    if (periodo or "").lower() in {"tarde", "noite"} and h < 12:
        h += 12
    if h > 23 or int(minuto or 0) > 59:
        return None
    quando = agora.replace(hour=h, minute=int(minuto or 0), second=0, microsecond=0)
    return quando if quando > agora else quando + timedelta(days=1)


# ---------- frases ----------

class Acoes:
    def __init__(self, abrir, *, relogio=time.monotonic) -> None:
        self._abrir, self._relogio = abrir, relogio
        self._pendente: tuple[str, float] | None = None

    def confirmar(self, n: str) -> str | None:
        """Trata a frase dita logo depois de "tem certeza?". None = nao era resposta."""
        if self._pendente is None:
            return None
        acao, desde = self._pendente
        self._pendente = None  # qualquer outra frase tambem cancela
        if self._relogio() - desde > ESPERA_CONFIRMAR_S:
            return None
        if n in {"sim", "confirmo", "pode", "sim pode", "tenho certeza", "sim tenho certeza"}:
            return self._tentar(
                lambda: energia("/s" if acao == "desligar" else "/r", "/t", "30"),
                f"Certo, vou {acao} em 30 segundos. Para desistir, diga: cancela.",
            )
        if n in {"nao", "cancela", "cancelar", "deixa", "deixa pra la"}:
            return "Tudo bem, cancelei."
        return None

    def responder(self, n: str) -> str | None:
        """`n`: frase sem acento nem pontuacao."""
        pc = r"(?: o)? (?:computador|pc|notebook)"
        if m := re.fullmatch(rf"(desliga|reinicia)r?{pc}", n):
            acao = m[1] + "r"
            self._pendente = (acao, self._relogio())
            return f"Tem certeza que quer {acao} o computador? Salve seus arquivos e diga sim ou não."
        if re.fullmatch(rf"cancelar?|cancelar? (o )?desligamento|nao desliga{pc}", n):
            return self._tentar(lambda: energia("/a"), "Cancelei. O computador continua ligado.",
                                "Não tinha nada para cancelar.")
        if re.fullmatch(rf"(bloqueia|bloquear|tranca|trancar)(?:{pc}| a tela)", n):
            return self._tentar(bloquear, "Tela bloqueada.")
        if m := re.fullmatch(r"(aumenta|abaixa|baixa|diminui)r?(?: o)? (?:volume|som)", n):
            sobe = m[1] == "aumenta"
            return self._tentar(lambda: tecla_volume("aumentar" if sobe else "baixar", 5),
                                "Volume mais alto." if sobe else "Volume mais baixo.")
        if re.fullmatch(r"(muda|tira|tirar|silencia|silenciar|liga|volta)(?: o)? (volume|som)|mudo", n):
            # A mesma tecla liga e desliga o som.
            return self._tentar(lambda: tecla_volume("mudo", 1), "Pronto.")
        if re.fullmatch(r"(como (esta|ta) (o )?|estado do |status do )(computador|pc|notebook|sistema)"
                        r"|(quanto (tem )?(de )?|como (esta|ta) a )?bateria", n):
            return self._estado()
        if m := re.fullmatch(r"(?:pesquisa|pesquisar|pesquise|procura|procurar|toca|tocar) (.+) "
                             r"no youtube", n):
            return self._pesquisar("https://www.youtube.com/results?", "search_query", m[1])
        if m := re.fullmatch(r"(?:pesquisa|pesquisar|pesquise)(?: por| sobre)? (.+?)"
                             r"(?: no google| na internet)?", n):
            return self._pesquisar("https://www.google.com/search?", "q", m[1])
        return None

    def _tentar(self, fazer, certo: str, errado: str = "Não consegui fazer isso.") -> str:
        try:
            fazer()
        except SoWindows:
            return "Isso só funciona no Windows."
        except (OSError, subprocess.SubprocessError):
            return errado
        return certo

    def _estado(self) -> str:
        try:
            e = medir()
        except SoWindows:
            return "Isso só funciona no Windows."
        except OSError:
            return "Não consegui ver o estado do computador."
        fala = f"A memória está {e['memoria']} por cento ocupada e o disco tem {e['disco']} gigas livres."
        if e["bateria"] is not None:
            fala += f" A bateria está em {e['bateria']} por cento, "
            fala += "na tomada." if e["tomada"] else "fora da tomada."
        return fala

    def _pesquisar(self, base: str, campo: str, termo: str) -> str:
        try:
            self._abrir(base + urlencode({campo: termo}))
        except OSError:
            return "Não consegui abrir o navegador."
        return f"Pesquisando {termo}."
