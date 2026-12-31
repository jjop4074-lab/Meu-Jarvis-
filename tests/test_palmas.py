import sys
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest("palmas.py usa o numpy, que vem com o OpenJarvis")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import palmas

TAXA = palmas.TAXA


def palma(volume=0.3, eco_s=0.05, semente=1):
    t = np.arange(int(0.25 * TAXA)) / TAXA
    ruido = np.random.default_rng(semente).normal(0, 1, len(t))
    return volume * ruido * np.exp(-t / eco_s)


def batida_grave(volume=0.5):
    t = np.arange(int(0.25 * TAXA)) / TAXA
    return volume * np.sin(2 * np.pi * 150 * t) * np.exp(-t / 0.04)


def cena(sons, total_s=4.0, fundo=0.002):
    x = np.random.default_rng(0).normal(0, fundo, int(total_s * TAXA))
    for inicio_s, som in sons:
        i = int(inicio_s * TAXA)
        x[i : i + len(som)] += som
    return np.clip(x, -1, 1)


def acordou(x):
    d = palmas.DetectorPalmas()
    n = palmas.BLOCO
    return sum(d.processar(x[i : i + n]) for i in range(0, len(x) - n + 1, n))


class TestDetector(unittest.TestCase):
    def test_duas_palmas(self):
        for intervalo in (0.25, 0.4, 0.7):
            with self.subTest(intervalo=intervalo):
                self.assertEqual(
                    acordou(cena([(1, palma()), (1 + intervalo, palma(semente=2))])), 1
                )

    def test_duas_palmas_com_ruido_de_fundo(self):
        x = cena([(1, palma()), (1.4, palma(semente=2))], fundo=0.015)
        self.assertEqual(acordou(x), 1)

    def test_nao_acorda(self):
        casos = {
            "silencio": [],
            "uma palma": [(1, palma())],
            "tres palmas": [(1, palma()), (1.4, palma()), (1.8, palma())],
            "aplauso": [(1 + 0.3 * i, palma(semente=i)) for i in range(8)],
            "muito espacadas": [(1, palma()), (2.5, palma())],
            "batidas graves": [(1, batida_grave()), (1.4, batida_grave())],
            "longe, baixinho": [(1, palma(0.03)), (1.4, palma(0.03))],
        }
        for nome, sons in casos.items():
            with self.subTest(nome):
                self.assertEqual(acordou(cena(sons)), 0)

    def test_chiado_continuo_nao_acorda(self):
        self.assertEqual(acordou(cena([], fundo=0.2)), 0)


TOM = 0.2 * np.sin(np.arange(TAXA) * 0.1)
FALA = palmas.em_wav(TOM)
SILENCIO = palmas.em_wav(np.zeros(TAXA))
SAIR = object()


class TestSeparadorDeFala(unittest.TestCase):
    def frases(self, x):
        s, n = palmas.SeparadorDeFala(), palmas.BLOCO
        saidas = (s.processar(x[i : i + n]) for i in range(0, len(x) - n + 1, n))
        return [f for f in saidas if f is not None]

    def test_frase_curta_sai_inteira(self):
        frases = self.frases(cena([(1, TOM)]))
        self.assertEqual(len(frases), 1)
        self.assertGreaterEqual(len(frases[0]), len(TOM))

    def test_barulho_curto_e_som_continuo_nao_saem(self):
        self.assertEqual(self.frases(cena([(1, palma())])), [])
        self.assertEqual(self.frases(cena([(1, np.tile(TOM, 15))], total_s=20)), [])

    def test_volta_a_ouvir_depois_de_um_ruido_que_ficou(self):
        ventilador = cena([(20, TOM)], total_s=24)
        ventilador[TAXA:] += np.random.default_rng(3).normal(0, 0.03, len(ventilador) - TAXA)
        self.assertEqual(len(self.frases(ventilador)), 1)


class TestNome(unittest.TestCase):
    def test_pedido_apos_nome(self):
        for texto, esperado in {
            "Jarvis": "",
            "Ei, Jarvis!": "",
            "Jarvis, abre o Spotify.": "abre o Spotify.",
            "Oi Járvis, que horas são?": "que horas são?",
            "Bom dia, Jarvis.": "Bom dia",
            "Vi o filme do Jarvis ontem": None,
            "Que horas são?": None,
            "": None,
        }.items():
            with self.subTest(texto):
                self.assertEqual(palmas.pedido_apos_nome(texto), esperado)


