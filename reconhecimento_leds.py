import os
import csv
import time
import socket
import threading

import numpy as np
import requests
import sounddevice as sd
import tensorflow as tf
import tensorflow_hub as hub

# ★ ・ ・ ・ ・ ・ ★ CONSTANTES E CONFIGURAÇÕES DE ÁUDIO ★ ・ ・ ・ ・ ・ ★
TAXA_AMOSTRAGEM = 16000
DURACAO_SEGUNDOS = 1.5
MICROFONE_INDEX = None   # None = microfone padrão. Para escolher o USB: rode `python -m sounddevice` e coloque o número aqui

# ★ ・ ・ ・ ・ ・ ★ CONFIGURAÇÕES DOS ESP32 (LEDs via Wi-Fi/UDP) ★ ・ ・ ・ ・ ・ ★
# Cada ESP32 é um destino (IP, porta). Adicione uma linha por ESP32.
ESP32_DESTINOS = [
    ("192.168.0.50", 4210),   # <-- TROCAR pelo IP real do ESP32 (aparece no Serial Monitor)
]

# ★ ・ ・ ・ ・ ・ ★ CONFIGURAÇÕES DA API DO TELEGRAM ★ ・ ・ ・ ・ ・ ★
# O token e o chat id vêm de variáveis de ambiente (não deixe o token escrito no código).
#   export TELEGRAM_TOKEN="seu_token"
#   export TELEGRAM_CHAT_ID="seu_chat_id"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Cooldown (segundos) entre notificações de cada categoria, para evitar spam
COOLDOWN_TELEGRAM = {"azul": 10.0, "vermelha": 40.0, "amarela": 20.0, "verde": 10.0}
ultimo_envio_telegram = {"azul": 0.0, "vermelha": 0.0, "amarela": 0.0, "verde": 0.0}

# ★ ・ ・ ・ ・ ・ ★ ESTADO DOS LEDS E DEBOUNCE ★ ・ ・ ・ ・ ・ ★
tempos_luzes = {"azul": 0.0, "vermelha": 0.0, "amarela": 0.0, "verde": 0.0}
contagem_deteccao = {"azul": 0, "vermelha": 0, "amarela": 0, "verde": 0}

# Quantos ciclos consecutivos de detecção são necessários para acionar cada categoria
ALVOS_CONFIRMACAO = {"azul": 2, "vermelha": 1, "amarela": 1, "verde": 1}

# Quanto tempo (segundos) cada cor fica acesa depois de acionada
DURACAO_LUZ = {"azul": DURACAO_SEGUNDOS, "vermelha": 40.0, "amarela": 20.0, "verde": 10.0}

# Limiar de confiança (%) e classes do YAMNet que disparam cada cor
GATILHOS = {
    "azul": (25.0, ["crying", "sobbing", "baby cry", "whimper"]),
    "vermelha": (12.0, ["siren", "civil defense", "fire alarm", "smoke detector", "Police car (siren)",
                        "Ambulance (siren)", "Fire engine (siren)", "Emergency vehicle", "smoke alarm"]),
    "amarela": (25.0, ["doorbell", "ding-dong", "knock", "door"]),
    "verde": (10.0, ["telephone", "ringtone", "buzzer", "Telephone bell ringing"]),
}

MENSAGENS_TELEGRAM = {
    "azul": "🟦 AVISO: Possível choro detectado no ambiente!",
    "vermelha": "🟥 EMERGÊNCIA: Sirene ou alarme de incêndio detectado!",
    "amarela": "🟨 ATENÇÃO: Som detectado na casa (Porta, campainha ou micro-ondas)!",
    "verde": "🟩 AVISO: O telefone ou um alarme está tocando!",
}

# ★ ・ ・ ・ ・ ・ ★ SOCKET UDP PARA OS ESP32 ★ ・ ・ ・ ・ ・ ★
sock_esp32 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def enviar_estado_leds(cores_ativas):
    """
    Envia aos ESP32 a lista de cores que devem estar acesas agora
    (ex: "vermelha,azul") ou "off" se nenhuma. Enviado a cada ciclo: se um
    pacote UDP se perder, o próximo corrige o estado.
    """
    mensagem = ",".join(cores_ativas) if cores_ativas else "off"
    for destino in ESP32_DESTINOS:
        try:
            sock_esp32.sendto(mensagem.encode("utf-8"), destino)
        except OSError:
            pass  # rede fora do ar: não pode travar o loop de áudio


# ★ ・ ・ ・ ・ ・ ★ MODELO YAMNET ★ ・ ・ ・ ・ ・ ★
print("Carregando o modelo de rede neural YAMNet...")
modelo_yamnet = hub.load("https://www.kaggle.com/models/google/yamnet/TensorFlow2/yamnet/1")


