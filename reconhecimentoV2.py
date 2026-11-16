"""
Reconhecimento de sons domésticos com YAMNet (rodando local, sem nuvem).

Fluxo: grava um bloco de áudio -> YAMNet devolve a probabilidade das 521 classes
-> as classes de cada alerta são comparadas com o limiar -> o debounce exige
alguns blocos seguidos -> acende o "LED" (simulado no terminal) e manda Telegram.

As listas de classes de cada alerta ficam no final do arquivo.
"""
import csv
import os
import threading
import time

import numpy as np
import requests
import sounddevice as sd
import tensorflow_hub as hub

# Se existir um arquivo .env na pasta, carrega as variáveis dele (pip install python-dotenv)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ---------------------------------------------------------------------------
# CONFIGURAÇÕES
# ---------------------------------------------------------------------------
URL_MODELO = "https://tfhub.dev/google/yamnet/1"
TAXA_AMOSTRAGEM = 16000
DURACAO_SEGUNDOS = 1.5

# O token e o chat id vêm de variáveis de ambiente (ou do .env), não ficam no código.
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# limiar: % mínima de confiança da YAMNet
# frames: quantos blocos de 1,5 s seguidos acima do limiar (debounce)
# duracao_led: quanto tempo o LED fica aceso, em segundos
# cooldown: intervalo mínimo entre duas mensagens no Telegram, em segundos
ALERTAS = {
    "azul": {
        "nome": "Choro",
        "emoji": "🟦", "ansi": "\033[94m",
        "limiar": 25.0, "frames": 2, "duracao_led": DURACAO_SEGUNDOS, "cooldown": 10.0,
        "mensagem": "🟦 AVISO: Possível choro detectado no ambiente!",
    },
    "vermelha": {
        "nome": "Alerta máximo",
        "emoji": "🟥", "ansi": "\033[91m",
        "limiar": 12.0, "frames": 2, "duracao_led": 40.0, "cooldown": 40.0,
        "mensagem": "🟥 EMERGÊNCIA: Sirene ou alarme de incêndio detectado!",
    },
    "amarela": {
        "nome": "Atenção da casa",
        "emoji": "🟨", "ansi": "\033[93m",
        "limiar": 25.0, "frames": 1, "duracao_led": 20.0, "cooldown": 20.0,
        "mensagem": "🟨 ATENÇÃO: Som detectado na casa (Porta, campainha ou micro-ondas)!",
    },
    "verde": {
        "nome": "Alertas do celular/alarmes",
        "emoji": "🟩", "ansi": "\033[92m",
        "limiar": 10.0, "frames": 1, "duracao_led": 10.0, "cooldown": 10.0,
        "mensagem": "🟩 AVISO: O telefone ou um alarme está tocando!",
    },
}

# Estado de execução
contagem_deteccao = {cor: 0 for cor in ALERTAS}
tempos_luzes = {cor: 0.0 for cor in ALERTAS}
ultimo_envio_telegram = {cor: 0.0 for cor in ALERTAS}


# ---------------------------------------------------------------------------
# MODELO E CLASSES
# ---------------------------------------------------------------------------
def carregar_modelo():
    print("Carregando o modelo YAMNet...")
    return hub.load(URL_MODELO)


def carregar_nomes_das_classes(modelo):
    """Lê o CSV que vem com o modelo e devolve os nomes das 521 classes."""
    caminho_csv = modelo.class_map_path().numpy().decode("utf-8")
    with open(caminho_csv, "r", encoding="utf-8") as arquivo:
        leitor = csv.reader(arquivo)
        next(leitor)  # pula o cabeçalho
        return [linha[2] for linha in leitor]


def montar_mapa_de_classes(nomes):
    """
    Descobre, uma vez só, quais índices da YAMNet pertencem a cada alerta.
    Devolve {indice_da_classe: [cores]}.
    """
    mapa = {}
    for indice, nome in enumerate(nomes):
        nome_lower = nome.lower()
        for cor in ALERTAS:
            if any(trecho in nome_lower for trecho in PALAVRAS_CHAVE[cor]):
                mapa.setdefault(indice, []).append(cor)
    return mapa


def mostrar_classes_por_alerta(nomes, mapa):
    """Lista no início quais classes entraram em cada alerta (ajuda a conferir e a montar os relatórios)."""
    print("\nClasses monitoradas por alerta:")
    for cor, config in ALERTAS.items():
        classes = [nomes[i] for i, cores in mapa.items() if cor in cores]
        print(f" {config['emoji']} {config['nome']} ({len(classes)}): {', '.join(classes)}")
        if not classes:
            print("    ⚠️ nenhuma classe encontrada, confira as palavras-chave no final do arquivo")
    print()


