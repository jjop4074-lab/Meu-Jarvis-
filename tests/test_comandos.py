import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import comandos

GEO = {"results": [{"name": "Recife", "latitude": -8.05, "longitude": -34.88}]}
PREVISAO = {
    "current": {"temperature_2m": 28.4, "weather_code": 61},
    "daily": {
        "temperature_2m_max": [30.6],
        "temperature_2m_min": [23.1],
        "precipitation_probability_max": [80],
    },
}
RSS = b"""<?xml version="1.0"?><rss><channel><title>Jornal</title>
<item><title> Primeira
 not\xc3\xadcia. </title></item><item><title>Segunda</title></item>
<item><title>Terceira</title></item><item><title>Quarta</title></item></channel></rss>"""


def baixar_falso(url):
    if "geocoding" in url:
        return json.dumps(GEO).encode()
    if "forecast" in url:
        return json.dumps(PREVISAO).encode()
    return RSS


class TestComandos(unittest.TestCase):
    def setUp(self):
        self.dados = {"tarefas": [], "metas": [], "memorias": [], "modo": "normal"}
        self.abertos = []
        for nome, valor in (("carregar", lambda: self.dados), ("salvar", lambda d: None)):
            p = mock.patch.object(comandos.jarvis, nome, valor)
            p.start()
            self.addCleanup(p.stop)
        self.c = self.criar()

    def criar(self, baixar=baixar_falso, **extra):
        config = {
            "cidade": "Recife",
            "noticias": "https://exemplo.com/rss",
            "programas": {"Spotify": "spotify:"},
            "rotinas": {
                "Bom dia": {"passos": ["falar: Bom dia!", "horas", "abrir spotify", "voar"]}
            },
        } | extra
        return comandos.Comandos(
            config, agora=lambda: datetime(2027, 1, 4, 7, 5), baixar=baixar,
            abrir=self.abertos.append,
        )

    def test_hora_e_data(self):
        for frase in ("Que horas são?", "Por favor, que horas são agora?", "horas"):
            self.assertEqual(self.c.responder(frase), "São 7 horas e 5 minutos.")
        self.assertEqual(
            self.c.responder("Que dia é hoje?"), "Hoje é segunda-feira, 4 de janeiro."
        )

    def test_abre_so_o_que_esta_na_lista(self):
        self.assertEqual(self.c.responder("Abre o Spotify."), "Abrindo spotify.")
        self.assertIn("não está", self.c.responder("abrir calculadora"))
        self.assertEqual(self.abertos, ["spotify:"])

    def test_clima(self):
        self.assertEqual(
            self.c.responder("Como está o tempo hoje?"),
            "Em Recife faz 28 graus, com chuva. Hoje a mínima é 23 e a máxima, 31. "
            "A chance de chuva é de 80 por cento.",
        )
        self.assertIn("cidade", self.criar(cidade="").responder("clima"))

    def test_noticias(self):
        self.assertEqual(
            self.c.responder("Quais são as notícias de hoje?"),
            "As notícias: Primeira notícia. Segunda. Terceira.",
        )

    def test_sem_internet_ou_resposta_estranha(self):
        falhas = (mock.Mock(side_effect=OSError), lambda u: b"<html>", lambda u: b"[]")
        for baixar in falhas:
            c = self.criar(baixar=baixar)
            self.assertIn("Não consegui", c.responder("clima"))
            self.assertIn("Não", c.responder("notícias"))

    def test_rotina(self):
        esperado = "Bom dia! São 7 horas e 5 minutos. Abrindo spotify. Não conheço o passo voar."
        self.assertEqual(self.c.responder("Bom dia!"), esperado)
        self.assertEqual(self.c.responder("Ativar rotina bom dia"), esperado)

    def test_tarefas(self):
        self.c.responder("Adiciona uma tarefa: estudar Python.")
        self.c.responder("anota a tarefa comprar pão")
        self.assertEqual(
            self.c.responder("Minhas tarefas"), "Suas tarefas: 1, estudar Python; 2, comprar pão."
        )
        self.assertIn("concluída", self.c.responder("concluir tarefa um"))
        self.assertEqual(self.c.responder("tarefas"), "Suas tarefas: 2, comprar pão.")
        self.assertIn("Não achei", self.c.responder("concluir tarefa 9"))

    def test_o_resto_vai_para_o_modelo(self):
        for frase in ("O que é uma sub-rede?", "Me explica as horas extras", "Quanto tempo dura um filme",
                      "me ajuda com a tarefa de matemática", "boa sorte", ""):
            self.assertIsNone(self.c.responder(frase), frase)

    def test_rotinas_json_do_projeto(self):
        config = json.loads(comandos.CONFIG.read_text(encoding="utf-8"))
        c = self.criar(**config)
        for nome in config["rotinas"]:
            self.assertNotIn("Não conheço", c.responder(nome))


if __name__ == "__main__":
    unittest.main()
