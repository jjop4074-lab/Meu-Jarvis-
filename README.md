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

## Conversa por voz com duas palmas

`palmas.py` acorda o [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) quando
voce bate duas palmas. Precisa do OpenJarvis ja instalado, com os extras de voz
(`speech` e `voice`), e roda com o Python dele:

```bash
# Linux, Mac ou WSL
~/.openjarvis/.venv/bin/python palmas.py --testar
~/.openjarvis/.venv/bin/python palmas.py
```

```powershell
# Windows (PowerShell)
& "$env:LOCALAPPDATA\OpenJarvis\src\.venv\Scripts\python.exe" palmas.py --testar
& "$env:LOCALAPPDATA\OpenJarvis\src\.venv\Scripts\python.exe" palmas.py
```

- Comece pelo `--testar`: ele mostra o que o microfone ouve, sem conversar.
- Bip agudo: pode falar. Bip grave: voltou a dormir.
- Depois da resposta ele continua ouvindo; para dormir, fique em silencio ou diga "tchau".
- Se nao reconhece as palmas, use `--volume-minimo 0.03`. Se acorda a toa, use `0.1`.
- O filtro de ruido do microfone pode apagar as palmas; desligue se nada aparecer no teste.

## Testes

```bash
python -m unittest discover -s tests
```
