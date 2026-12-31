import io
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import barra


class TestBarra(unittest.TestCase):
    def rodar(self, *estados):
        """Roda a janela com um tkinter simulado, que so conhece os metodos listados."""
        raiz = mock.Mock(spec=["withdraw", "overrideredirect", "attributes", "configure",
                               "geometry", "winfo_screenwidth", "deiconify", "lift",
                               "after", "destroy", "mainloop"])
        raiz.winfo_screenwidth.return_value = 1920
        rotulos = [mock.Mock(spec=["pack", "config"]) for _ in range(3)]
        tk = mock.Mock(Tk=lambda: raiz, Label=mock.Mock(side_effect=rotulos))

        def laco():
            for _ in range(50):
                if raiz.destroy.called:
                    return
                time.sleep(0.01)
                raiz.after.call_args.args[1]()

        raiz.mainloop.side_effect = laco
        entrada = io.StringIO("".join(json.dumps(e) + "\n" for e in estados))
        with mock.patch.dict(sys.modules, tkinter=tk), mock.patch.object(sys, "stdin", entrada):
            barra.janela()
        return raiz, rotulos

    def test_aparece_ao_acordar_some_ao_dormir_e_fecha_no_fim(self):
        raiz, (_, titulo, fala) = self.rodar(
            ["dormindo", ""], ["ouvindo", "pode falar..."], ["falando", "x" * 200], ["dormindo", ""]
        )
        self.assertEqual(raiz.deiconify.call_count, 2)
        self.assertEqual([c.kwargs["text"] for c in titulo.config.call_args_list],
                         ["Ouvindo", "Jarvis"])
        self.assertEqual(len(fala.config.call_args.kwargs["text"]), barra.LIMITE)
        self.assertEqual(raiz.withdraw.call_count, 3)  # ao abrir e nas duas vezes que dorme
        raiz.destroy.assert_called_once()

    def test_janela_que_nao_abre_nao_derruba_a_voz(self):
        with mock.patch.object(barra, "__file__", "nao_existe.py"):
            b = barra.Barra()
        b._janela.wait(timeout=10)
        for _ in range(3):
            b.mostrar("ouvindo", "olá")
        b.fechar()


if __name__ == "__main__":
    unittest.main()
