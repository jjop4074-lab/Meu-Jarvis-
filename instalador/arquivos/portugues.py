"""Deixa o Mark-LVIII em portugues do Brasil, sem alterar o codigo dele.

Traduz so na hora de desenhar na tela: por dentro, o app continua comparando os textos
em ingles. Tambem tira da resposta a formatacao (**, #, listas) que a voz leria em voz alta.
"""
from __future__ import annotations

import re
from functools import lru_cache, wraps
from pathlib import Path

INSTRUCAO = """
[IDIOMA E FORMATO - ESCOLHA DO USUARIO]
Fale sempre em portugues do Brasil, mesmo que ferramentas, registros ou estas instrucoes
estejam em ingles. So use outro idioma se o usuario pedir claramente.
Sua resposta e lida em voz alta: escreva texto corrido, sem markdown, asteriscos, cerquilhas,
tabelas, listas ou emojis. Se precisar enumerar, diga "primeiro", "segundo".
"""
_DIAS = dict(zip("Mon Tue Wed Thu Fri Sat Sun".split(), "seg ter qua qui sex sáb dom".split()))
_MESES = dict(zip("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
                  "jan fev mar abr mai jun jul ago set out nov dez".split()))
_exatos: dict[str, str] = {}
_modelos: list[tuple[re.Pattern, str]] = []


def _carregar() -> None:
    for linha in Path(__file__).with_name("portugues.txt").read_text("utf-8").splitlines():
        if linha.startswith("# ") or " => " not in linha:
            continue
        en, pt = (x.replace("\\n", "\n") for x in linha.split(" => ", 1))
        if "{}" in en:
            padrao = "(.+?)".join(re.escape(p) for p in en.split("{}"))
            _modelos.append((re.compile(padrao, re.S), pt))
        else:
            _exatos[en] = pt


def _procurar(texto: str) -> str | None:
    if texto in _exatos:
        return _exatos[texto]
    for padrao, pt in _modelos:
        m = padrao.fullmatch(texto)
        if m:
            partes = iter([traduzir(g) for g in m.groups()])
            return re.sub(r"\{\}", lambda _: next(partes, ""), pt)
    m = re.fullmatch(r"([A-Z][a-z]{2}) (\d\d) ([A-Z][a-z]{2}) (\d{4})", texto)
    if m and m[1] in _DIAS and m[3] in _MESES:
        return f"{_DIAS[m[1]]} {m[2]} {_MESES[m[3]]} {m[4]}"
    m = re.fullmatch(r"([A-Z][a-z]{2}) (\d\d:\d\d)", texto)
    if m and m[1] in _DIAS:
        return f"{_DIAS[m[1]]} {m[2]}"
    return None


@lru_cache(maxsize=4096)
def traduzir(texto: str) -> str:
    if not isinstance(texto, str) or len(texto) > 600 or not re.search("[A-Za-z]{2}", texto):
        return texto
    # Inteiro; sem espacos nas pontas; sem os icones do comeco.
    cortes = [re.fullmatch(c, texto, re.S).groups() for c in
              (r"()(.*)()", r"(\s*)(.*?)(\s*)", r"([^A-Za-z0-9{]*)(.*?)(\s*)")]
    for procurar in (_exatos.get, _procurar):   # frase exata vence modelo com {}
        for antes, meio, depois in cortes:
            achado = procurar(meio)
            if achado is not None:
                return antes + achado + depois
    # Textos montados em pedacos: "titulo\ndescricao", "nome   -   detalhe".
    for separador in ("\n", r"\s+—\s+", r"\s+·\s+"):
        pedacos = re.split(f"({separador})", texto)
        if len(pedacos) > 1:
            return "".join(traduzir(p) for p in pedacos)
    return texto


