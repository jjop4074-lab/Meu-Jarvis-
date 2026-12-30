#!/usr/bin/env python3
"""Meu Jarvis - assistente pessoal do Joao, em Python puro (sem dependencias).

Uso:
    python jarvis.py                 # modo conversa
    python jarvis.py "que horas sao" # um comando e sai
"""
from __future__ import annotations

import base64
import ipaddress
import json
import secrets
import string
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

import ia

DADOS = Path(__file__).with_name("dados.json")
MODOS = ("normal", "estudos", "negocios", "hacker", "treino")
# Unicos comandos que a IA pode usar (senha fica fora: nao deve ir para a internet)
COMANDOS_IA = ("tarefas", "adiciona tarefa:", "concluir tarefa ", "memoria", "lembra que ",
               "metas", "meta ", "modo ", "sub-rede ")


def sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto.lower())
        if not unicodedata.combining(c)
    ).strip()


def carregar() -> dict:
    if DADOS.exists():
        try:
            return json.loads(DADOS.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"tarefas": [], "metas": [], "memorias": [], "modo": "normal"}


def salvar(dados: dict) -> None:
    DADOS.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- ferramentas ----------

def sub_rede(ip: str, prefixo: int = 24) -> str:
    rede = ipaddress.ip_network(f"{ip}/{prefixo}", strict=False)
    return (
        f"Rede: {rede.network_address}/{prefixo} | Mascara: {rede.netmask} | "
        f"Broadcast: {rede.broadcast_address} | Hosts utilizaveis: {max(rede.num_addresses - 2, 0)}"
    )


def senha_forte(tamanho: int = 16) -> str:
    alfabeto = string.ascii_letters + string.digits + "!@#$%&*"
    return "".join(secrets.choice(alfabeto) for _ in range(max(8, tamanho)))


def cesar(texto: str, deslocamento: int = 3) -> str:
    saida = []
    for c in texto:
        if c.isalpha():
            base = "A" if c.isupper() else "a"
            saida.append(chr((ord(c) - ord(base) + deslocamento) % 26 + ord(base)))
        else:
            saida.append(c)
    return "".join(saida)


# ---------- cerebro ----------

