import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import acoes
import comandos

AGORA = datetime(2027, 1, 4, 14, 0)


class TestLembrete(unittest.TestCase):
    def test_entende(self):
        casos = {
            "Me lembra de beber água em 10 minutos.": ("beber água", 14, 10),
            "me lembra em meia hora de estudar": ("estudar", 14, 30),
            "Lembre-me de ligar pra mãe daqui a uma hora": ("ligar pra mãe", 15, 0),
            "me lembra de estudar às 15:30": ("estudar", 15, 30),
            "me lembra de estudar às 3 da tarde": ("estudar", 15, 0),
            "me lembra às 16 horas de treinar": ("treinar", 16, 0),
            "me lembra de jantar às 8 e 15 da noite": None,
            "timer de 5 minutos": ("o tempo acabou", 14, 5),
        }
        for frase, certo in casos.items():
            with self.subTest(frase):
                r = acoes.entender_lembrete(frase, AGORA)
                if certo is None:
                    self.assertIsNone(r)
                else:
                    self.assertEqual(r, (certo[0], AGORA.replace(hour=certo[1], minute=certo[2])))

    def test_hora_passada_fica_para_amanha(self):
        _, quando = acoes.entender_lembrete("me lembra de acordar às 7", AGORA)
        self.assertEqual(quando, datetime(2027, 1, 5, 7, 0))

    def test_ignora_o_resto(self):
        for frase in ("me lembra de estudar", "me lembra de ir a 2 lojas", "timer de zero minutos",
                      "me lembra de dormir às 99"):
            self.assertIsNone(acoes.entender_lembrete(frase, AGORA), frase)


class TestAcoes(unittest.TestCase):
    def setUp(self):
        self.dados = {"tarefas": []}
        self.abertos, self.hora = [], AGORA
        self.user32, self.kernel32 = mock.Mock(), mock.Mock()
        self.rodar = mock.Mock()
        for p in (
            mock.patch.object(comandos.jarvis, "carregar", lambda: self.dados),
            mock.patch.object(comandos.jarvis, "salvar", self.dados.update),
            mock.patch.object(acoes.sys, "platform", "win32"),
            mock.patch.object(acoes.ctypes, "windll", create=True,
                              new=mock.Mock(user32=self.user32, kernel32=self.kernel32)),
            mock.patch.object(acoes.subprocess, "run", self.rodar),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.c = self.criar()

    def criar(self):
        return comandos.Comandos({}, agora=lambda: self.hora, abrir=self.abertos.append)

    def test_desligar_so_com_sim(self):
        self.assertIn("Tem certeza", self.c.responder("Desliga o computador"))
        self.assertIn("cancelei", self.c.responder("Não."))
        self.c.responder("desligar o PC")
        self.c.responder("que horas são")  # outra frase cancela
        self.assertIsNone(self.c.responder("Sim"))
        self.rodar.assert_not_called()
        self.c.responder("reinicia o computador")
        self.assertIn("30 segundos", self.c.responder("Sim!"))
        self.assertEqual(self.rodar.call_args.args[0], ["shutdown", "/r", "/t", "30"])
        self.assertIn("continua ligado", self.c.responder("cancela"))
        self.assertEqual(self.rodar.call_args.args[0], ["shutdown", "/a"])

    def test_confirmacao_vence(self):
        self.c.acoes._relogio = lambda: 0
        self.c.responder("desliga o computador")
        self.c.acoes._relogio = lambda: 61
        self.assertIsNone(self.c.responder("sim"))
        self.rodar.assert_not_called()

    def test_volume_e_bloqueio(self):
        self.assertIn("mais alto", self.c.responder("Aumenta o volume"))
        self.assertEqual(self.user32.keybd_event.call_count, 10)
        self.assertIn("mais baixo", self.c.responder("abaixar o som"))
        self.assertIn("bloqueada", self.c.responder("bloqueia o computador"))
        self.user32.LockWorkStation.assert_called_once()

    def test_estado(self):
        e = {"memoria": 71, "disco": 40, "bateria": 55, "tomada": False}
        with mock.patch.object(acoes, "medir", return_value=e):
            self.assertIn("55 por cento, fora", self.c.responder("Como está o computador?"))

    def test_fora_do_windows(self):
        with mock.patch.object(acoes.sys, "platform", "linux"):
            for frase in ("aumenta o volume", "bloqueia a tela", "bateria"):
                self.assertIn("Windows", self.c.responder(frase))

    def test_pesquisa(self):
        self.c.responder("Pesquisa receita de bolo & café no Google")
        self.c.responder("toca lofi no YouTube")
        self.assertEqual(self.abertos, [
            "https://www.google.com/search?q=receita+de+bolo+cafe",
            "https://www.youtube.com/results?search_query=lofi",
        ])

    def test_lembrete_avisa_uma_vez_e_sobrevive_a_reinicio(self):
        self.assertIn("14:10", self.c.responder("Me lembra de beber água em 10 minutos"))
        self.assertIn("beber água", self.c.responder("meus lembretes"))
        self.assertIsNone(self.c.rotina_da_hora())
        self.c = self.criar()
        self.hora += timedelta(minutes=11)
        self.assertEqual(self.c.responder(self.c.rotina_da_hora()), "Lembrete: beber água.")
        self.assertIsNone(self.c.rotina_da_hora())
        self.assertEqual(self.dados["lembretes"], [])

    def test_perguntas_vao_para_a_ia(self):
        for frase in ("como funciona um computador", "o que é bateria de lítio", "sim"):
            self.assertIsNone(self.c.responder(frase), frase)


if __name__ == "__main__":
    unittest.main()
