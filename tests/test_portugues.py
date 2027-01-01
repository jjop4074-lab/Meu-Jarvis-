import json
import sys
import tempfile
import unittest
from pathlib import Path

ARQUIVOS = Path(__file__).resolve().parent.parent / "instalador" / "arquivos"
sys.path.insert(0, str(ARQUIVOS))
import portugues  # noqa: E402

portugues._carregar()


class Fala(unittest.TestCase):
    def test_tira_marcacao_e_mantem_palavras(self):
        for entrada, saida in {
            "**Bom dia!": "Bom dia!", "Oi** tudo": "Oi tudo", "* item": "item", "***": "",
            "## Título": "Título", "1. **A**: b": "1. A: b", "`x`": "x", "2 * 3": "2 vezes 3",
            "[site](http://a.b)": "site", "meu_arquivo.txt": "meu_arquivo.txt",
            "bem-vindo - ok": "bem-vindo - ok", "Faz -5 graus": "Faz -5 graus",
        }.items():
            self.assertEqual(portugues.limpar_fala(entrada).strip(), saida, entrada)


class Tela(unittest.TestCase):
    def test_frases(self):
        for en, pt in {
            "LISTENING": "OUVINDO", "🎙  WAKE WORD: ON": "🎙  HEY JARVIS: LIG.",
            "3 ON": "3 LIGADAS", "Fri 01 Jan 2027": "sex 01 jan 2027",
            "ENGINE · LOCAL PIPELINE": "CÉREBRO · CONFIG. PRÓPRIA",
            "Call Ana on WhatsApp": "Ligar para Ana no WhatsApp", "texto livre": "texto livre",
        }.items():
            self.assertEqual(portugues.traduzir(en), pt)

    def test_dicionario_tem_os_mesmos_espacos_variaveis(self):
        for linha in (ARQUIVOS / "portugues.txt").read_text("utf-8").splitlines():
            if " => " in linha and not linha.startswith("# "):
                en, pt = linha.split(" => ", 1)
                self.assertTrue(en and pt and pt.count("{}") <= en.count("{}"), linha)


class Atualizacao(unittest.TestCase):
    def test_sem_chave_mantem_o_cerebro_configurado(self):
        import instalador
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "config" / "api_keys.json"
            self.assertFalse(instalador.tem_cerebro(Path(d)))
            arq.parent.mkdir()
            arq.write_text(json.dumps({"providers": {"mode": "pipeline", "pipeline": {"llm": "x"}}}))
            self.assertTrue(instalador.tem_cerebro(Path(d)))


if __name__ == "__main__":
    unittest.main()