def limpar_fala(texto: str) -> str:
    """Tira a marcacao de markdown e mantem as palavras."""
    t = re.sub(r"!?\[([^\]]+)\]\([^)\s]*\)", r"\1", texto or "")
    t = re.sub(r"(?m)^\s*(?:#{1,6}\s+|>\s+|[-*+•]\s+|[-*_]{3,}\s*$|```\w*\s*$)", "", t)
    t = re.sub(r"(?<=\d)\s*\*\s*(?=\d)", " vezes ", t)
    t = re.sub(r"\*+|`+|~~|(?<!\w)_+(?=\w)|(?<=\w)_+(?!\w)", "", t)
    t = re.sub(r"(?m)^\s*\|?[\s:|-]*-{3,}[\s:|-]*$", "", t).replace("|", " ")
    return re.sub(r"[ \t]{2,}", " ", t)


def _trocar_texto(classe, nome: str) -> None:
    """Faz `classe.nome` receber os textos ja traduzidos."""
    original = getattr(classe, nome)

    @wraps(original)
    def novo(self, *args, **kw):
        return original(self, *[traduzir(a) if type(a) is str else a for a in args], **kw)
    setattr(classe, nome, novo)


def preparar_voz() -> None:
    from memory import memory_manager
    from providers import base, engine_pipeline

    falavel, said = engine_pipeline._speakable, base.Msg.said
    engine_pipeline._speakable = lambda t: falavel(limpar_fala(traduzir(t)))
    base.Msg.said = staticmethod(lambda t: said(limpar_fala(traduzir(t))))

    lembrancas = memory_manager.format_memory_for_prompt
    memory_manager.format_memory_for_prompt = lambda *a, **k: (lembrancas(*a, **k) or "") + INSTRUCAO


def preparar_idioma() -> None:
    from memory import config_manager as cm
    if cm.config_exists() and not cm.load_api_keys().get("ui_language"):
        cm.update_config(ui_language="pt")


def preparar_tela() -> None:
    from PyQt6 import QtGui, QtWidgets as w
    for classe, nomes in ((w.QLabel, ("__init__", "setText")),
                          (w.QPushButton, ("__init__",)), (w.QAbstractButton, ("setText",)),
                          (w.QWidget, ("setToolTip", "setWindowTitle")),
                          (w.QLineEdit, ("setPlaceholderText",)),
                          (QtGui.QPainter, ("drawText",)),
                          # as medidas acompanham, para o texto traduzido caber onde e desenhado
                          (QtGui.QFontMetrics, ("horizontalAdvance", "elidedText", "boundingRect")),
                          (QtGui.QFontMetricsF, ("horizontalAdvance", "elidedText", "boundingRect"))):
        for nome in nomes:
            _trocar_texto(classe, nome)

    adicionar = w.QComboBox.addItem

    def add_item(self, *args):
        # So com um valor por tras: sem ele, o app salvaria o proprio texto.
        if len(args) > 1 and type(args[0]) is str and isinstance(args[1], str):
            args = (traduzir(args[0]), *args[1:])
        return adicionar(self, *args)
    w.QComboBox.addItem = add_item

    from gui import widgets
    # O titulo aparece letra por letra na abertura: precisa chegar ja traduzido.
    _trocar_texto(widgets.HoloPanel, "__init__")
    separar = widgets.LogWidget._split

    def split(self, texto):
        marca, rotulo, palavras = separar(self, texto)
        if marca not in ("you", "ai"):      # a conversa fica como foi dita
            palavras = traduzir(palavras)
        return marca, {"YOU": "VOCÊ", "ERR": "ERRO", "FILE": "ARQ"}.get(rotulo, rotulo), palavras
    widgets.LogWidget._split = split


def aplicar() -> None:
    """Cada parte e opcional: uma versao nova do app nao pode deixar de abrir por isso."""
    _carregar()
    for parte in (preparar_voz, preparar_idioma, preparar_tela):
        try:
            parte()
        except Exception as e:
            print(f"[portugues] {parte.__name__}: {type(e).__name__}: {e}", flush=True)
