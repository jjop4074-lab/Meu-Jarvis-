import io
import sys
import types
import unittest
import wave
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


def wav(amostras):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes((amostras * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


FALA = wav(0.2 * np.sin(np.arange(TAXA) * 0.1))
SILENCIO = wav(np.zeros(TAXA))
SAIR = object()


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
        self.esperar = mock.Mock()
        for p in (
            mock.patch.dict(sys.modules, modulos),
            mock.patch.object(palmas, "esperar_palmas", self.esperar),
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
        self.entrada = palmas.EntradaPorPalmas(palmas.Ajustes())

    def ouvir(self):
        return self.entrada(mock.Mock(), self.sessao)

    def test_acorda_uma_vez_e_continua_a_conversa(self):
        self.gravacoes = [FALA, FALA]
        self.textos = [" Que horas sao? ", "E amanha?"]
        self.assertEqual(self.ouvir(), "Que horas sao?")
        self.assertEqual(self.ouvir(), "E amanha?")
        self.assertEqual(self.esperar.call_count, 1)
        self.assertEqual(self.stt.transcribe.call_args.kwargs["language"], "pt")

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

    def test_conversar_troca_a_entrada_do_openjarvis(self):
        self.chat_cmd.read_voice_input = original = object()
        self.chat_cmd.chat = mock.Mock()
        self.assertEqual(palmas.conversar(palmas.Ajustes()), 0)
        self.assertIsNot(self.chat_cmd.read_voice_input, original)
        self.assertIn("--voice", self.chat_cmd.chat.main.call_args.kwargs["args"])


if __name__ == "__main__":
    unittest.main()
