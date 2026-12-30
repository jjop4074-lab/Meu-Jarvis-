#!/usr/bin/env python3
"""Acorda o OpenJarvis com duas palmas.

Abre a conversa por voz do proprio OpenJarvis (`jarvis chat --voice`), mas troca
o "aperte Enter para falar" por "bata duas palmas". Tudo roda neste computador:
o som do microfone e analisado na memoria e nao e gravado nem enviado.

Precisa rodar com o Python do OpenJarvis (o README mostra o comando):
    python palmas.py            # dorme ate ouvir duas palmas, ai conversa
    python palmas.py --testar   # so mostra o que o microfone ouve, sem conversar
"""
from __future__ import annotations

import argparse
import io
import sys
import unicodedata
import wave
from collections import deque
from dataclasses import dataclass

import numpy as np

TAXA = 16000            # amostras por segundo, a mesma do OpenJarvis
BLOCO = 160             # 10 ms por bloco
BLOCO_S = BLOCO / TAXA

DESPEDIDAS = {"tchau", "ate logo", "pode dormir", "vai dormir", "dormir", "obrigado tchau"}


# ---------- deteccao das palmas ----------

@dataclass(frozen=True)
class Ajustes:
    nivel_minimo: float = 0.05     # volume minimo de uma palma (0 a 1)
    vezes_ruido: float = 5.0       # quantas vezes acima do ruido do ambiente
    ataque: float = 0.4            # em 30 ms ja chegou a essa parte do pico
    resto_max: float = 0.45        # volume que ainda sobra depois de 150 ms
    agudos_min: float = 0.20       # parte da energia acima de 1 kHz
    antes_max: float = 0.20        # volume logo antes da palma, em relacao a ela
    diferenca_max: float = 3.0     # uma palma pode ser ate 3x mais forte que a outra
    intervalo_min_s: float = 0.20  # entre as duas palmas
    intervalo_max_s: float = 0.80
    silencio_s: float = 0.40       # sem outros barulhos antes e depois


@dataclass(frozen=True)
class Som:
    """Um barulho forte e repentino que o detector analisou."""

    inicio_s: float
    pico: float
    resto: float
    agudos: float
    motivo: str  # vazio quando e palma

    @property
    def palma(self) -> bool:
        return not self.motivo


def fracao_agudos(amostras: np.ndarray) -> float:
    """Parte da energia acima de 1 kHz. Voz e batida na mesa ficam mais graves."""
    espectro = np.abs(np.fft.rfft(amostras * np.hanning(len(amostras)))) ** 2
    freq = np.fft.rfftfreq(len(amostras), 1 / TAXA)
    total = espectro[freq >= 80].sum()
    return float(espectro[freq >= 1000].sum() / total) if total > 0 else 0.0


