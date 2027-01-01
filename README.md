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

## Cerebro (NVIDIA)

O que nao for comando local vai para o `cerebro.py`, que escolhe entre um modelo rapido e
um forte. A chave fica so na variavel de ambiente `NVIDIA_API_KEY`; sem ela, os comandos
locais continuam funcionando. Para conferir os dois modelos: `python testar_cerebro.py`.

## Testes

```bash
python -m unittest discover -s tests
```

## Instalador do Jarvis Mark-LVIII (Windows)

A pasta `instalador/` instala o [Mark-LVIII](https://github.com/FatihMakes/Mark-LVIII),
de FatihMakes (licença CC BY-NC 4.0, sem uso comercial), e acrescenta, sem alterar o código dele:

- **Autorreparo:** conserta arquivos, pacotes e configurações, e reabre o app se ele cair.
- **Segundo plano:** fechar a janela deixa o Jarvis perto do relógio.
- **Cérebro da NVIDIA:** com voz em português rodando no próprio PC.

Abra `instalador/Instalar-Jarvis.bat`. Os registros ficam em `%USERPROFILE%\.jarvis-mark`.