def comando_fixo(comando: str, dados: dict) -> str | None:
    """Responde sem IA. Devolve None quando nao conhece o comando."""
    cmd = sem_acento(comando)
    agora = datetime.now()

    if not cmd:
        return "Fala comigo, Joao."
    if cmd in {"sair", "exit", "tchau"}:
        return "__SAIR__"
    if "que horas" in cmd or cmd == "hora":
        return f"Agora sao {agora:%H:%M}, Joao."
    if "que dia" in cmd or cmd == "data":
        return f"Hoje e {agora:%d/%m/%Y}."
    if cmd.startswith("modo "):
        modo = cmd.removeprefix("modo ").strip()
        if modo in MODOS:
            dados["modo"] = modo
            salvar(dados)
            return f"Modo {modo} ativado."
        return f"Modos: {', '.join(MODOS)}."
    if cmd.startswith(("adiciona tarefa:", "adicionar tarefa:", "tarefa:")):
        titulo = comando.split(":", 1)[1].strip()
        if titulo:
            dados["tarefas"].append({"titulo": titulo, "feita": False})
            salvar(dados)
            return f"Tarefa adicionada: {titulo}"
    if cmd in {"tarefas", "minhas tarefas", "lista tarefas"}:
        if not dados["tarefas"]:
            return "Nenhuma tarefa. Fala: adiciona tarefa: estudar Python"
        linhas = [
            f"{i}. [{'x' if t['feita'] else ' '}] {t['titulo']}"
            for i, t in enumerate(dados["tarefas"], 1)
        ]
        return "\n".join(linhas)
    if cmd.startswith("concluir tarefa"):
        partes = cmd.split()
        if partes[-1].isdigit():
            i = int(partes[-1]) - 1
            if 0 <= i < len(dados["tarefas"]):
                dados["tarefas"][i]["feita"] = True
                salvar(dados)
                return f"Concluida: {dados['tarefas'][i]['titulo']}"
        return "Usa: concluir tarefa 1"
    if cmd.startswith("lembra que "):
        fato = comando[len("lembra que "):].strip() if comando.lower().startswith("lembra") else comando
        dados["memorias"].append(fato)
        salvar(dados)
        return f"Guardei na memoria: {fato}"
    if cmd in {"memoria", "o que voce lembra"}:
        return "\n".join(dados["memorias"]) or "Memoria vazia por enquanto."
    if cmd.startswith("meta "):
        # meta 500 primeiros reais  ->  meta <valor> <nome>
        partes = comando.split(maxsplit=2)
        if len(partes) == 3 and partes[1].replace(",", ".").replace(".", "", 1).isdigit():
            valor = float(partes[1].replace(",", "."))
            dados["metas"].append({"nome": partes[2], "alvo": valor, "atual": 0.0})
            salvar(dados)
            return f"Meta criada: {partes[2]} (R$ {valor:.2f})"
        return "Usa: meta 500 primeiros reais"
    if cmd == "metas":
        if not dados["metas"]:
            return "Nenhuma meta. Fala: meta 500 primeiros reais"
        return "\n".join(
            f"{m['nome']}: R$ {m['atual']:.2f} de R$ {m['alvo']:.2f} "
            f"({(m['atual'] / m['alvo'] * 100 if m['alvo'] else 0):.0f}%)"
            for m in dados["metas"]
        )
    if "sub-rede" in cmd or "subnet" in cmd or "subrede" in cmd:
        for palavra in cmd.replace("/", " ").split():
            try:
                ipaddress.ip_address(palavra)
                return sub_rede(palavra)
            except ValueError:
                continue
        return sub_rede("192.168.0.22")
    if "senha" in cmd:
        return f"Senha forte: {senha_forte()}"
    if cmd.startswith("base64 "):
        texto = comando.split(" ", 1)[1]
        return base64.b64encode(texto.encode()).decode()
    if cmd.startswith("cesar "):
        return cesar(comando.split(" ", 1)[1])
    if cmd in {"ajuda", "help", "comandos"}:
        return (
            "Comandos: que horas sao | data | modo hacker | adiciona tarefa: X | "
            "tarefas | concluir tarefa 1 | lembra que X | memoria | "
            "meta 500 primeiros reais | metas | sub-rede 192.168.0.22 | "
            "senha | base64 texto | cesar texto | sair\n"
            "Com a IA ligada, pode perguntar qualquer outra coisa."
        )
    if cmd.rstrip("!?., ") in {"oi", "ola", "e ai", "oi jarvis", "ola jarvis", "e ai jarvis"}:
        return f"Ola, Joao. Modo {dados.get('modo', 'normal')} ativo. Digita 'ajuda'."
    return None


def executar_para_ia(comando: str, dados: dict) -> str:
    if not sem_acento(comando).startswith(COMANDOS_IA):
        return "Comando nao permitido."
    return comando_fixo(comando, dados) or "Comando desconhecido."


def responder(comando: str, dados: dict, historico: list | None = None) -> str:
    resposta = comando_fixo(comando, dados)
    if resposta is not None:
        return resposta
    chave = ia.ler_chave()
    if not chave:
        return (
            "Ainda nao sei isso, Joao. Digita 'ajuda' pra ver o que eu ja faco, "
            "ou liga a IA (passo a passo no README)."
        )
    try:
        return ia.perguntar(
            comando, dados, historico if historico is not None else [],
            lambda pedido: executar_para_ia(pedido, dados), chave,
        )
    except ia.ErroIA as erro:
        return str(erro)


def main(argv: list[str]) -> int:
    dados = carregar()
    if argv:
        print(responder(" ".join(argv), dados))
        return 0
    historico: list = []
    estado = "ligada" if ia.ler_chave() else "desligada"
    print(f"Jarvis online (IA {estado}). Digita 'ajuda' ou 'sair'.")
    while True:
        try:
            comando = input("Joao > ")
        except (EOFError, KeyboardInterrupt):
            print("\nAte logo, Joao.")
            return 0
        resposta = responder(comando, dados, historico)
        if resposta == "__SAIR__":
            print("Ate logo, Joao.")
            return 0
        print(f"Jarvis > {resposta}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
