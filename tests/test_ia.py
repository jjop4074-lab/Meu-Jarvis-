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


def fala(texto, motivo="end_turn"):
    return 200, {"stop_reason": motivo, "content": [{"type": "text", "text": texto}]}


PENSAMENTO = {"type": "thinking", "thinking": "", "signature": "abc"}


def usa(*comandos):
    return 200, {"stop_reason": "tool_use", "content": [PENSAMENTO] + [
        {"type": "tool_use", "id": f"t{i}", "name": "executar_comando", "input": {"comando": c}}
        for i, c in enumerate(comandos)
    ]}


class TestIA(unittest.TestCase):
    """Usa um servidor local no lugar da API do Claude."""

    def setUp(self):
        self.dados = {"tarefas": [], "metas": [], "memorias": ["gosto de cafe"], "modo": "normal"}
        self.respostas, self.pedidos = [], []
        teste = self

        class Falso(BaseHTTPRequestHandler):
            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                teste.pedidos.append((self.headers, corpo))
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
            mock.patch.object(ia, "URL", f"http://127.0.0.1:{servidor.server_port}"),
            mock.patch.object(ia, "ARQUIVO_CHAVE", Path("nao-existe")),
            mock.patch.object(jarvis, "salvar", lambda dados: None),
            mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "teste", "no_proxy": "127.0.0.1"}),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_conversa_com_historico(self):
        self.respostas = [fala("Paris."), fala("Uns 2 milhoes.")]
        historico = []
        self.assertEqual(jarvis.responder("capital da franca?", self.dados, historico), "Paris.")
        jarvis.responder("quantos habitantes?", self.dados, historico)
        cabecalhos, corpo = self.pedidos[1]
        self.assertEqual(cabecalhos["x-api-key"], "teste")
        self.assertEqual(cabecalhos["anthropic-version"], "2026-10-21")
        self.assertEqual([m["role"] for m in corpo["messages"]], ["user", "assistant", "user"])
        self.assertIn("gosto de cafe", corpo["system"])

    def test_ia_usa_comandos(self):
        self.respostas = [usa("adiciona tarefa: estudar redes", "lembra que sou do Rio"),
                          fala("Anotado.")]
        self.assertEqual(jarvis.responder("anota estudar redes", self.dados), "Anotado.")
        self.assertEqual(self.dados["tarefas"][0]["titulo"], "estudar redes")
        primeiro, segundo = (corpo for _, corpo in self.pedidos)
        self.assertEqual(primeiro["system"], segundo["system"])  # nao muda no meio
        self.assertEqual(segundo["messages"][1]["content"][0], PENSAMENTO)
        ids = [r["tool_use_id"] for r in segundo["messages"][2]["content"]]
        self.assertEqual(ids, ["t0", "t1"])

    def test_haiku_sem_reserva(self):
        self.respostas = [fala("a"), fala("b")]
        jarvis.responder("explica fisica", self.dados)
        with mock.patch.dict("os.environ", {"CLAUDE_MODELO": "claude-haiku-5-5"}):
            jarvis.responder("explica fisica", self.dados)
        self.assertEqual(self.pedidos[0][1]["fallbacks"], "default")
        self.assertNotIn("fallbacks", self.pedidos[1][1])

    def test_comandos_proibidos(self):
        for comando in ("senha", "sair", ""):
            self.assertEqual(jarvis.executar_para_ia(comando, self.dados), "Comando nao permitido.")

    def test_erros_viram_mensagem(self):
        for codigo, texto in ((401, "recusada"), (402, "pagamento"), (429, "Limite"), (404, "Modelo"), (529, "529"), (400, "400")):
            self.respostas = [(codigo, {})]
            self.assertIn(texto, jarvis.responder("explica fisica", self.dados))
        self.respostas = [(200, {"stop_reason": "refusal", "content": []})]
        self.assertIn("preferiu", jarvis.responder("explica fisica", self.dados))

    def test_comando_fixo_nao_usa_ia(self):
        jarvis.responder("tarefas", self.dados)
        self.assertIn("Ola", jarvis.responder("Oi!", self.dados))
        self.assertEqual(self.pedidos, [])

    def test_palavra_com_oi_vai_para_ia(self):
        self.respostas = [fala("Quatro.")]
        self.assertEqual(jarvis.responder("quanto e dois mais dois", self.dados), "Quatro.")

    def test_sem_chave(self):
        with mock.patch.object(ia, "ler_chave", return_value=""):
            self.assertIn("README", jarvis.responder("explica fisica", self.dados))
        self.assertEqual(self.pedidos, [])


if __name__ == "__main__":
    unittest.main()
