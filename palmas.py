#!/usr/bin/env python3
"""Acorda o OpenJarvis com duas palmas ou chamando "Jarvis".

Abre a conversa por voz do proprio OpenJarvis (`jarvis chat --voice`), mas troca
o "aperte Enter para falar" por duas palmas ou pelo nome. Rotinas e comandos
simples (comandos.py) respondem na hora; o resto vai para o modelo local ou, se
existir o arquivo chave_claude.txt, para o Claude (so o texto da pergunta).
O som do microfone e analisado neste computador e nunca e enviado.

Precisa rodar com o Python do OpenJarvis (o README mostra o comando):
    python palmas.py            # dorme ate ser chamado, ai conversa
    python palmas.py --testar   # so mostra o que o microfone ouve, sem conversar
"""
from __future__ import annotations

import argparse
import io
import sys
import wave
from collections import deque
from dataclasses import dataclass

import numpy as np

import ia
import jarvis
from barra import Barra
from comandos import Comandos, normalizar

TAXA = 16000            # amostras por segundo, a mesma do OpenJarvis
BLOCO = 160             # 10 ms por bloco
BLOCO_S = BLOCO / TAXA

DESPEDIDAS = {"tchau", "ate logo", "pode dormir", "vai dormir", "dormir", "obrigado tchau"}
NOMES = {"jarvis", "jarves", "jarviz", "djarvis"}  # como o Whisper costuma escrever
SAUDACOES = {"oi", "ei", "ola", "hey", "e", "ai", "ok"}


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


# ---------- chamado pelo nome ----------

class SeparadorDeFala:
    """Junta os blocos de uma frase curta, para conferir se tem o nome nela.

    Conversa longa, TV ou musica passam do limite e sao descartadas sem transcrever.
    """

    NIVEL_MINIMO = 0.015  # o mesmo limiar de silencio do OpenJarvis
    PAUSA = 50            # blocos de silencio que encerram a frase: 0,5 s
    MINIMO, MAXIMO = 30, 800  # duracao da frase com som: de 0,3 s a 8 s

    def __init__(self) -> None:
        self.ruido = 0.005
        self._antes: deque[np.ndarray] = deque(maxlen=30)
        self._frase: list[np.ndarray] = []
        self._niveis: list[float] = []
        self._com_som = self._quieto = 0

    def processar(self, bloco: np.ndarray) -> np.ndarray | None:
        nivel = float(np.sqrt(np.mean(np.square(bloco, dtype=np.float64))))
        som = nivel > max(self.NIVEL_MINIMO, self.ruido * 3)
        if not self._frase:
            self._antes.append(bloco)
            if som:
                self._frase = list(self._antes)
                self._niveis, self._com_som, self._quieto = [nivel], 1, 0
            else:
                self.ruido += (nivel - self.ruido) * 0.02
            return None

        self._frase.append(bloco)
        self._niveis.append(nivel)
        self._com_som += som
        self._quieto = 0 if som else self._quieto + 1
        if len(self._niveis) > self.MAXIMO:
            # Som que nao para: o trecho mais baixo dele vira o novo ruido de fundo.
            self.ruido = float(np.percentile(self._niveis, 20))
        elif self._quieto < self.PAUSA:
            return None
        frase = self._frase
        self._frase = []
        self._antes.clear()
        completa = self._quieto >= self.PAUSA and self._com_som >= self.MINIMO
        return np.concatenate(frase) if completa else None


def pedido_apos_nome(texto: str) -> str | None:
    """'Jarvis, abre o Spotify' -> 'abre o Spotify'; so 'Jarvis' -> ''; sem o nome -> None."""
    palavras = texto.split()
    limpas = [normalizar(p) for p in palavras]
    onde = [i for i, p in enumerate(limpas) if p in NOMES]
    if not onde:
        return None
    i = onde[0]
    # O nome vale no comeco ("ei Jarvis, ...") ou no fim ("bom dia, Jarvis").
    if all(p in SAUDACOES for p in limpas[:i]):
        return " ".join(palavras[i + 1:])
    if i == len(palavras) - 1:
        return " ".join(palavras[:i]).rstrip(" ,")
    return None


