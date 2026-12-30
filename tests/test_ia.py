import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ia
import jarvis


def partes(*itens):
    return 200, {"candidates": [{"content": {"role": "model", "parts": list(itens)}}]}


def chamada(comando):
    return {"functionCall": {"id": "c1", "name": "executar_comando",
                             "args": {"comando": comando}}, "thoughtSignature": "abc"}


class TestIA(unittest.TestCase):
    """Usa um servidor local no lugar do Gemini."""

    def setUp(self):
        self.dados = {"tarefas": [], "metas": [], "memorias": ["gosto de cafe"], "modo": "normal"}
        self.respostas, self.pedidos = [], []
        teste = self

        class Falso(BaseHTTPRequestHandler):
            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                teste.pedidos.append((self.path, self.headers["x-goog-api-key"], corpo))
                codigo, saida = teste.respostas.pop(0)
                self.send_response(codigo)
                self.end_headers()
                self.wfile.write(json.dumps(saida).encode())

            def log_message(self, *args):
                pass

        servidor = HTTPServer(("127.0.0.1", 0), Falso)
        threading.Thread(target=servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        for p in (
            mock.patch.object(ia, "URL_BASE", f"http://127.0.0.1:{servidor.server_port}"),
            mock.patch.object(jarvis, "salvar", lambda dados: None),
            mock.patch.dict("os.environ", {"GEMINI_API_KEY": "teste", "no_proxy": "127.0.0.1"}),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_conversa_com_historico(self):
        self.respostas = [partes({"text": "Paris."}), partes({"text": "Uns 2 milhoes."})]
        historico = []
        self.assertEqual(jarvis.responder("capital da franca?", self.dados, historico), "Paris.")
        jarvis.responder("quantos habitantes?", self.dados, historico)
        caminho, chave, corpo = self.pedidos[1]
        self.assertEqual(caminho, "/models/gemini-flash-latest:generateContent")
        self.assertEqual(chave, "teste")
        self.assertEqual(len(corpo["contents"]), 3)
        self.assertIn("gosto de cafe", corpo["systemInstruction"]["parts"][0]["text"])

    def test_ia_cria_tarefa(self):
        self.respostas = [partes(chamada("adiciona tarefa: estudar redes")),
                          partes({"text": "Anotado."})]
        self.assertEqual(jarvis.responder("anota estudar redes", self.dados), "Anotado.")
        self.assertEqual(self.dados["tarefas"][0]["titulo"], "estudar redes")
        contents = self.pedidos[1][2]["contents"]
        self.assertEqual(contents[1]["parts"][0]["thoughtSignature"], "abc")
        self.assertEqual(contents[2]["parts"][0]["functionResponse"]["id"], "c1")

    def test_comandos_proibidos(self):
        for comando in ("senha", "sair", ""):
            self.assertEqual(jarvis.executar_para_ia(comando, self.dados), "Comando nao permitido.")

    def test_erros_viram_mensagem(self):
        for codigo, texto in ((403, "recusada"), (429, "Limite"), (404, "Modelo"), (500, "500")):
            self.respostas = [(codigo, {})]
            self.assertIn(texto, jarvis.responder("explica fisica", self.dados))
        self.respostas = [(200, {"promptFeedback": {"blockReason": "SAFETY"}})]
        self.assertIn("nao devolveu", jarvis.responder("explica fisica", self.dados))

    def test_comando_fixo_nao_usa_ia(self):
        jarvis.responder("tarefas", self.dados)
        self.assertIn("Ola", jarvis.responder("Oi!", self.dados))
        self.assertEqual(self.pedidos, [])

    def test_palavra_com_oi_vai_para_ia(self):
        self.respostas = [partes({"text": "Quatro."})]
        self.assertEqual(jarvis.responder("quanto e dois mais dois", self.dados), "Quatro.")

    def test_sem_chave(self):
        with mock.patch.object(ia, "ler_chave", return_value=""):
            self.assertIn("README", jarvis.responder("explica fisica", self.dados))
        self.assertEqual(self.pedidos, [])


if __name__ == "__main__":
    unittest.main()