class TestConversa(unittest.TestCase):
    def setUp(self):
        self.gravacoes = []
        voz = types.SimpleNamespace(
            record_until_silence=lambda: self.gravacoes.pop(0), _SILENCE_THRESHOLD=500
        )
        self.chat_cmd = types.ModuleType("openjarvis.cli.chat_cmd")
        modulos = {
            "openjarvis": types.ModuleType("openjarvis"),
            "openjarvis.cli": types.ModuleType("openjarvis.cli"),
            "openjarvis.cli.chat_cmd": self.chat_cmd,
            "openjarvis.cli._voice_chat": types.SimpleNamespace(VOICE_EXIT=SAIR),
            "openjarvis.speech": types.SimpleNamespace(voice_io=voz),
        }
        self.bips = []
        self.esperar = mock.Mock(return_value="")
        for p in (
            mock.patch.dict(sys.modules, modulos),
            mock.patch.object(palmas, "esperar_chamado", self.esperar),
            mock.patch.object(palmas, "bip", lambda agudo=True: self.bips.append(agudo)),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.textos = []
        self.stt = mock.Mock()
        self.stt.transcribe.side_effect = lambda *a, **k: types.SimpleNamespace(
            text=self.textos.pop(0)
        )
        self.sessao = types.SimpleNamespace(
            get_stt_backend=lambda: self.stt, get_stt_language=lambda: None
        )
        self.falar, self.barra = mock.Mock(), mock.Mock()
        comandos = palmas.Comandos({"rotinas": {"bom dia": {"passos": ["falar: Oi!"]}}})
        self.conversa = palmas.Conversa(
            palmas.Ajustes(), comandos, self.falar, barra=self.barra
        )

    def ouvir(self):
        return self.conversa.ler(mock.Mock(), self.sessao)

    def estados(self):
        return [c.args[0] for c in self.barra.mostrar.call_args_list]

    def test_acorda_uma_vez_e_continua_a_conversa(self):
        self.gravacoes = [FALA, FALA]
        self.textos = [" Conta uma piada ", "Jarvis, conta outra"]
        self.assertEqual(self.ouvir(), "Conta uma piada")
        self.conversa.falar("Era uma vez", None, self.sessao)
        self.assertEqual(self.estados(), ["dormindo", "ouvindo", "pensando", "falando"])
        self.assertEqual(self.ouvir(), "conta outra")
        self.assertEqual(self.esperar.call_count, 1)
        self.assertEqual(self.stt.transcribe.call_args.kwargs["language"], "pt")

    def test_pedido_junto_do_nome_nao_grava_de_novo(self):
        self.esperar.return_value = "conta uma piada"
        self.assertEqual(self.ouvir(), "conta uma piada")
        self.assertEqual(self.bips, [])

    def test_rotina_responde_sem_o_modelo(self):
        self.esperar.side_effect = ["Bom dia", "conta uma piada"]
        self.gravacoes = [SILENCIO]
        self.assertEqual(self.ouvir(), "conta uma piada")
        self.assertEqual(self.falar.call_args.args[0], "Oi!")

    def test_chave_em_arquivo_liga_o_claude(self):
        self.esperar.side_effect = ["conta uma piada", KeyboardInterrupt]
        self.gravacoes = [SILENCIO]
        arquivo = mock.Mock(**{"exists.return_value": True, "read_text.return_value": "k"})
        with mock.patch.object(palmas.ia, "ARQUIVO_CHAVE", arquivo), \
                mock.patch.object(palmas.ia, "perguntar", return_value="Era uma vez") as p:
            self.assertIs(self.ouvir(), SAIR)
        self.assertEqual((p.call_args.args[0], p.call_args.args[-1]), ("conta uma piada", "k"))
        self.assertEqual(self.falar.call_args.args[0], "Era uma vez")

    def test_silencio_faz_dormir_sem_transcrever(self):
        self.gravacoes = [SILENCIO, FALA]
        self.textos = ["oi"]
        self.assertEqual(self.ouvir(), "oi")
        self.assertEqual(self.esperar.call_count, 2)
        self.assertEqual(self.stt.transcribe.call_count, 1)
        self.assertEqual(self.bips, [True, False, True])

    def test_tchau_faz_dormir(self):
        self.gravacoes = [FALA, FALA]
        self.textos = ["Até logo!", "voltei"]
        self.assertEqual(self.ouvir(), "voltei")
        self.assertEqual(self.esperar.call_count, 2)

    def test_ctrl_c_e_erro_de_microfone_encerram(self):
        for erro in (KeyboardInterrupt, OSError("sem microfone")):
            self.esperar.side_effect = erro
            self.assertIs(self.ouvir(), SAIR)

    def test_conversar_troca_entrada_e_fala_do_openjarvis(self):
        entrada, fala = object(), object()
        self.chat_cmd.read_voice_input, self.chat_cmd.speak = entrada, fala
        self.chat_cmd.chat = mock.Mock()
        self.assertEqual(palmas.conversar(palmas.Ajustes(), com_barra=False), 0)
        self.assertIsNot(self.chat_cmd.read_voice_input, entrada)
        self.assertIsNot(self.chat_cmd.speak, fala)
        self.assertIn("--voice", self.chat_cmd.chat.main.call_args.kwargs["args"])


class TestEsperarChamado(unittest.TestCase):
    def esperar(self, x, texto="", comandos=None, pelo_nome=True):
        n = palmas.BLOCO
        blocos = (x[i : i + n] for i in range(0, len(x) - n + 1, n))
        stt = mock.Mock(supports_hotwords=True)
        stt.transcribe.return_value.text = texto
        sessao = types.SimpleNamespace(
            get_stt_backend=lambda: stt, get_stt_language=lambda: "pt"
        )
        with mock.patch.object(palmas, "blocos_microfone", lambda: blocos):
            return palmas.esperar_chamado(
                palmas.Ajustes(), sessao, comandos or palmas.Comandos({}), pelo_nome
            )

    def test_palmas_e_nome(self):
        self.assertEqual(self.esperar(cena([(1, palma()), (1.4, palma(semente=2))])), "")
        fala = cena([(1, TOM)])
        self.assertEqual(self.esperar(fala, "Jarvis, abre o Spotify"), "abre o Spotify")
        with self.assertRaises(RuntimeError):  # ninguem chamou ate o som acabar
            self.esperar(fala, "conversa qualquer")
        with self.assertRaises(RuntimeError):
            self.esperar(fala, "Jarvis", pelo_nome=False)

    def test_rotina_com_horario(self):
        comandos = palmas.Comandos(
            {"rotinas": {"bom dia": {"horario": "07:30", "passos": []}}},
            agora=lambda: datetime(2027, 1, 4, 7, 30),
        )
        self.assertEqual(self.esperar(cena([]), comandos=comandos), "bom dia")
        self.assertIsNone(comandos.rotina_da_hora())  # so uma vez por dia


if __name__ == "__main__":
    unittest.main()