def em_wav(amostras: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as arq:
        arq.setnchannels(1)
        arq.setsampwidth(2)
        arq.setframerate(TAXA)
        arq.writeframes((np.clip(amostras, -1, 1) * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def transcrever(sessao, wav: bytes, dica: str | None = None) -> str:
    ouvido = sessao.get_stt_backend()
    if ouvido is None:
        raise RuntimeError("o reconhecimento de voz (faster-whisper) nao esta instalado")
    opcoes = {"language": sessao.get_stt_language() or "pt"}
    if dica and getattr(ouvido, "supports_hotwords", False):
        opcoes["hotwords"] = dica
    return ouvido.transcribe(wav, format="wav", **opcoes).text.strip()


# ---------- microfone ----------

def blocos_microfone():
    """Gera blocos de 10 ms do microfone padrao."""
    import sounddevice as sd

    with sd.InputStream(
        samplerate=TAXA, channels=1, dtype="float32", latency="high"
    ) as entrada:
        while True:
            dados, _ = entrada.read(BLOCO)
            yield dados[:, 0].copy()


def esperar_chamado(ajustes: Ajustes, sessao, comandos: Comandos, pelo_nome: bool) -> str:
    """Espera palmas, o nome ou a hora de uma rotina. Devolve o pedido, se ja veio junto."""
    detector, separador = DetectorPalmas(ajustes), SeparadorDeFala()
    blocos = blocos_microfone()
    try:
        for i, bloco in enumerate(blocos):
            if detector.processar(bloco):
                return ""
            if pelo_nome and (frase := separador.processar(bloco)) is not None:
                pedido = pedido_apos_nome(transcrever(sessao, em_wav(frase), "Jarvis"))
                if pedido is not None:
                    return pedido
            if i % 100 == 0 and (rotina := comandos.rotina_da_hora()):
                return rotina
        raise RuntimeError("o microfone parou de responder")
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

def tem_fala(wav: bytes, limiar: float) -> bool:
    """Falso se a gravacao e so silencio, em que o Whisper costuma inventar frases."""
    with wave.open(io.BytesIO(wav)) as arq:
        som = np.frombuffer(arq.readframes(arq.getnframes()), dtype=np.int16)
    blocos = som[: len(som) // BLOCO * BLOCO].reshape(-1, BLOCO).astype(np.float64)
    if not len(blocos):
        return False
    niveis = np.sqrt(np.mean(blocos * blocos, axis=1))
    return bool((niveis > limiar).sum() * BLOCO_S >= 0.15)


class Conversa:
    """Substitui o `read_voice_input` e o `speak` do OpenJarvis."""

    def __init__(self, ajustes: Ajustes, comandos: Comandos, falar, *,
                 barra: Barra | None = None, pelo_nome: bool = True) -> None:
        self.ajustes, self.comandos, self.pelo_nome = ajustes, comandos, pelo_nome
        self._falar, self._barra = falar, barra
        self.acordado = False
        self._historico: list = []  # conversa com o Claude

    def _mostrar(self, estado: str, texto: str = "") -> None:
        if self._barra:
            self._barra.mostrar(estado, texto)

    def falar(self, texto, console, sessao=None) -> None:
        self._mostrar("falando", texto)
        self._falar(texto, console, sessao)

    def ler(self, console, sessao):
        from openjarvis.cli._voice_chat import VOICE_EXIT

        try:
            return self._ouvir(console, sessao)
        except KeyboardInterrupt:
            return VOICE_EXIT
        except Exception as erro:  # microfone ausente, ocupado ou sem permissao
            console.print(f"Problema no microfone ou na voz: {erro}", markup=False)
            return VOICE_EXIT

    def _ouvir(self, console, sessao):
        while True:
            pedido = ""
            if not self.acordado:
                self._mostrar("dormindo")
                como = "Bata duas palmas" + (" ou chame Jarvis" if self.pelo_nome else "")
                console.print(f"Dormindo. {como} para acordar (Ctrl+C sai).")
                pedido = esperar_chamado(self.ajustes, sessao, self.comandos, self.pelo_nome)
                self.acordado = True
            if not pedido:
                pedido = self._gravar(console, sessao)
            if not pedido or normalizar(pedido) in DESPEDIDAS:
                self.acordado = False
                bip(agudo=False)
                continue

            console.print(f"Voce: {pedido}", markup=False)
            self._mostrar("pensando", pedido)
            resposta = self.comandos.responder(pedido)
            if resposta is None:
                # So o arquivo liga o Claude: uma chave em variavel de ambiente pode
                # ser de outro programa.
                if not ia.ARQUIVO_CHAVE.exists():
                    return pedido  # segue para o modelo local
                resposta = self._perguntar_ao_claude(pedido)
            console.print(f"Jarvis: {resposta}", markup=False)
            self.falar(resposta, console, sessao)

    def _perguntar_ao_claude(self, pedido: str) -> str:
        dados = jarvis.carregar()
        try:
            return ia.perguntar(
                pedido, dados, self._historico,
                lambda comando: jarvis.executar_para_ia(comando, dados), ia.ler_chave(),
            )
        except ia.ErroIA as erro:
            return str(erro)

    def _gravar(self, console, sessao) -> str:
        from openjarvis.speech import voice_io

        self._mostrar("ouvindo", "pode falar...")
        bip()
        console.print("Ouvindo... pode falar.")
        audio = voice_io.record_until_silence()
        if not tem_fala(audio, voice_io._SILENCE_THRESHOLD):
            return ""
        texto = transcrever(sessao, audio)
        # Quem ja esta conversando pode repetir o nome: "Jarvis, e amanha?"
        return pedido_apos_nome(texto) or texto


def conversar(ajustes: Ajustes, pelo_nome: bool = True, com_barra: bool = True) -> int:
    import importlib

    # O nome `chat_cmd` tambem pode ser outro objeto no pacote; import_module
    # garante o modulo, onde a conversa procura estas duas funcoes.
    chat_cmd = importlib.import_module("openjarvis.cli.chat_cmd")
    if not (hasattr(chat_cmd, "read_voice_input") and hasattr(chat_cmd, "speak")):
        print("Esta versao do OpenJarvis mudou a conversa por voz; palmas.py precisa de ajuste.")
        return 1
    try:
        comandos = Comandos()
    except ValueError as erro:
        print(f"O arquivo rotinas.json tem um erro de escrita: {erro}")
        return 1
    if ia.ARQUIVO_CHAVE.exists():
        print("IA: Claude (o texto das perguntas vai para a Anthropic e e cobrado por uso).")
    else:
        print("IA: modelo local do OpenJarvis.")
    barra = Barra() if com_barra else None
    conversa = Conversa(ajustes, comandos, chat_cmd.speak, barra=barra, pelo_nome=pelo_nome)
    chat_cmd.read_voice_input, chat_cmd.speak = conversa.ler, conversa.falar
    try:
        chat_cmd.chat.main(
            args=["--voice", "--skip-runtime-panel"], prog_name="palmas", standalone_mode=False
        )
    finally:
        if barra:
            barra.fechar()
    return 0


def testar(ajustes: Ajustes, pelo_nome: bool = True) -> int:
    sessao = None
    if pelo_nome:
        from openjarvis.cli._voice_chat import VoiceSession

        sessao = VoiceSession()
    print("Teste do microfone. Bata duas palmas, chame Jarvis, tussa... (Ctrl+C sai)")
    detector, separador = DetectorPalmas(ajustes), SeparadorDeFala()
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
            if sessao and (frase := separador.processar(bloco)) is not None:
                texto = transcrever(sessao, em_wav(frase), "Jarvis")
                print(f"  ouvi: {texto!r}")
                if pedido_apos_nome(texto) is not None:
                    print("*** CHAMOU PELO NOME: o Jarvis acordaria agora ***")
    except KeyboardInterrupt:
        print("\nFim do teste.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Acorda o OpenJarvis com duas palmas ou pelo nome.")
    p.add_argument("--testar", action="store_true", help="mostra o que o microfone ouve")
    p.add_argument(
        "--volume-minimo", type=float, default=Ajustes.nivel_minimo, metavar="N",
        help="volume minimo da palma, de 0 a 1 (padrao: %(default)s; menor = mais sensivel)",
    )
    p.add_argument("--sem-nome", action="store_true", help="acorda so com palmas")
    p.add_argument("--sem-barra", action="store_true", help="nao mostra a barra na tela")
    args = p.parse_args(argv)
    ajustes = Ajustes(nivel_minimo=args.volume_minimo)
    try:
        import sounddevice  # noqa: F401
    except (ImportError, OSError) as erro:
        print(f"Sem acesso ao audio ({erro}). Rode com o Python do OpenJarvis; veja o README.")
        return 1
    if args.testar:
        return testar(ajustes, not args.sem_nome)
    return conversar(ajustes, not args.sem_nome, not args.sem_barra)


if __name__ == "__main__":
    sys.exit(main())
