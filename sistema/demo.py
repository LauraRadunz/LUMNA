"""
LUMNA - modo demonstração (sem microfone e sem TensorFlow).

Serve para testar o site e os ESP32 em qualquer computador: em vez de ouvir
o ambiente, simula sons de cada categoria de tempos em tempos, usando a
mesma lógica de confirmação, tempo aceso, LEDs e Telegram do sistema real.

    python3 demo.py
"""

import logging
import os
import threading
import time

import numpy as np

from configuracao import Configuracao
from detector import Detector
from leds import ControladorLeds
from servidor_web import criar_servidor, ip_local

# Algumas classes reais do YAMNet, suficientes para a simulação
NOMES_FALSOS = ["Speech", "Music", "Silence", "Siren", "Smoke detector, smoke alarm", "Baby cry, infant cry",
                "Crying, sobbing", "Whimper (dog)", "Doorbell", "Ding-dong", "Knock", "Telephone bell ringing",
                "Ringtone", "Buzzer", "Dog", "Vacuum cleaner"]

ROTEIRO = [  # (classe, probabilidade, quantos blocos de 1,5 s)
    ("Doorbell", 0.35, 2), (None, 0, 6),
    ("Baby cry, infant cry", 0.45, 5), (None, 0, 8),
    ("Ringtone", 0.30, 4), (None, 0, 6),
    ("Siren", 0.40, 4), (None, 0, 6),
    ("Buzzer", 0.35, 3), (None, 0, 6),
    ("Whimper (dog)", 0.05, 4), (None, 0, 30),
]


class DetectorDemo(Detector):
    def carregar_modelo(self):
        self.nomes = NOMES_FALSOS
        self.montar_mapa()

    def rodar(self):
        self.carregar_modelo()
        self.status.update(fase="ouvindo", erro="")
        while True:
            for classe, prob, blocos in ROTEIRO:
                for _ in range(blocos):
                    probs = np.random.uniform(0, 0.02, len(self.nomes))
                    probs[0] = np.random.uniform(0.2, 0.6)   # "Speech" ao fundo
                    if classe:
                        probs[self.nomes.index(classe)] = prob
                    self.status["microfone_nome"] = "Microfone de demonstração (simulado)"
                    self.status["nivel"] = int(np.random.uniform(70, 90) if classe else np.random.uniform(15, 40))
                    t = np.arange(24000) / 16000
                    tom = 0.2 * np.sin(2 * np.pi * (440 if classe else 220) * t) if classe else 0.01 * np.random.randn(24000)
                    self.escuta.append(tom.astype(np.float32))
                    self._ultimo_som = time.time()
                    self.processar_bloco(probs)
                    time.sleep(1.5)


def main():
    os.environ["LUMNA_DEMO"] = "1"   # o botão "Desligar" não desliga o computador na demonstração
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    config = Configuracao()
    detector = DetectorDemo(config)
    leds = ControladorLeds(config, detector.alertas_acesos, detector.esta_ouvindo)
    leds.iniciar()
    porta = int(os.getenv("LUMNA_PORTA", "8080"))
    servidor = criar_servidor(config, detector, leds, porta)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    print(f"\n🧪 MODO DEMONSTRAÇÃO - abra http://{ip_local()}:{porta}  (Ctrl+C para sair)\n")
    try:
        detector.rodar()
    except KeyboardInterrupt:
        leds.apagar_tudo()


if __name__ == "__main__":
    main()