class DetectorPalmas:
    """Recebe blocos de 10 ms e avisa quando ouve exatamente duas palmas.

    A cada salto de volume, junta os 200 ms seguintes (o estalo e o eco da sala)
    e decide se foi palma: comeca de repente, some rapido e tem bastante agudo.
    """

    JANELA = 20  # blocos analisados por som: 200 ms
    ANTES = 20   # blocos guardados de antes do som

    def __init__(self, ajustes: Ajustes | None = None) -> None:
        self.ajustes = ajustes or Ajustes()
        self.ruido = 0.005
        self.ultimo_som: Som | None = None  # preenchido no bloco em que a analise termina
        self._n = 0
        self._niveis: deque[float] = deque([0.0] * self.ANTES, maxlen=self.ANTES)
        self._anterior = np.zeros(BLOCO)
        self._som: list[np.ndarray] = []
        self._niveis_som: list[float] = []
        self._fim_ultimo = -10.0
        self._palmas: list[Som] = []

    def processar(self, bloco: np.ndarray) -> bool:
        """`bloco`: BLOCO amostras entre -1 e 1. Devolve True ao confirmar as palmas."""
        a = self.ajustes
        bloco = np.asarray(bloco, dtype=np.float64)
        nivel = float(np.sqrt(np.mean(bloco * bloco)))
        self.ultimo_som = None

        if self._som:
            self._som.append(bloco)
            self._niveis_som.append(nivel)
            if len(self._niveis_som) == self.JANELA:
                self._analisar()
        else:
            # Exige um salto de volume, senao o eco da propria palma contaria de novo.
            salto = nivel > 2 * min(list(self._niveis)[-3:])
            if salto and nivel > max(a.nivel_minimo, self.ruido * a.vezes_ruido):
                self._som = [self._anterior, bloco]  # o comeco pode estar no bloco anterior
                self._niveis_som = [nivel]
            else:
                # O ruido sobe devagar e desce rapido, para nao "aprender" as palmas.
                self.ruido += (nivel - self.ruido) * (0.02 if nivel > self.ruido else 0.1)
                self._niveis.append(nivel)

        self._anterior = bloco
        self._n += 1
        return self._confirmar()

    def _analisar(self) -> None:
        a = self.ajustes
        niveis = np.array(self._niveis_som)
        pico = float(niveis.max())
        resto = float(np.median(niveis[15:]) / pico)
        antes = float(np.median(self._niveis) / pico)
        agudos = fracao_agudos(np.concatenate(self._som[:5]))
        inicio = (self._n + 1 - self.JANELA) * BLOCO_S

        motivo = ""
        if niveis[:3].max() < a.ataque * pico:
            motivo = "comecou devagar"
        elif resto > a.resto_max:
            motivo = "longo demais"
        elif agudos < a.agudos_min:
            motivo = "grave demais"
        elif antes > a.antes_max:
            motivo = "no meio de outro barulho"

        self.ultimo_som = Som(inicio, pico, resto, agudos, motivo)
        self._sequencia(self.ultimo_som)
        self._fim_ultimo = (self._n + 1) * BLOCO_S
        self._niveis.extend(self._niveis_som)
        self._som, self._niveis_som = [], []

    def _sequencia(self, som: Som) -> None:
        a = self.ajustes
        if not som.palma or len(self._palmas) == 2:  # outro barulho ou terceira palma
            self._palmas = []
        elif self._palmas and som.inicio_s - self._palmas[0].inicio_s <= a.intervalo_max_s:
            primeira = self._palmas[0]
            parecidas = max(som.pico, primeira.pico) <= a.diferenca_max * min(
                som.pico, primeira.pico
            )
            espaco = som.inicio_s - primeira.inicio_s >= a.intervalo_min_s
            self._palmas = [primeira, som] if parecidas and espaco else []
        # A primeira palma so vale depois de um instante sem outros barulhos.
        elif som.inicio_s - self._fim_ultimo >= a.silencio_s - self.JANELA * BLOCO_S:
            self._palmas = [som]
        else:
            self._palmas = []

    def _confirmar(self) -> bool:
        if len(self._palmas) != 2 or self._som:
            return False
        if self._n * BLOCO_S - self._fim_ultimo < self.ajustes.silencio_s:
            return False
        self._palmas = []
        return True


# ---------- microfone ----------

def blocos_microfone():
    """Gera blocos de 10 ms do microfone padrao."""
    import sounddevice as sd

    with sd.InputStream(
        samplerate=TAXA, channels=1, dtype="float32", latency="high"
    ) as entrada:
        while True:
            dados, _ = entrada.read(BLOCO)
            yield dados[:, 0]


def esperar_palmas(ajustes: Ajustes) -> None:
    detector = DetectorPalmas(ajustes)
    blocos = blocos_microfone()
    try:
        for bloco in blocos:
            if detector.processar(bloco):
                return
    finally:
        blocos.close()  # libera o microfone para a gravacao da fala


def bip(agudo: bool = True) -> None:
    """Aviso curto: agudo = estou ouvindo, grave = voltei a dormir."""
    import sounddevice as sd

    t = np.arange(int(0.12 * TAXA)) / TAXA
    onda = 0.2 * np.sin(2 * np.pi * (880 if agudo else 440) * t) * np.hanning(len(t))
    sd.play(onda.astype("float32"), TAXA)
    sd.wait()


# ---------- conversa ----------

def sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    limpo = "".join(c if c.isalnum() else " " for c in texto if not unicodedata.combining(c))
    return " ".join(limpo.split())


