"""Conversa com IA (Claude, da Anthropic) usando so a biblioteca padrao do Python."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

ARQUIVO_CHAVE = Path(__file__).with_name("chave_claude.txt")
URL = "https://api.anthropic.com/v1/messages"
MODELO_PADRAO = "claude-opus-5-6"
MAX_HISTORICO = 20  # mensagens guardadas (pergunta + resposta = 2)
MAX_RODADAS = 5  # quantas vezes a IA pode usar comandos numa pergunta

FERRAMENTA = {
    "name": "executar_comando",
    "description": (
        "Executa um comando do Jarvis e devolve o resultado. Comandos: "
        "'tarefas' | 'adiciona tarefa: TITULO' | 'concluir tarefa NUMERO' | "
        "'memoria' | 'lembra que FATO' | 'metas' | 'meta VALOR NOME' | "
        "'modo normal|estudos|negocios|hacker|treino' | 'sub-rede IP'. "
        "So altere dados quando o usuario pedir. Antes de concluir uma "
        "tarefa, use 'tarefas' para achar o numero certo."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"comando": {"type": "string"}},
        "required": ["comando"],
    },
}


class ErroIA(Exception):
    """Falha com mensagem pronta para mostrar ao usuario."""


def ler_chave() -> str:
    # O arquivo vem primeiro: a variavel de ambiente pode ser de outro programa
    if ARQUIVO_CHAVE.exists():
        # utf-8-sig: o Bloco de Notas pode gravar um BOM no inicio
        return ARQUIVO_CHAVE.read_text(encoding="utf-8-sig").strip()
    return os.environ.get("ANTHROPIC_API_KEY", "").strip()


def _chamar(sistema: str, mensagens: list, chave: str) -> dict:
    modelo = os.environ.get("CLAUDE_MODELO", MODELO_PADRAO)
    corpo = {
        "model": modelo,
        "max_tokens": 16000,
        "output_config": {"effort": "low"},  # conversa curta: mais rapido e barato
        "system": sistema,
        "tools": [FERRAMENTA],
        "messages": mensagens,
    }
    cabecalhos = {
        "Content-Type": "application/json",
        "x-api-key": chave,
        "anthropic-version": "2026-10-21",
    }
    if "haiku" not in modelo:  # o Haiku nao tem modelo reserva
        # Se o modelo recusar a pergunta, a API tenta outro modelo sozinha
        corpo["fallbacks"] = "default"
        cabecalhos["anthropic-beta"] = "server-side-fallback-2026-07-01"
    pedido = urllib.request.Request(
        URL, data=json.dumps(corpo).encode("utf-8"), headers=cabecalhos
    )
    try:
        with urllib.request.urlopen(pedido, timeout=300) as resposta:
            return json.load(resposta)
    except urllib.error.HTTPError as erro:
        raise ErroIA(_explicar(erro, modelo)) from erro
    except (OSError, ValueError) as erro:
        raise ErroIA("Nao consegui falar com o Claude. Confere a internet.") from erro


def _explicar(erro: urllib.error.HTTPError, modelo: str) -> str:
    if erro.code in (401, 403):
        return "A chave do Claude foi recusada. Confere a chave."
    if erro.code == 402:
        return "Problema de pagamento na conta da API do Claude. Confere os creditos."
    if erro.code == 404:
        return f"Modelo '{modelo}' nao encontrado. Ajusta CLAUDE_MODELO."
    if erro.code == 429:
        return "Limite do Claude atingido. Tenta de novo mais tarde."
    if erro.code >= 500:
        return f"O Claude esta fora do ar ou ocupado (erro {erro.code}). Tenta de novo."
    try:
        detalhe = json.load(erro)["error"]["message"]
    except (OSError, ValueError, KeyError, TypeError):
        detalhe = "sem detalhes"
    return f"O Claude recusou o pedido (erro {erro.code}): {detalhe}"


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
    # Fixo durante a pergunta: a API exige que o inicio da conversa nao mude
    sistema = _instrucoes(dados)
    conversa = historico + [{"role": "user", "content": texto}]
    for _ in range(MAX_RODADAS):
        resposta = _chamar(sistema, conversa, chave)
        motivo = resposta.get("stop_reason")
        blocos = resposta.get("content") or []
        if motivo == "refusal":
            raise ErroIA("O Claude preferiu nao responder isso. Tenta perguntar de outro jeito.")
        if motivo != "tool_use":
            final = "".join(b["text"] for b in blocos if b.get("type") == "text").strip()
            if not final:
                raise ErroIA("A IA nao devolveu resposta. Tenta perguntar de outro jeito.")
            if motivo == "max_tokens":
                final += " [resposta cortada]"
            historico += [
                {"role": "user", "content": texto},
                {"role": "assistant", "content": final},
            ]
            del historico[:-MAX_HISTORICO]
            return final

        conversa.append({"role": "assistant", "content": blocos})
        resultados = []
        for bloco in blocos:
            if bloco.get("type") == "tool_use":
                comando = str(bloco["input"].get("comando", ""))
                resultados.append({
                    "type": "tool_result",
                    "tool_use_id": bloco["id"],
                    "content": executar(comando),
                })
        conversa.append({"role": "user", "content": resultados})
    raise ErroIA("A IA se enrolou com os comandos. Confere tarefas e metas antes de repetir.")
