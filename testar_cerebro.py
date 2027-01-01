"""Confere se os dois modelos respondem. Nao mostra a chave.

    py testar_cerebro.py
"""
import time

import cerebro


def main() -> int:
    if not cerebro.disponivel():
        print("NVIDIA_API_KEY nao encontrada. Crie a variavel e abra um Prompt NOVO.")
        return 1
    print("Chave encontrada (nao vou mostrar).")
    falhas = 0
    pergunta = [{"role": "user", "content": "Responda em uma frase curta: voce esta online?"}]
    for nome, modelo in (("Rapido", cerebro.RAPIDO), ("Forte", cerebro.FORTE)):
        inicio = time.monotonic()
        try:
            texto = cerebro.chamar(modelo, pergunta, pensar=modelo == cerebro.FORTE)
            if not texto:
                raise cerebro.ErroCerebro("resposta vazia")
            print(f"[OK]    {nome} ({time.monotonic() - inicio:.1f}s): {texto[:150]}")
        except cerebro.ErroCerebro as e:
            falhas += 1
            print(f"[FALHA] {nome} ({modelo}): {e}")
    print("Tudo certo!" if not falhas else "Algum modelo falhou. Veja acima.")
    return int(bool(falhas))


if __name__ == "__main__":
    raise SystemExit(main())