def carregar_nomes_das_classes():
    """Lê o CSV do modelo e extrai as 521 classes de áudio suportadas."""
    caminho_arquivo_csv = modelo_yamnet.class_map_path().numpy()
    nomes = []
    with open(caminho_arquivo_csv, "r") as arquivo:
        leitor = csv.reader(arquivo)
        next(leitor)
        for linha in leitor:
            nomes.append(linha[2])
    return nomes


classes_de_som = carregar_nomes_das_classes()


def simplificar_categoria(nome_original):
    """Agrupa as classes específicas do YAMNet em categorias macro (usado no relatório)."""
    nome_lower = nome_original.lower()
    mapeamento = {
        "Alerta máximo (emergência real)": ["siren", "civil defense", "fire alarm", "smoke detector", "Police car (siren)", "Ambulance (siren)", "Fire engine (siren)", "Emergency vehicle", "smoke alarm", "fire alarm"],
        "Alertas de veículos": ["foghorn", "police", "ambulance", "fire engine", "reversing beeps"],
        "Explosões e tiros": ["explosion", "gunshot", "gunfire", "machine gun", "artillery", "fireworks", "firecracker", "burst", "pop", "boom", "cap gun", "fusillade", "eruption"],
        "Alertas do celular / alarmes": ["telephone", "ringtone", "buzzer", "Telephone bell ringing"],
        "Alertas de trânsito": ["horn", "car alarm", "train whistle", "toot"],
        "Animais": ["animal", "pet", "livestock", "dog", "cat", "horse", "cow", "pig", "bird", "sheep", "goat", "fowl", "chicken", "turkey", "duck", "goose", "pigeon", "crow", "owl", "mouse", "rodent", "insect", "cricket", "mosquito", "fly", "bee", "frog", "snake", "whale", "bark", "yip", "howl", "bow-wow", "purr", "meow", "hiss", "caterwaul", "neigh", "moo", "oink", "bleat", "cluck", "gobble", "quack", "honk", "roar", "chirp", "tweet", "squawk", "coo", "caw", "hoot", "croak", "rattle"],
        "Choro": ["cry", "crying", "sobbing", "whimper"],
        "Gritos": ["Baby cry", "infant cry", "Crying", "sobbing"],
        "Risadas": ["laugh", "laughter", "giggle", "snicker", "chuckle"],
        "Gemidos e murmúrios": ["wail", "moan", "sigh", "groan", "grunt"],
        "Sons do corpo / Fisiológicos": ["breathing", "wheeze", "snoring", "gasp", "pant", "snort", "cough", "throat clearing", "sneeze", "sniff", "chewing", "biting", "gargling", "stomach rumble", "burping", "eructation", "hiccup", "fart", "heart"],
        "Atenção casa": ["doorbell", "ding-dong", "knock", "door"],
        "Sons comuns da casa": ["blender", "sink", "bathtub", "hair dryer", "toothbrush", "vacuum", "dishes", "pots", "cutlery", "chopping", "frying", "cupboard", "drawer", "keys", "coin", "scissors", "shaver", "typing", "keyboard", "writing", "clock", "sewing machine", "fan", "air conditioning", "zipper", "step", "walk", "shuffle"],
        "Conversação e multidões": ["speech", "conversation", "narration", "monologue", "babbling", "whispering", "crowd", "applause", "chatter", "hubbub", "cheering"],
        "Música e Instrumentos": ["music", "singing", "choir", "instrument", "guitar", "piano", "drum", "violin", "flute", "jazz", "rock", "pop", "techno", "song", "percussion", "wood block", "tambourine", "gong", "bell", "chime", "accordion", "banjo", "ukulele", "brass", "orchestra", "bass", "cymbal", "hi-hat", "marimba", "xylophone", "harp", "harmonica", "beatboxing", "melody", "vocal"],
        "Veículos e transporte": ["car", "truck", "bus", "motorcycle", "train", "subway", "aircraft", "helicopter", "bicycle", "boat", "ship", "engine", "tire", "brake", "skidding", "race"],
        "Sons da natureza": ["wind", "rain", "thunder", "water", "stream", "ocean", "fire", "drop", "storm", "waterfall", "surf", "steam", "gurgling", "crackle", "rustling"],
        "Ferramentas e mecânica": ["drill", "mower", "chainsaw", "printer", "hammer", "jackhammer", "saw", "tool", "ratchet", "gear", "pulley"],
        "Impactos e ações físicas": ["bang", "slap", "smack", "smash", "crash", "breaking", "bouncing", "scratch", "tearing", "chop", "splinter", "crack", "clink", "shatter", "splash", "squish", "thump", "thud"],
        "Pequenos sons digitais/gerais": ["beep", "ping", "ding", "click", "rumble", "plop", "hum", "zing", "boing", "crunch", "bleep", "pulse"],
        "Ambiente acústico": ["silence", "echo", "noise", "static", "room", "inside", "outside", "reverberation", "distortion", "cacophony"],
    }
    for categoria, palavras_chave in mapeamento.items():
        for palavra in palavras_chave:
            if palavra in nome_lower:
                return categoria
    return nome_original