def tem_fala(wav: bytes, limiar: float) -> bool:
    """Falso se a gravacao e so silencio, em que o Whisper costuma inventar frases."""
    with wave.open(io.BytesIO(wav)) as arq:
        som = np.frombuffer(arq.readframes(arq.getnframes()), dtype=np.int16)
    blocos = som[: len(som) // BLOCO * BLOCO].reshape(-1, BLOCO).astype(np.float64)
    if not len(blocos):
        return False
    niveis = np.sqrt(np.mean(blocos * blocos, axis=1))
    return bool((niveis > limiar).sum() * BLOCO_S >= 0.15)


class EntradaPorPalmas:
    """Substitui o `read_voice_input` do OpenJarvis."""

    def __init__(self, ajustes: Ajustes) -> None:
        self.ajustes = ajustes
        self.acordado = False

    def __call__(self, console, sessao):
        from openjarvis.cli._voice_chat import VOICE_EXIT

        try:
            return self._ouvir(console, sessao)
        except KeyboardInterrupt:
            return VOICE_EXIT
        except Exception as erro:  # microfone ausente, ocupado ou sem permissao
            console.print(f"Problema no microfone ou na voz: {erro}", markup=False)
            return VOICE_EXIT

    def _dormir(self) -> None:
        self.acordado = False
        bip(agudo=False)

    def _ouvir(self, console, sessao):
        from openjarvis.cli._voice_chat import VOICE_EXIT
        from openjarvis.speech import voice_io

        while True:
            if not self.acordado:
                console.print("Dormindo. Bata duas palmas para acordar (Ctrl+C sai).")
                esperar_palmas(self.ajustes)
                self.acordado = True
                bip()

            console.print("Ouvindo... pode falar.")
            audio = voice_io.record_until_silence()
            if not tem_fala(audio, voice_io._SILENCE_THRESHOLD):
                self._dormir()
                continue

            ouvido = sessao.get_stt_backend()
            if ouvido is None:
                console.print("O reconhecimento de voz (faster-whisper) nao esta instalado.")
                return VOICE_EXIT
            idioma = sessao.get_stt_language() or "pt"
            texto = ouvido.transcribe(audio, format="wav", language=idioma).text.strip()
            if not texto or sem_acento(texto) in DESPEDIDAS:
                self._dormir()
                continue
            console.print(f"Voce: {texto}", markup=False)
            return texto


def conversar(ajustes: Ajustes) -> int:
    import importlib

    # O nome `chat_cmd` tambem pode ser outro objeto no pacote; import_module
    # garante o modulo, onde a conversa procura `read_voice_input`.
    chat_cmd = importlib.import_module("openjarvis.cli.chat_cmd")
    if not hasattr(chat_cmd, "read_voice_input"):
        print("Esta versao do OpenJarvis mudou a conversa por voz; palmas.py precisa de ajuste.")
        return 1
    chat_cmd.read_voice_input = EntradaPorPalmas(ajustes)
    chat_cmd.chat.main(
        args=["--voice", "--skip-runtime-panel"], prog_name="palmas", standalone_mode=False
    )
    return 0


def testar(ajustes: Ajustes) -> int:
    print("Teste do microfone. Bata duas palmas, fale, tussa, digite... (Ctrl+C sai)")
    detector = DetectorPalmas(ajustes)
    try:
        for bloco in blocos_microfone():
            acordou = detector.processar(bloco)
            som = detector.ultimo_som
            if som:
                print(
                    f"  volume {som.pico:.2f} | eco {som.resto:4.0%} | "
                    f"agudos {som.agudos:4.0%} -> {som.motivo or 'PALMA'}"
                )
            if acordou:
                print("*** DUAS PALMAS: o Jarvis acordaria agora ***")
    except KeyboardInterrupt:
        print("\nFim do teste.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Acorda o OpenJarvis com duas palmas.")
    p.add_argument("--testar", action="store_true", help="mostra o que o microfone ouve")
    p.add_argument(
        "--volume-minimo", type=float, default=Ajustes.nivel_minimo, metavar="N",
        help="volume minimo da palma, de 0 a 1 (padrao: %(default)s; menor = mais sensivel)",
    )
    args = p.parse_args(argv)
    ajustes = Ajustes(nivel_minimo=args.volume_minimo)
    try:
        import sounddevice  # noqa: F401
    except (ImportError, OSError) as erro:
        print(f"Sem acesso ao audio ({erro}). Rode com o Python do OpenJarvis; veja o README.")
        return 1
    return testar(ajustes) if args.testar else conversar(ajustes)


if __name__ == "__main__":
    sys.exit(main())
