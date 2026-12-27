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

## Testes

```bash
python -m unittest discover -s tests
```
