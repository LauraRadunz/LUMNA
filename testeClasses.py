"""
Teste simples do YAMNet: imprime as classes originais e a porcentagem.
Sem categorias, sem limiares, sem Telegram.

Uso:
 python teste_classes.py                 -> escuta o microfone em loop (Ctrl+C para parar)
  python teste_classes.py audio.wav       -> analisa um arquivo, bloco a bloco
  python teste_classes.py --top 20        -> mostra 20 classes em vez de 10
"""
import argparse
import csv
import math

import numpy as np
import tensorflow_hub as hub

TAXA = 16000
DURACAO = 1.5
TAM_BLOCO = int(TAXA * DURACAO)


def imprimir(modelo, nomes, audio, top):
    pontuacoes, _, _ = modelo(audio)
    probs = np.mean(pontuacoes.numpy(), axis=0) * 100  # mesma média do sistema real
    pico = np.abs(audio).max()
    clip = int(np.sum(np.abs(audio) >= 0.99))
    print(f"pico={pico:.2f} clipping={clip}")
    for i in np.argsort(probs)[::-1][:top]:
        print(f"  {probs[i]:5.1f}%  {nomes[i]}")
    print("-" * 50)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arquivo", nargs="?", help="áudio opcional; sem ele, usa o microfone")
    ap.add_argument("--top", type=int, default=10)
    args = ap.parse_args()

    print("Carregando YAMNet...")
    modelo = hub.load("https://www.kaggle.com/models/google/yamnet/TensorFlow2/yamnet/1")    
    with open(modelo.class_map_path().numpy(), "r") as f:
        leitor = csv.reader(f)
        next(leitor)
        nomes = [linha[2] for linha in leitor]

    if args.arquivo:
        import scipy.signal
        import soundfile as sf

        audio, taxa = sf.read(args.arquivo, dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if taxa != TAXA:
            g = math.gcd(int(taxa), TAXA)
            audio = scipy.signal.resample_poly(audio, TAXA // g, int(taxa) // g).astype(np.float32)

        for n, ini in enumerate(range(0, len(audio), TAM_BLOCO), start=1):
            bloco = audio[ini:ini + TAM_BLOCO]
            if len(bloco) < TAXA:  # sobra menor que 1 s é descartada
                break
            if len(bloco) < TAM_BLOCO:
                bloco = np.pad(bloco, (0, TAM_BLOCO - len(bloco)))
            print(f"[bloco {n}]")
            imprimir(modelo, nomes, bloco.astype(np.float32), args.top)
    else:
        import sounddevice as sd

        print("Escutando... (Ctrl+C para parar)\n")
        try:
            while True:
                rec = sd.rec(TAM_BLOCO, samplerate=TAXA, channels=1, dtype="float32")
                sd.wait()
                imprimir(modelo, nomes, rec.reshape(-1), args.top)
        except KeyboardInterrupt:
            print("\nEncerrado.")


if __name__ == "__main__":
    main()