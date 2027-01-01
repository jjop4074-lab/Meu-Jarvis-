import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "instalador" / "arquivos"))
import reparar


class TestReparar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name) / "app"
        reparar.CASA = Path(tmp.name) / "casa"
        for rel, texto in {"main.py": "x = 1\n", "core/a.py": "y = 2\n",
                           "requirements.txt": ""}.items():
            (self.app / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.app / rel).write_text(texto)
        for args in (["init", "-q"], ["add", "."],
                     ["-c", "user.name=t", "-c", "user.email=t@t", "-c",
                      "commit.gpgsign=false", "commit", "-qm", "t"]):
            subprocess.run(["git", "-C", str(self.app), *args], check=True)
        for nome in ("ver_ambiente", "ver_pacotes"):
            p = mock.patch.object(reparar, nome, return_value=[])
            p.start()
            self.addCleanup(p.stop)

    def test_restaura_apagado_vazio_e_com_erro(self):
        (self.app / "core/a.py").unlink()
        (self.app / "main.py").write_text("def (:\n")
        feitos, restam = reparar.consertar(self.app)
        self.assertEqual((len(feitos), restam), (2, []))
        self.assertEqual((self.app / "main.py").read_text(), "x = 1\n")
        self.assertEqual((self.app / "core/a.py").read_text(), "y = 2\n")
        guardados = list((reparar.CASA / "quarentena").rglob("main.py"))
        self.assertEqual(guardados[0].read_text(), "def (:\n")
        (self.app / "main.py").write_text("")
        self.assertEqual(reparar.consertar(self.app)[1], [])

    def test_alteracao_que_funciona_fica(self):
        (self.app / "main.py").write_text("x = 99\n")
        self.assertEqual(reparar.consertar(self.app), ([], []))
        self.assertEqual((self.app / "main.py").read_text(), "x = 99\n")

    def test_culpado_da_queda_e_restaurado(self):
        (self.app / "core/a.py").write_text("y = 1/0\n")
        erro = f'Traceback\n  File "{self.app / "core" / "a.py"}", line 1, in <module>\n'
        culpado = reparar.achar_culpado(self.app, erro)
        self.assertEqual(culpado, "core/a.py")
        reparar.consertar(self.app, culpado=culpado)
        self.assertEqual((self.app / "core/a.py").read_text(), "y = 2\n")

    def test_configuracao_corrompida_volta_da_copia(self):
        arq = self.app / "config" / "api_keys.json"
        arq.parent.mkdir()
        arq.write_text(json.dumps({"voz": "pt"}))
        reparar.copiar_dados(self.app)
        arq.write_text('{"voz": ')
        self.assertEqual(reparar.consertar(self.app)[1], [])
        self.assertEqual(json.loads(arq.read_text()), {"voz": "pt"})

    def test_conserto_que_falha_nao_e_dado_como_feito(self):
        (self.app / "core/a.py").unlink()
        with mock.patch.object(reparar, "restaurar", side_effect=RuntimeError("x")):
            feitos, restam = reparar.consertar(self.app)
        self.assertEqual((feitos, len(restam)), ([], 1))

    def test_para_depois_de_tres_quedas(self):
        with mock.patch.object(reparar, "abrir_app", return_value=(3, "Traceback\nE: x")) as m, \
                mock.patch.object(reparar, "avisar") as aviso, \
                mock.patch.object(reparar.time, "sleep"):
            self.assertEqual(reparar.vigiar(self.app), 1)
        self.assertEqual(m.call_count, 3)
        aviso.assert_called_once()

    def test_encerrado_a_forca_nao_reabre_mesmo_com_erro_antigo(self):
        with mock.patch.object(reparar, "abrir_app", return_value=(1, "Traceback\nE: x")) as m:
            self.assertEqual(reparar.vigiar(self.app), 0)
        m.assert_called_once()

    def test_segunda_abertura_so_mostra_a_janela(self):
        trava = reparar.travar("vigia.trava")
        self.addCleanup(trava.close)
        with mock.patch.object(reparar, "abrir_app") as m:
            self.assertEqual(reparar.vigiar(self.app), 0)
        m.assert_not_called()
        self.assertTrue((reparar.CASA / "mostrar").exists())


if __name__ == "__main__":
    unittest.main()
