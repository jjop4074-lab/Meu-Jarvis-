"""Abre o Mark-LVIII com um ícone perto do relógio, sem alterar o código dele.

Fechar a janela só a esconde; o Jarvis continua ouvindo. Para encerrar de verdade,
clique com o botão direito no ícone e escolha "Encerrar Jarvis".
"""
import os
import runpy
import sys
import traceback
from pathlib import Path

import portugues
from reparar import CASA, QUEDA, travar


def main() -> None:
    pasta, oculto = Path(sys.argv[1]).resolve(), "--oculto" in sys.argv[2:]
    trava = travar("app.trava")
    if trava is None:
        (CASA / "mostrar").touch()
        return
    sinal = CASA / "mostrar"
    sinal.unlink(missing_ok=True)
    os.chdir(pasta)
    sys.path[0] = str(pasta)
    sys.argv = [str(pasta / "main.py")]

    portugues.aplicar()
    import ui
    from PyQt6.QtCore import QTimer
    from PyQt6.QtGui import QAction, QIcon
    from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

    estado = {"saindo": False, "avisou": False, "bandeja": None}
    fechar_original = ui.MainWindow.closeEvent
    iniciar_original = ui.JarvisUI.__init__

    def ao_fechar(janela, evento):
        if estado["saindo"] or estado["bandeja"] is None:
            return fechar_original(janela, evento)
        evento.ignore()
        janela.hide()
        if not estado["avisou"]:
            estado["avisou"] = True
            estado["bandeja"].showMessage(
                "Jarvis em segundo plano",
                "Continuo aqui perto do relógio. Clique no ícone para me abrir.")

    def iniciar(self, *args, **kw):
        iniciar_original(self, *args, **kw)
        app, janela = self._app, self._win

        def mostrar():
            janela.showNormal() if janela.isMinimized() else janela.show()
            janela.raise_()
            janela.activateWindow()

        def sair():
            estado["saindo"] = True
            app.quit()

        def olhar_sinal():
            if sinal.exists():
                sinal.unlink(missing_ok=True)
                mostrar()

        self._relogio_sinal = QTimer()
        self._relogio_sinal.timeout.connect(olhar_sinal)
        self._relogio_sinal.start(500)
        # Ao desligar o Windows a janela precisa fechar de verdade.
        app.commitDataRequest.connect(lambda *_: estado.update(saindo=True))

        if not QSystemTrayIcon.isSystemTrayAvailable():
            return                      # sem bandeja, fechar encerra como no original
        app.setQuitOnLastWindowClosed(False)
        icone = QSystemTrayIcon(QIcon(str(pasta / "config" / "jarvis.ico")), app)
        menu = QMenu()
        for texto, acao in (("Abrir Jarvis", mostrar), ("Encerrar Jarvis", sair)):
            item = QAction(texto, menu)
            item.triggered.connect(acao)
            menu.addAction(item)
        icone.setContextMenu(menu)
        icone.setToolTip("Jarvis")
        icone.activated.connect(
            lambda motivo: mostrar()
            if motivo in (QSystemTrayIcon.ActivationReason.Trigger,
                          QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        icone.show()
        self._menu_bandeja = menu
        estado["bandeja"] = icone
        if oculto and janela._ready:    # sem configuração, a janela precisa aparecer
            janela.hide()

    ui.MainWindow.closeEvent = ao_fechar
    ui.JarvisUI.__init__ = iniciar
    runpy.run_path(str(pasta / "main.py"), run_name="__main__")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Codigo proprio: o app tambem registra erros que ele mesmo contorna, entao ver
        # um erro no texto nao basta para saber se ele caiu ou foi encerrado.
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(QUEDA)