# ---------------------------------------------------------------------------
# TELEGRAM
# ---------------------------------------------------------------------------
def tarefa_enviar_mensagem(url, payload):
    """Roda numa thread separada para a requisição não travar a captura do microfone."""
    try:
        resposta = requests.post(url, json=payload, timeout=5)
        if resposta.status_code == 200:
            print("\n📱 Notificação enviada pelo Telegram.")
        else:
            print(f"\n⚠️ Telegram respondeu com erro {resposta.status_code}.")
    except requests.RequestException:
        pass  # sem internet: segue funcionando só com os LEDs


def enviar_telegram(cor, mensagem):
    """Envia a mensagem se o cooldown daquela categoria já passou."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return

    agora = time.time()
    if agora - ultimo_envio_telegram[cor] < ALERTAS[cor]["cooldown"]:
        return

    ultimo_envio_telegram[cor] = agora
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": mensagem}
    threading.Thread(target=tarefa_enviar_mensagem, args=(url, payload)).start()


# ---------------------------------------------------------------------------
# DETECÇÃO
# ---------------------------------------------------------------------------
def capturar_audio():
    gravacao = sd.rec(int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM),
                      samplerate=TAXA_AMOSTRAGEM, channels=1, dtype="float32")
    sd.wait()
    return np.reshape(gravacao, -1)


def detectar_alertas(probabilidades, mapa):
    """Diz quais alertas passaram do limiar neste bloco de áudio."""
    detectados = {cor: False for cor in ALERTAS}
    for indice, cores in mapa.items():
        porcentagem = probabilidades[indice] * 100
        for cor in cores:
            if porcentagem >= ALERTAS[cor]["limiar"]:
                detectados[cor] = True
    return detectados


def aplicar_debounce(detectados):
    """Só dispara o alerta depois do número de blocos seguidos exigido para a categoria."""
    agora = time.time()
    for cor, config in ALERTAS.items():
        if detectados[cor]:
            contagem_deteccao[cor] += 1
        else:
            contagem_deteccao[cor] = 0

        if contagem_deteccao[cor] >= config["frames"]:
            tempos_luzes[cor] = agora + config["duracao_led"]
            enviar_telegram(cor, config["mensagem"])
            contagem_deteccao[cor] = 0


# ---------------------------------------------------------------------------
# SAÍDA NO TERMINAL
# ---------------------------------------------------------------------------
def mostrar_status_dos_leds():
    agora = time.time()
    linhas = []
    for cor, config in ALERTAS.items():
        if agora <= tempos_luzes[cor]:
            restantes = int(tempos_luzes[cor] - agora)
            linhas.append(f"{config['ansi']}{config['emoji']} GPIO: ON | {config['nome']} "
                          f"({cor.upper()}, {restantes}s restantes)\033[0m")
    if linhas:
        print("\n" + "=" * 50)
        print("💡 STATUS DOS LEDs (simulação):")
        for linha in linhas:
            print(linha)
        print("=" * 50 + "\n")


def mostrar_top5(probabilidades, nomes, mapa):
    """Top 5 classes da YAMNet no bloco, marcando as que pertencem a algum alerta."""
    print("🎧 Top 5 classes:")
    for indice in np.argsort(probabilidades)[::-1][:5]:
        marca = f"  <- {', '.join(mapa[indice])}" if indice in mapa else ""
        print(f" -> {nomes[indice]}: {probabilidades[indice] * 100:.1f}%{marca}")


def gravar_e_analisar_audio(modelo, nomes, mapa):
    print(f"\n🎤 Capturando áudio ({DURACAO_SEGUNDOS}s)...")
    audio = capturar_audio()

    pontuacoes, _, _ = modelo(audio)
    probabilidades = np.mean(pontuacoes, axis=0)

    aplicar_debounce(detectar_alertas(probabilidades, mapa))
    mostrar_status_dos_leds()
    mostrar_top5(probabilidades, nomes, mapa)


def main():
    modelo = carregar_modelo()
    nomes = carregar_nomes_das_classes(modelo)
    mapa = montar_mapa_de_classes(nomes)
    mostrar_classes_por_alerta(nomes, mapa)

    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("⚠️ TELEGRAM_TOKEN / TELEGRAM_CHAT_ID não definidos: sem notificações no Telegram.\n")

    print("🟢 Sistema iniciado. Ctrl+C para encerrar.")
    try:
        while True:
            gravar_e_analisar_audio(modelo, nomes, mapa)
            print("-" * 50)
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")


# ---------------------------------------------------------------------------
# CLASSES DE CADA ALERTA
# Tudo em minúsculo. Basta o nome da classe da YAMNet conter a palavra.
# ---------------------------------------------------------------------------
PALAVRAS_CHAVE = {
    "azul": [
        "crying", "sobbing", "baby cry", "whimper",
    ],
    "vermelha": [
        "siren", "civil defense", "fire alarm", "smoke detector",
        "police car (siren)", "ambulance (siren)", "fire engine (siren)",
        "emergency vehicle", "smoke alarm",
    ],
    "amarela": [
        "doorbell", "ding-dong", "knock", "door",
    ],
    "verde": [
        "telephone", "ringtone", "buzzer", "telephone bell ringing",
    ],
}


if __name__ == "__main__":
    main()