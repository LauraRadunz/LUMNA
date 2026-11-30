"""
LUMNA - Autonomia auditiva e acessibilidade acústica.

Programa principal do Raspberry Pi. Inicia, nesta ordem:
  1) o site de configuração (http://lumna.local:8080);
  2) o envio dos comandos de luz para os ESP32 (UDP na rede local);
  3) o reconhecimento de sons com o YAMNet (roda localmente, sem nuvem).

Uso:
    python3 lumna.py               # porta 8080
    LUMNA_PORTA=80 python3 lumna.py
"""

import logging
import os
import signal
import sys
import threading
import time

from configuracao import Configuracao
from detector import Detector
from leds import ControladorLeds
from servidor_web import criar_servidor, ip_local
import telegram_bot

log = logging.getLogger("lumna")


def avisar_endereco_no_telegram(config, porta):
    """
    O Raspberry não tem tela: quando ele liga, manda no Telegram o endereço do
    site, para a pessoa abrir no celular. Espera a rede Wi-Fi subir antes.
    """
    log = logging.getLogger("lumna")
    for _ in range(60):                      # até ~5 minutos esperando a rede
        ip = ip_local()
        if not ip.startswith("127."):
            break
        time.sleep(5)
    else:
        return
    token, chat = config.token_telegram(), config.chat_id_telegram()
    if not (token and chat and config.get("telegram_ativo")):
        return
    texto = (f"✅ LUMNA ligado e ouvindo a casa.\n"
             f"Painel de configuração (no Wi-Fi de casa):\n"
             f"http://{ip}:{porta}\n"
             f"ou http://lumna.local:{porta}")
    for tentativa in range(5):
        try:
            telegram_bot.enviar_mensagem(token, chat, texto)
            log.info("Endereço do painel enviado pelo Telegram.")
            return
        except telegram_bot.ErroTelegram as e:
            log.warning("Aviso de inicialização no Telegram falhou (%s). Tentando de novo...", e)
            time.sleep(20)


def vigiar_escuta(config, detector):
    """
    Se o sistema parar de ouvir por mais de 2 minutos (microfone sem bateria,
    desconectado, erro no programa), avisa no Telegram. Avisa de novo quando voltar.
    Na fita, o aviso aparece sozinho: os ESP32 deixam de receber o sinal de vida.
    """
    problema_desde = None
    avisado = False
    while True:
        time.sleep(15)
        try:
            problema = detector.problema_de_escuta()
            if problema and problema_desde is None:
                problema_desde = time.time()
            if not problema:
                if avisado:
                    _avisar(config, "✅ O LUMNA voltou a ouvir normalmente.")
                problema_desde, avisado = None, False
            elif not avisado and time.time() - problema_desde >= 120:
                _avisar(config, f"⚠️ O LUMNA parou de ouvir: {problema}.\n"
                                "Enquanto isso, os alertas não funcionam. Confira o microfone e o aparelho.")
                avisado = True
        except Exception:
            log.exception("Erro ao vigiar a escuta")


def _avisar(config, texto):
    token, chat = config.token_telegram(), config.chat_id_telegram()
    if token and chat and config.get("telegram_ativo"):
        telegram_bot.enviar_em_segundo_plano(token, chat, texto)
    log.warning(texto)


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%d/%m %H:%M:%S",
    )
    log = logging.getLogger("lumna")

    config = Configuracao()
    detector = Detector(config)
    leds = ControladorLeds(config, detector.alertas_acesos, detector.esta_ouvindo)
    leds.iniciar()

    porta = int(os.getenv("LUMNA_PORTA", "8080"))
    servidor = criar_servidor(config, detector, leds, porta)
    threading.Thread(target=servidor.serve_forever, name="site", daemon=True).start()
    log.info("🌐 Site de configuração: http://lumna.local:%d  ou  http://%s:%d", porta, ip_local(), porta)

    if not config.token_telegram():
        log.info("Telegram ainda não configurado: abra o site para conectar o seu bot.")
    threading.Thread(target=avisar_endereco_no_telegram, args=(config, porta), daemon=True).start()
    threading.Thread(target=vigiar_escuta, args=(config, detector), name="vigia", daemon=True).start()

    def encerrar(*_):
        log.info("🛑 Encerrando: apagando as luzes.")
        leds.apagar_tudo()
        servidor.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGTERM, encerrar)
    try:
        detector.rodar()
    except KeyboardInterrupt:
        encerrar()


if __name__ == "__main__":
    main()
