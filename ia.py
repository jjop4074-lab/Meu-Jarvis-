"""Conversa com IA (Google Gemini) usando so a biblioteca padrao do Python."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

ARQUIVO_CHAVE = Path(__file__).with_name("chave_gemini.txt")
URL_BASE = "https://generativelanguage.googleapis.com/v1beta"
MODELO_PADRAO = "gemini-flash-latest"
MAX_HISTORICO = 20  # mensagens guardadas (pergunta + resposta = 2)
MAX_RODADAS = 5  # quantas vezes a IA pode usar comandos numa pergunta

FERRAMENTA = {
    "functionDeclarations": [{
        "name": "executar_comando",
        "description": (
            "Executa um comando do Jarvis e devolve o resultado. Comandos: "
            "'tarefas' | 'adiciona tarefa: TITULO' | 'concluir tarefa NUMERO' | "
            "'memoria' | 'lembra que FATO' | 'metas' | 'meta VALOR NOME' | "
            "'modo normal|estudos|negocios|hacker|treino' | 'sub-rede IP'. "
            "So altere dados quando o usuario pedir. Antes de concluir uma "
            "tarefa, use 'tarefas' para achar o numero certo."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {"comando": {"type": "STRING"}},
            "required": ["comando"],
        },
    }]
}


class ErroIA(Exception):
    """Falha com mensagem pronta para mostrar ao usuario."""


def ler_chave() -> str:
    chave = os.environ.get("GEMINI_API_KEY", "").strip()
    if not chave and ARQUIVO_CHAVE.exists():
        # utf-8-sig: o Bloco de Notas pode gravar um BOM no inicio
        chave = ARQUIVO_CHAVE.read_text(encoding="utf-8-sig").strip()
    return chave


def _chamar(corpo: dict, chave: str) -> dict:
    modelo = os.environ.get("GEMINI_MODELO", MODELO_PADRAO)
    pedido = urllib.request.Request(
        f"{URL_BASE}/models/{modelo}:generateContent",
        data=json.dumps(corpo).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": chave},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=60) as resposta:
            return json.load(resposta)
    except urllib.error.HTTPError as erro:
        detalhe = erro.read().decode("utf-8", "replace")
        if erro.code in (401, 403) or "API_KEY_INVALID" in detalhe:
            raise ErroIA("A chave do Gemini foi recusada. Confere a chave.") from erro
        if erro.code == 429:
            raise ErroIA("Limite do Gemini atingido. Tenta de novo mais tarde.") from erro
        if erro.code == 404:
            raise ErroIA(f"Modelo '{modelo}' nao encontrado. Ajusta GEMINI_MODELO.") from erro
        raise ErroIA(f"O Gemini respondeu com erro {erro.code}. Tenta de novo.") from erro
    except (OSError, ValueError) as erro:
        raise ErroIA("Nao consegui falar com o Gemini. Confere a internet.") from erro


def _instrucoes(dados: dict) -> str:
    texto = (
        "Voce e o Jarvis, assistente pessoal do Joao. Responda em portugues do "
        "Brasil, de forma curta e direta, em texto simples sem Markdown. "
        "Nunca diga que fez algo que nao fez. "
        f"Modo atual: {dados.get('modo', 'normal')}."
    )
    if dados.get("memorias"):
        texto += "\nFatos que o Joao pediu para lembrar:\n- " + "\n- ".join(dados["memorias"])
    return texto


def perguntar(
    texto: str, dados: dict, historico: list, executar: Callable[[str], str], chave: str
) -> str:
    """Pergunta a IA. `executar` roda os comandos que ela pedir."""
    conversa = historico + [{"role": "user", "parts": [{"text": texto}]}]
    for _ in range(MAX_RODADAS):
        resposta = _chamar({
            "systemInstruction": {"parts": [{"text": _instrucoes(dados)}]},
            "contents": conversa,
            "tools": [FERRAMENTA],
        }, chave)
        candidatos = resposta.get("candidates") or [{}]
        conteudo = candidatos[0].get("content") or {}
        partes = conteudo.get("parts") or []
        chamadas = [p["functionCall"] for p in partes if "functionCall" in p]
        if not chamadas:
            final = "".join(
                p.get("text", "") for p in partes if not p.get("thought")
            ).strip()
            if not final:
                raise ErroIA("A IA nao devolveu resposta. Tenta perguntar de outro jeito.")
            historico += [
                {"role": "user", "parts": [{"text": texto}]},
                {"role": "model", "parts": [{"text": final}]},
            ]
            del historico[:-MAX_HISTORICO]
            return final

        conversa.append(conteudo)  # intacto: o Gemini exige as assinaturas de volta
        resultados = []
        for chamada in chamadas:
            comando = str((chamada.get("args") or {}).get("comando", ""))
            retorno = {"name": chamada["name"], "response": {"resultado": executar(comando)}}
            if "id" in chamada:
                retorno["id"] = chamada["id"]
            resultados.append({"functionResponse": retorno})
        conversa.append({"role": "user", "parts": resultados})
    raise ErroIA("A IA se enrolou com os comandos. Confere tarefas e metas antes de repetir.")
