# Meu Jarvis

Assistente pessoal do Joao, programado em **Python puro** (sem instalar nada).

## Como rodar

```bash
python jarvis.py
```

Um comando direto:

```bash
python jarvis.py "que horas sao"
python jarvis.py "sub-rede 192.168.0.22"
```

## Comandos

- `ajuda` — lista tudo
- `que horas sao` / `data`
- `modo normal|estudos|negocios|hacker|treino`
- `adiciona tarefa: estudar Python` / `tarefas` / `concluir tarefa 1`
- `lembra que ...` / `memoria`
- `meta 500 primeiros reais` / `metas`
- `sub-rede 192.168.0.22`
- `senha` — gera senha forte
- `base64 texto` / `cesar texto`
- `sair`

Tarefas, metas e memoria ficam salvas em `dados.json` (criado ao usar, fora do Git).

## Ligar a IA (Claude)

1. Cria uma conta e uma chave em https://platform.claude.com (a API e paga por
   uso, separada da assinatura do Claude)
2. Salva a chave num arquivo `chave_claude.txt`, na mesma pasta do `jarvis.py`
   (ou na variavel de ambiente `ANTHROPIC_API_KEY`)
3. Roda `python jarvis.py` e conversa: `me ajuda a organizar meu dia`

A IA tambem usa tarefas, metas, memoria, modo e sub-rede: `anota que preciso
estudar redes amanha`. Sem chave, os comandos fixos continuam funcionando.

- O arquivo da chave fica fora do Git. Nunca compartilhe a chave.
- Com a IA ligada, suas perguntas, a memoria e os dados que ela consultar vao
  para a Anthropic. Nao guarde senhas na memoria.
- Para trocar o modelo, use a variavel de ambiente `CLAUDE_MODELO`.

## Testes

```bash
python -m unittest discover -s tests
```