# ★ ・ ・ ・ ・ ・ ★ TELEGRAM ★ ・ ・ ・ ・ ・ ★
def tarefa_enviar_mensagem(url, payload):
    """POST HTTP em thread separada para não bloquear a captura de áudio."""
    try:
        resposta = requests.post(url, json=payload, timeout=5)
        if resposta.status_code == 200:
            print("\n📱 (Notificação push enviada via Telegram com sucesso!)")
    except Exception:
        pass


def enviar_telegram(cor, mensagem):
    """Envia notificação respeitando o cooldown de cada categoria."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    agora = time.time()
    if (agora - ultimo_envio_telegram[cor]) >= COOLDOWN_TELEGRAM[cor]:
        ultimo_envio_telegram[cor] = agora
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {"chat_id": TELEGRAM_CHAT_ID, "text": mensagem}
        threading.Thread(target=tarefa_enviar_mensagem, args=(url, payload), daemon=True).start()


# ★ ・ ・ ・ ・ ・ ★ CAPTURA E ANÁLISE ★ ・ ・ ・ ・ ・ ★
def gravar_e_analisar_audio():
    """Captura o áudio, roda o YAMNet, aplica o debounce e envia o estado aos ESP32."""
    print(f"\n🎤 Capturando buffer de áudio ({DURACAO_SEGUNDOS}s)...")
    gravacao = sd.rec(
        int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM),
        samplerate=TAXA_AMOSTRAGEM,
        channels=1,
        dtype="float32",
        device=MICROFONE_INDEX,
    )
    sd.wait()

    audio_1d = np.reshape(gravacao, -1)
    pontuacoes, _, _ = modelo_yamnet(audio_1d)
    probabilidades_medias = np.mean(pontuacoes, axis=0)

    # Detecção por categoria neste ciclo
    detectou_neste_turno = {cor: False for cor in GATILHOS}
    for indice in range(len(classes_de_som)):
        nome_original = classes_de_som[indice].lower()
        prob_pct = probabilidades_medias[indice] * 100
        for cor, (limiar, termos) in GATILHOS.items():
            if prob_pct >= limiar and any(t in nome_original for t in termos):
                detectou_neste_turno[cor] = True

    # Debounce
    agora = time.time()
    for cor in detectou_neste_turno:
        if detectou_neste_turno[cor]:
            contagem_deteccao[cor] += 1
        else:
            contagem_deteccao[cor] = 0

        if contagem_deteccao[cor] >= ALVOS_CONFIRMACAO[cor]:
            tempos_luzes[cor] = agora + DURACAO_LUZ[cor]
            enviar_telegram(cor, MENSAGENS_TELEGRAM[cor])
            contagem_deteccao[cor] = 0

    # Envia aos ESP32 quais cores devem estar acesas neste momento
    tempo_atual = time.time()
    cores_ativas = [cor for cor in tempos_luzes if tempo_atual <= tempos_luzes[cor]]
    enviar_estado_leds(cores_ativas)

    if cores_ativas:
        print(f"💡 Enviado aos ESP32: {', '.join(cores_ativas)}")
    else:
        print("💡 Enviado aos ESP32: off")

    # Relatório (top 5 categorias)
    indices_todos = np.argsort(probabilidades_medias)[::-1]
    print("🎧 Relatório Analítico (Top 5 Classes):")
    categorias_distintas = {}
    for indice in indices_todos:
        nome_original = classes_de_som[indice]
        prob_atual = probabilidades_medias[indice]
        if prob_atual < 0.01 and len(categorias_distintas) > 0:
            continue
        categoria_macro = simplificar_categoria(nome_original)
        if categoria_macro in categorias_distintas:
            continue
        categorias_distintas[categoria_macro] = prob_atual
        print(f" -> {categoria_macro}: {prob_atual * 100:.1f}%")
        if len(categorias_distintas) == 5:
            break


if __name__ == "__main__":
    print("🟢 SISTEMA INICIALIZADO: IA de áudio + envio de LEDs para os ESP32.")
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("⚠️  TELEGRAM_TOKEN / TELEGRAM_CHAT_ID não definidos: notificações do Telegram desativadas.")
    try:
        while True:
            gravar_e_analisar_audio()
            print("-" * 50)
    except KeyboardInterrupt:
        enviar_estado_leds([])  # apaga os LEDs ao encerrar
        print("\n🛑 Sistema encerrado. LEDs apagados.")