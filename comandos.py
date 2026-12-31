"""Comandos que o Jarvis resolve sozinho, sem passar pelo modelo de linguagem.

Horas, tarefas, abrir programas, clima, noticias, rotinas e lembretes; as acoes no
computador ficam em acoes.py. As frases faladas tem
acento de proposito: sem ele a voz pronuncia errado.

Clima e noticias sao os unicos que usam a internet (Open-Meteo e um RSS), sem
conta nem chave. Cidade, programas e rotinas ficam em rotinas.json.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unicodedata
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

import jarvis
from acoes import Acoes, entender_lembrete

AVISAR = "avisar lembretes vencidos"  # pedido interno, feito por rotina_da_hora
CONFIG = Path(__file__).with_name("rotinas.json")
MESES = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()
DIAS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira",
        "sábado", "domingo")
NUMEROS = {n: i for i, n in enumerate(
    "um dois tres quatro cinco seis sete oito nove dez".split(), 1)} | {"uma": 1, "duas": 2}
# Codigos de tempo da OMM, usados pelo Open-Meteo: (ate este codigo, descricao).
TEMPO = ((0, "céu limpo"), (2, "poucas nuvens"), (3, "céu nublado"), (48, "neblina"),
         (57, "garoa"), (67, "chuva"), (77, "neve"), (82, "pancadas de chuva"),
         (86, "neve"), (99, "trovoadas"))


def normalizar(texto: str) -> str:
    """Minusculas, sem acento e sem pontuacao, para comparar frases."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    limpo = "".join(c if c.isalnum() else " " for c in texto if not unicodedata.combining(c))
    return " ".join(limpo.split())


def baixar(url: str) -> bytes:
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=8) as r:
        return r.read(2_000_000)


def abrir_endereco(endereco: str) -> None:
    """Abre um site ou o programa dono do endereco, como `spotify:`."""
    if endereco.startswith(("http://", "https://")):
        webbrowser.open(endereco)
    elif sys.platform == "win32":
        import os

        os.startfile(endereco)
    else:
        subprocess.Popen(
            ["open" if sys.platform == "darwin" else "xdg-open", endereco],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )


