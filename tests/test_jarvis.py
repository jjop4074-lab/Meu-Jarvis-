import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import jarvis


class TestJarvis(unittest.TestCase):
    def setUp(self):
        self.dados = {"tarefas": [], "metas": [], "memorias": [], "modo": "normal"}
        jarvis.salvar = lambda dados: None  # nao grava em disco no teste

    def test_sub_rede(self):
        self.assertIn("192.168.0.0/24", jarvis.sub_rede("192.168.0.22"))

    def test_cesar(self):
        self.assertEqual(jarvis.cesar("ataque"), "dwdtxh")

    def test_senha(self):
        self.assertEqual(len(jarvis.senha_forte(20)), 20)

    def test_tarefa(self):
        jarvis.responder("adiciona tarefa: estudar Python", self.dados)
        self.assertEqual(self.dados["tarefas"][0]["titulo"], "estudar Python")
        self.assertIn("estudar Python", jarvis.responder("tarefas", self.dados))

    def test_meta(self):
        jarvis.responder("meta 500 primeiros reais", self.dados)
        self.assertIn("R$ 500.00", jarvis.responder("metas", self.dados))


if __name__ == "__main__":
    unittest.main()
