"""Cerebro do Jarvis: dois modelos da NVIDIA atras de um roteador.

- RAPIDO: conversa do dia a dia e respostas curtas (padrao).
- FORTE:  codigo, planejamento, textos grandes, ou quando o rapido nao souber.

A chave e lida so da variavel de ambiente NVIDIA_API_KEY. Este arquivo apenas conversa:
ele devolve texto e nunca executa nada no computador.
"""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime

URL = "https://integrate.api.nvidia.com/v1/chat/completions"
RAPIDO = "nvidia/nemotron-3.5-bolt-e4b"
# Para voltar ao Lightning, maior que o Bolt, troque a linha acima por esta:
# RAPIDO = "nvidia/nemotron-3.5-lightning-30b-a3b"
FORTE = "nvidia/nemotron-3-ultra-550b-a55b"

PRAZO = {RAPIDO: 20, FORTE: 20}          # segundos, do pedido ate a resposta inteira
MAX_TOKENS = {RAPIDO: 1024, FORTE: 4096}
LIMITE_POR_MINUTO = 40
MENSAGEM_LONGA = 280                     # a partir daqui, vai para o FORTE
MAX_HISTORICO = 20                       # mensagens lembradas (10 perguntas e respostas)

# Pedacos de palavras, sem acento: "planej" pega planeja, planejar, planejamento...
DIFICEIS = ("codigo", "programa", "explica detalhad", "explique detalhad", "em detalhes",
            "planej", "analis", "passo a passo", "compar", "resum")
# "abre o programa X" e comando do dia a dia, apesar da palavra "programa".
COMANDO_SIMPLES = re.compile(r"^(abr[ea]|abrir|fech[ae]|fechar|inici[ae]|iniciar)\b")
NAO_SABE = ("nao sei", "nao tenho certeza", "nao consigo responder", "nao tenho informac",
            "nao tenho essa informac", "nao posso responder")

INSTRUCOES = (
    "Voce e o Jarvis, assistente pessoal do Joao. Responda sempre em portugues do Brasil. "
    "Voce so conversa: nao executa nada no computador, entao nunca diga que abriu, apagou "
    "ou mudou algo. Se um comando puder causar dano, avise do risco. Voce nao tem internet: "
    "se pedirem clima, noticia ou preco de agora, diga que nao sabe. Agora sao {agora}. "
)
ESTILO = {
    RAPIDO: "Responda em ate 3 frases curtas e diretas, prontas para serem faladas em voz "
            "alta, sem listas, sem markdown e sem emojis.",
    FORTE: "Resolva com cuidado e organize bem a resposta, sem enrolar.",
}


class ErroCerebro(Exception):
    """Falha com mensagem que pode ser mostrada na tela (nunca contem a chave)."""


class ChaveRecusada(ErroCerebro):
    """Chave invalida: trocar de modelo nao adianta."""


class LimiteAtingido(ErroCerebro):
    def __init__(self, espera: float):
        super().__init__("limite de pedidos atingido")
        self.espera = espera


def disponivel() -> bool:
    return bool(os.environ.get("NVIDIA_API_KEY", "").strip())