class Comandos:
    def __init__(self, config: dict | None = None, *, agora=datetime.now,
                 baixar=baixar, abrir=abrir_endereco) -> None:
        if config is None:
            config = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
        self.config = config
        self.programas = {normalizar(k): v for k, v in config.get("programas", {}).items()}
        self.rotinas = {normalizar(k): v for k, v in config.get("rotinas", {}).items()}
        self._agora, self._baixar, self._abrir = agora, baixar, abrir
        self._ja_rodou: dict[str, object] = {}
        self.acoes = Acoes(abrir)
        self._lembretes: list[dict] = jarvis.carregar().get("lembretes", [])

    def responder(self, frase: str) -> str | None:
        """Resposta para falar, ou None quando a frase e para o modelo de linguagem."""
        n = re.sub(r"^(por favor )|( por favor| agora)$", "", normalizar(frase))
        if n == AVISAR:
            return self._avisar()
        if (resposta := self.acoes.confirmar(n)) is not None:
            return resposta
        rotina = re.sub(r"^(ativar?|inicia[r]?|comeca[r]?|roda[r]?)( a)?( rotina)? ", "", n)
        if rotina in self.rotinas:
            return self._rodar(rotina)
        return self._comando(n, frase)

    def rotina_da_hora(self) -> str | None:
        """Pedido a fazer agora: lembrete vencido ou rotina deste minuto (uma vez por dia)."""
        agora = self._agora()
        if self._vencidos():
            return AVISAR
        for nome, rotina in self.rotinas.items():
            if rotina.get("horario") == f"{agora:%H:%M}" and self._ja_rodou.get(nome) != agora.date():
                self._ja_rodou[nome] = agora.date()
                return nome
        return None

    def _rodar(self, nome: str) -> str:
        falas = []
        for passo in self.rotinas[nome].get("passos", []):
            if passo.lower().startswith("falar:"):
                falas.append(passo.split(":", 1)[1].strip())
            else:
                falas.append(self._comando(normalizar(passo), passo)
                             or f"Não conheço o passo {passo}.")
        return " ".join(falas)

    def _comando(self, n: str, frase: str) -> str | None:
        agora = self._agora()
        if re.fullmatch(r"(me diga |me fala )?(que )?horas?( sao| e| tem)?", n):
            inicio = "É 1 hora" if agora.hour == 1 else f"São {agora.hour} horas"
            return inicio + (f" e {agora.minute} minutos." if agora.minute else ".")
        if re.fullmatch(r"data|(que|qual) (dia|data)( e)? hoje|(qual )?a data de hoje", n):
            return f"Hoje é {DIAS[agora.weekday()]}, {agora.day} de {MESES[agora.month - 1]}."
        if re.fullmatch(
            r"(como (esta|ta) |qual (e )?)?(o |a )?(clima|tempo|previsao do tempo)( de| para)?( hoje)?"
            r"|vai chover( hoje)?", n
        ):
            return self._clima()
        if re.fullmatch(
            r"(me (conta|fala|diga) |quais (sao )?)?(as )?(ultimas |principais )?noticias( de| do dia)?( hoje)?", n
        ):
            return self._noticias()
        if m := re.fullmatch(r"(?:abre|abrir|abra)(?: o| a)? (.+)", n):
            return self._abrir_programa(m[1])
        if pedido := entender_lembrete(re.sub(r"^por favor,? |,? por favor\W*$", "", frase, flags=re.I), agora):
            return self._lembrar(*pedido)
        if re.fullmatch(r"(quais (sao )?)?(os )?(meus )?lembretes", n):
            return self._listar_lembretes()
        if re.fullmatch(r"(apaga|apagar|cancela|cancelar)( todos)?( os)?( meus)? lembretes", n):
            self._guardar_lembretes([])
            return "Apaguei os lembretes."
        if (resposta := self.acoes.responder(n)) is not None:
            return resposta
        return self._tarefas(n, frase)

    # ---------- lembretes ----------

    def _guardar_lembretes(self, lembretes: list[dict]) -> None:
        self._lembretes = lembretes
        dados = jarvis.carregar()
        dados["lembretes"] = lembretes
        jarvis.salvar(dados)

    def _lembrar(self, texto: str, quando: datetime) -> str:
        novo = {"texto": texto, "quando": quando.isoformat(timespec="seconds")}
        self._guardar_lembretes([*self._lembretes, novo])
        dia = "" if quando.date() == self._agora().date() else f" do dia {quando.day}"
        return f"Combinado, aviso às {quando:%H:%M}{dia}: {texto}."

    def _vencidos(self) -> list[dict]:
        agora = self._agora()
        return [x for x in self._lembretes if datetime.fromisoformat(x["quando"]) <= agora]

    def _avisar(self) -> str:
        vencidos = self._vencidos()
        if not vencidos:
            return "Nenhum lembrete agora."
        self._guardar_lembretes([x for x in self._lembretes if x not in vencidos])
        return "Lembrete: " + "; ".join(x["texto"] for x in vencidos) + "."

    def _listar_lembretes(self) -> str:
        if not self._lembretes:
            return "Você não tem lembretes."
        return "Seus lembretes: " + "; ".join(
            f"{x['texto']}, às {datetime.fromisoformat(x['quando']):%H:%M}" for x in self._lembretes
        ) + "."

    # ---------- programas, clima e noticias ----------

    def _abrir_programa(self, nome: str) -> str:
        # So abre o que esta em rotinas.json: a voz nunca roda um comando qualquer.
        endereco = self.programas.get(nome)
        if endereco is None:
            return f"{nome} não está na minha lista de programas."
        try:
            self._abrir(endereco)
        except OSError:
            return f"Não consegui abrir {nome}. Veja se está instalado."
        return f"Abrindo {nome}."

    def _clima(self) -> str:
        cidade = self.config.get("cidade", "").strip()
        if not cidade:
            return "Falta colocar a sua cidade no arquivo rotinas."
        try:
            local = json.loads(self._baixar(
                "https://geocoding-api.open-meteo.com/v1/search?"
                + urlencode({"name": cidade, "count": 1, "language": "pt"})
            )).get("results")
            if not local:
                return f"Não encontrei a cidade {cidade}."
            previsao = json.loads(self._baixar(
                "https://api.open-meteo.com/v1/forecast?" + urlencode({
                    "latitude": local[0]["latitude"], "longitude": local[0]["longitude"],
                    "current": "temperature_2m,weather_code",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "timezone": "auto", "forecast_days": 1,
                })
            ))
            atual, dia = previsao["current"], previsao["daily"]
            ceu = next(d for ate, d in TEMPO if atual["weather_code"] <= ate)
            chuva = dia["precipitation_probability_max"][0]
            return (
                f"Em {local[0]['name']} faz {atual['temperature_2m']:.0f} graus, com {ceu}. "
                f"Hoje a mínima é {dia['temperature_2m_min'][0]:.0f} e a máxima, "
                f"{dia['temperature_2m_max'][0]:.0f}."
                + (f" A chance de chuva é de {chuva:.0f} por cento." if chuva is not None else "")
            )
        except (OSError, ValueError, LookupError, TypeError, AttributeError, StopIteration):
            return "Não consegui ver o clima agora."

    def _noticias(self) -> str:
        endereco = self.config.get("noticias", "")
        if not endereco:
            return "Falta colocar um endereço de notícias no arquivo rotinas."
        try:
            raiz = ElementTree.fromstring(self._baixar(endereco))
        except (OSError, ValueError, ElementTree.ParseError):
            return "Não consegui ver as notícias agora."
        titulos = [" ".join((t.text or "").split()) for t in raiz.iterfind(".//item/title")]
        titulos = [t.rstrip(".") for t in titulos if t][:3]
        return "As notícias: " + ". ".join(titulos) + "." if titulos else "Não achei notícias agora."

    # ---------- tarefas (as mesmas do jarvis.py) ----------

    def _tarefas(self, n: str, frase: str) -> str | None:
        if re.fullmatch(r"(quais (sao )?)?(as )?(minhas )?tarefas", n):
            abertas = [(i, t["titulo"]) for i, t in enumerate(jarvis.carregar()["tarefas"], 1)
                       if not t["feita"]]
            if not abertas:
                return "Você não tem tarefas pendentes."
            return "Suas tarefas: " + "; ".join(f"{i}, {titulo}" for i, titulo in abertas) + "."
        if re.match(r"(adiciona|adicionar|adicione|anota|cria|nova)( a| uma)?( nova)? tarefa ", n):
            titulo = re.split(r"tarefa\W+", frase, maxsplit=1, flags=re.I)[1].strip().rstrip(".")
            dados = jarvis.carregar()
            dados["tarefas"].append({"titulo": titulo, "feita": False})
            jarvis.salvar(dados)
            return f"Tarefa adicionada: {titulo}."
        if m := re.fullmatch(r"(?:concluir|conclui|conclua|terminei)(?: a)? tarefa (\w+)", n):
            numero = int(m[1]) if m[1].isdecimal() else NUMEROS.get(m[1], 0)
            dados = jarvis.carregar()
            if not 1 <= numero <= len(dados["tarefas"]):
                return "Não achei essa tarefa."
            dados["tarefas"][numero - 1]["feita"] = True
            jarvis.salvar(dados)
            return f"Tarefa concluída: {dados['tarefas'][numero - 1]['titulo']}."
        return None
