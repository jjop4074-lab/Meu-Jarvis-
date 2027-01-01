import io
import json
import os
import sys
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cerebro
import jarvis
import testar_cerebro
from cerebro import FORTE, RAPIDO

CHAVE = "nvapi-segredo-de-teste"


class Servidor(BaseHTTPRequestHandler):
    """NVIDIA de mentira: devolve o proximo item do roteiro de cada modelo."""
    roteiro: dict = {}
    pedidos: list = []

    def log_message(self, *a): pass

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.pedidos.append(corpo)
        fila = self.roteiro.get(corpo["model"], [])
        item = fila.pop(0) if fila else "ok"
        if isinstance(item, float):
            time.sleep(item)
            item = "atrasado"
        codigo = item if isinstance(item, int) else 200
        dados = json.dumps({"choices": [{"message": {"content": str(item)}}]}).encode()
        try:
            self.send_response(codigo)
            if codigo == 429:
                self.send_header("Retry-After", "0")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)
        except OSError:
            pass


class TestCerebro(unittest.TestCase):
    def setUp(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        for p in (mock.patch.object(cerebro, "URL", f"http://127.0.0.1:{srv.server_port}"),
                  mock.patch.dict(os.environ, {"NVIDIA_API_KEY": CHAVE,
                                               "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})):
            p.start()
            self.addCleanup(p.stop)
        Servidor.pedidos = []
        self.avisos = []
        self.c = cerebro.Cerebro(self.avisos.append)

    def conversar(self, texto, **roteiro):
        Servidor.roteiro = {RAPIDO: roteiro.get("rapido", []), FORTE: roteiro.get("forte", [])}
        return self.c.conversar(texto)

    def modelos(self):
        return [p["model"] for p in Servidor.pedidos]

    def test_classificacao(self):
        for t in ("bom dia", "abre o programa de musica", "me conta uma piada"):
            self.assertEqual(cerebro.classificar(t), RAPIDO, t)
        for t in ("escreve um código", "Explica detalhado o sol", "planeja minha semana",
                  "analisa isso", "x" * 400):
            self.assertEqual(cerebro.classificar(t), FORTE, t)

    def test_forte_lento_cai_para_o_rapido(self):
        with mock.patch.dict(cerebro.PRAZO, {FORTE: 0.3}):
            self.assertEqual(self.conversar("planeja algo", forte=[1.0], rapido=["oi"]), "oi")
        self.assertEqual(len(self.avisos), 1)

    def test_forte_com_erro_cai_para_o_rapido(self):
        self.assertEqual(self.conversar("planeja algo", forte=[500], rapido=["oi"]), "oi")
        self.assertEqual(self.modelos(), [FORTE, RAPIDO])

    def test_rapido_repete_uma_vez_e_depois_usa_o_forte(self):
        self.assertEqual(self.conversar("bom dia", rapido=[500, "oi"]), "oi")
        self.assertEqual(self.modelos(), [RAPIDO, RAPIDO])
        Servidor.pedidos.clear()
        self.assertEqual(self.conversar("bom dia", rapido=[500, 500], forte=["forte"]), "forte")
        self.assertEqual(self.modelos(), [RAPIDO, RAPIDO, FORTE])

    def test_rapido_que_nao_sabe_chama_o_forte(self):
        self.assertEqual(self.conversar("quem foi?", rapido=["Não sei."], forte=["Foi ele."]),
                         "Foi ele.")

    def test_tudo_fora_do_ar_nao_entra_em_laco(self):
        self.assertIn("Nao consegui", self.conversar("bom dia", rapido=[500] * 9, forte=[500] * 9))
        self.assertEqual(len(Servidor.pedidos), 3)
        self.assertEqual(self.c.historico, [])

    def test_historico_e_compartilhado(self):
        self.conversar("meu time e azul", rapido=["certo"])
        self.conversar("planeja com isso", forte=["feito"])
        textos = [m["content"] for m in Servidor.pedidos[-1]["messages"]]
        self.assertEqual(Servidor.pedidos[-1]["model"], FORTE)
        self.assertEqual(textos[1:3], ["meu time e azul", "certo"])

    def test_limite_por_minuto(self):
        self.c._horarios.extend([time.monotonic()] * 40)
        with mock.patch.object(cerebro.time, "sleep") as dormir:
            self.conversar("bom dia")
        self.assertEqual(self.avisos, ["So um segundo."])
        self.assertGreater(dormir.call_args[0][0], 55)

    def test_429_espera_e_tenta_de_novo(self):
        self.assertEqual(self.conversar("bom dia", rapido=[429, "oi"]), "oi")
        self.assertEqual(self.avisos, ["So um segundo."])

    def test_chave_recusada_para_na_hora_e_nao_aparece(self):
        r = self.conversar("bom dia", rapido=[401])
        self.assertIn("recusou", r)
        self.assertNotIn(CHAVE, r)
        self.assertEqual(len(Servidor.pedidos), 1)

    def test_raciocinio_e_removido(self):
        self.assertEqual(self.conversar("bom dia", rapido=["<think>hmm</think>\nOi!"]), "Oi!")

    def test_script_de_teste_nao_mostra_a_chave(self):
        Servidor.roteiro = {}
        tela = io.StringIO()
        with redirect_stdout(tela):
            self.assertEqual(testar_cerebro.main(), 0)
        self.assertNotIn(CHAVE, tela.getvalue())
        self.assertEqual(self.modelos(), [RAPIDO, FORTE])

    def test_jarvis_usa_cerebro_so_no_que_nao_e_comando(self):
        dados = {"tarefas": [], "metas": [], "memorias": [], "modo": "normal"}
        Servidor.roteiro = {RAPIDO: ["resposta"]}
        self.assertIn("Agora sao", jarvis.responder("que horas sao", dados))
        self.assertIn("Ola, Joao", jarvis.responder("oi", dados))
        self.assertEqual(Servidor.pedidos, [])
        self.assertEqual(jarvis.responder("o que faco depois da escola", dados), "resposta")
        with mock.patch.dict(os.environ, {"NVIDIA_API_KEY": ""}):
            self.assertIn("Ainda nao sei", jarvis.responder("blabla", dados))


if __name__ == "__main__":
    unittest.main()