def _simples(texto: str) -> str:
    """Minusculas e sem acento, para comparar palavras."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in texto if not unicodedata.combining(c)).strip()


def classificar(mensagem: str) -> str:
    """Escolhe o modelo antes de chamar a API."""
    texto = _simples(mensagem)
    if len(texto) >= MENSAGEM_LONGA:
        return FORTE
    if COMANDO_SIMPLES.match(texto):
        return RAPIDO
    return FORTE if any(p in texto for p in DIFICEIS) else RAPIDO


def resposta_ruim(texto: str) -> bool:
    return not texto or any(p in _simples(texto)[:120] for p in NAO_SABE)


def _pedir(modelo: str, mensagens: list[dict], pensar: bool) -> str:
    """Um pedido HTTP. Devolve o texto ou levanta ErroCerebro."""
    corpo = {"model": modelo, "messages": mensagens, "max_tokens": MAX_TOKENS[modelo]}
    if not pensar:      # Nemotron: responde direto, sem raciocinio longo antes
        corpo["chat_template_kwargs"] = {"enable_thinking": False}
    pedido = urllib.request.Request(
        URL, data=json.dumps(corpo).encode(),
        headers={"Authorization": "Bearer " + os.environ.get("NVIDIA_API_KEY", "").strip(),
                 "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=PRAZO[modelo]) as r:
            texto = json.load(r)["choices"][0]["message"].get("content") or ""
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ChaveRecusada("a NVIDIA recusou a chave") from None
        if e.code == 429:
            espera = e.headers.get("Retry-After", "")
            raise LimiteAtingido(min(int(espera), 60) if espera.isdigit() else 5) from None
        raise ErroCerebro(f"erro {e.code} da NVIDIA") from None
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        raise ErroCerebro(f"falha na conexao ({type(e).__name__})") from None
    # Alguns modelos mandam o raciocinio junto; so interessa a resposta.
    return re.sub(r"(?s)^.*</think>", "", texto).strip()


def chamar(modelo: str, mensagens: list[dict], pensar: bool = True) -> str:
    """Faz o pedido com prazo TOTAL. O timeout do urllib so conta o silencio da rede."""
    caixa: queue.Queue = queue.Queue()

    def trabalhar():
        try:
            caixa.put((_pedir(modelo, mensagens, pensar), None))
        except Exception as e:
            caixa.put(("", e))

    threading.Thread(target=trabalhar, daemon=True).start()
    try:
        texto, erro = caixa.get(timeout=PRAZO[modelo])
    except queue.Empty:
        raise ErroCerebro(f"demorou mais de {PRAZO[modelo]} segundos") from None
    if erro:
        raise erro
    return texto


class Cerebro:
    def __init__(self, avisar=print):
        self.avisar = avisar                  # recebe os avisos curtos
        self.historico: list[dict] = []       # o mesmo para os dois modelos
        self._horarios: deque[float] = deque()

    def conversar(self, mensagem: str) -> str:
        if not disponivel():
            return "Falta a variavel NVIDIA_API_KEY no computador."
        try:
            if classificar(mensagem) == FORTE:
                resposta = self._comecar_pelo_forte(mensagem)
            else:
                resposta = self._comecar_pelo_rapido(mensagem)
        except ChaveRecusada:
            return "A NVIDIA recusou a chave. Confere a variavel NVIDIA_API_KEY."
        except ErroCerebro as e:
            return f"Nao consegui falar com o cerebro agora: {e}."
        self.historico += [{"role": "user", "content": mensagem},
                           {"role": "assistant", "content": resposta}]
        del self.historico[:-MAX_HISTORICO]
        return resposta

    # ---------- os dois caminhos ----------

    def _comecar_pelo_forte(self, mensagem: str) -> str:
        try:
            resposta = self._perguntar(FORTE, mensagem)
            if resposta:
                return resposta
        except ChaveRecusada:
            raise
        except ErroCerebro:
            pass
        self.avisar("O cerebro forte nao respondeu, vou com o rapido.")
        return self._rapido_com_repeticao(mensagem) or "Nao consegui responder essa."

    def _comecar_pelo_rapido(self, mensagem: str) -> str:
        try:
            resposta = self._rapido_com_repeticao(mensagem)
        except ChaveRecusada:
            raise
        except ErroCerebro:
            return self._perguntar(FORTE, mensagem) or "Nao consegui responder essa."
        if not resposta_ruim(resposta):
            return resposta
        try:        # o rapido nao soube: o forte tenta; se falhar, fica a primeira
            return self._perguntar(FORTE, mensagem) or resposta or "Nao sei responder essa."
        except ErroCerebro:
            return resposta or "Nao sei responder essa."

    def _rapido_com_repeticao(self, mensagem: str) -> str:
        try:
            return self._perguntar(RAPIDO, mensagem, pensar=False)
        except ChaveRecusada:
            raise
        except ErroCerebro:     # a 2a vez vai sem o ajuste extra, caso ele seja o problema
            return self._perguntar(RAPIDO, mensagem)

    # ---------- pedido e limite ----------

    def _perguntar(self, modelo: str, mensagem: str, pensar: bool = True) -> str:
        agora = datetime.now().strftime("%H:%M de %d/%m/%Y")
        mensagens = [{"role": "system", "content": INSTRUCOES.format(agora=agora)
                      + ESTILO[modelo]},
                     *self.historico, {"role": "user", "content": mensagem}]
        self._respeitar_limite()
        try:
            return chamar(modelo, mensagens, pensar)
        except LimiteAtingido as e:
            self.avisar("So um segundo.")
            time.sleep(e.espera)
            self._respeitar_limite()
            return chamar(modelo, mensagens, pensar)

    def _respeitar_limite(self) -> None:
        agora = time.monotonic()
        while self._horarios and agora - self._horarios[0] >= 60:
            self._horarios.popleft()
        if len(self._horarios) >= LIMITE_POR_MINUTO:
            self.avisar("So um segundo.")
            time.sleep(60 - (agora - self._horarios[0]))
            self._horarios.popleft()
        self._horarios.append(time.monotonic())
