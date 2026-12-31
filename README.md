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

## Conversa por voz

`palmas.py` acorda o [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) quando
voce bate duas palmas ou chama "Jarvis". Precisa do OpenJarvis ja instalado, com os
extras de voz (`speech` e `voice`), e roda com o Python dele:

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
- Da para pedir direto: "Jarvis, abre o Spotify".
- Uma barra aparece no topo da tela quando ele acorda (`--sem-barra` desliga).
- Bip agudo: pode falar. Bip grave: voltou a dormir.
- Depois da resposta ele continua ouvindo; para dormir, fique em silencio ou diga "tchau".
- Se nao reconhece as palmas, use `--volume-minimo 0.03`. Se acorda a toa, use `0.1`.
- Se acorda sozinho com a TV ou conversas, use `--sem-nome`: so as palmas acordam.
- O filtro de ruido do microfone pode apagar as palmas; desligue se nada aparecer no teste.

### Comandos e rotinas

Respondem na hora, sem o modelo de linguagem: horas, data, clima, noticias, `abre o ...`,
`minhas tarefas`, `adiciona tarefa ...`, `concluir tarefa 1` e o nome de qualquer rotina.
O resto da conversa vai para o modelo local ou, se existir o arquivo `chave_claude.txt`,
para o Claude (veja "Ligar a IA").

No computador (volume, bloqueio, desligar e bateria so no Windows, com o Python do Windows):

- `aumenta o volume`, `abaixa o volume`, `tira o som`
- `bloqueia o computador`
- `desliga o computador` / `reinicia o computador`: pede um "sim", espera 30 segundos
  e aceita `cancela`
- `como esta o computador`, `bateria`
- `pesquisa receita de bolo`, `toca lofi no youtube` (abre os resultados no navegador)
- `me lembra de beber agua em 10 minutos`, `me lembra de estudar as 15:30`,
  `timer de 5 minutos`, `meus lembretes`, `apaga os lembretes`

Os lembretes tocam enquanto o `palmas.py` estiver aberto e dormindo.

Tudo se ajusta em `rotinas.json`:

- `cidade`: preencha com a sua para o clima funcionar.
- `programas`: so o que esta nesta lista pode ser aberto por voz.
- `rotinas`: cada uma tem `passos` (um comando, ou `falar: texto`) e, se quiser, um
  `horario` como `"07:30"`. Com horario, ela roda sozinha se o Jarvis estiver ligado.

Clima (Open-Meteo) e noticias (RSS) usam a internet, sem conta nem chave. O servico do
clima recebe o nome da cidade. Pesquisas abrem o navegador. O resto funciona sem
internet, menos o Claude, se voce ligar.

## Testes

```bash
python -m unittest discover -s tests
```
