import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv
import time
import threading
import requests

# ★ ・ ・ ・ ・ ・ ★ CONSTANTES E CONFIGURAÇÕES DE ÁUDIO ★ ・ ・ ・ ・ ・ ★
TAXA_AMOSTRAGEM = 16000 
DURACAO_SEGUNDOS = 1.5    

# ★ ・ ・ ・ ・ ・ ★ CONFIGURAÇÕES DA API DO TELEGRAM ★ ・ ・ ・ ・ ・ ★
# TODO: Em ambiente de produção, migrar o Token e Chat ID para variáveis de ambiente (.env) por segurança.
TELEGRAM_TOKEN = "8588625234:AAFXuJzVSKRhuMC38b5mB2mI9ASeKxIVZlk"
TELEGRAM_CHAT_ID = "8112807679"

# ★ ・ ・ ・ ・ ・ ★ Controle de Rate Limiting (Cooldown em segundos) para evitar spam na API ★ ・ ・ ・ ・ ・ ★
COOLDOWN_TELEGRAM = {
    "azul": 10.0,
    "vermelha": 40.0,
    "amarela": 20.0,
    "verde": 10.0
}
ultimo_envio_telegram = { "azul": 0.0, "vermelha": 0.0, "amarela": 0.0, "verde": 0.0 }

# ★ ・ ・ ・ ・ ・ ★ GERENCIAMENTO DE ESTADO DOS LEDS ★ ・ ・ ・ ・ ・ ★
tempos_luzes = { "azul": 0.0, "vermelha": 0.0, "amarela": 0.0, "verde": 0.0 }

# ★ ・ ・ ・ ・ ・ ★ PARÂMETROS DE DEBOUNCING (FILTRO TEMPORAL) ★ ・ ・ ・ ・ ・ ★
# Contadores de detecção para validação de persistência do sinal de áudio
contagem_deteccao = { "azul": 0, "vermelha": 0, "amarela": 0, "verde": 0 }

# Limiares de frames consecutivos requeridos para acionar cada categoria
ALVOS_CONFIRMACAO = {
    "azul": 2,      # Requer 3.0s de áudio contínuo
    "vermelha": 1,  # Requer 3.0s de áudio contínuo
    "amarela": 1,   # Sons transientes rápidos (ex: knock), validação imediata requerida
    "verde": 1      # Requer 1.5s de áudio contínuo
}

# ★ ・ ・ ・ ・ ・ ★ Inicialização do modelo YAMNet (Transfer Learning) ★ ・ ・ ・ ・ ・ ★ 
print("Carregando o modelo de rede neural YAMNet...")
modelo_yamnet = hub.load("https://www.kaggle.com/models/google/yamnet/TensorFlow2/yamnet/1")    


def carregar_nomes_das_classes():
    """Lê o arquivo CSV mapeado pelo modelo e extrai as 521 classes de áudio suportadas."""
    caminho_arquivo_csv = modelo_yamnet.class_map_path().numpy()
    nomes = []
    with open(caminho_arquivo_csv, 'r') as arquivo:
        leitor = csv.reader(arquivo)
        next(leitor) 
        for linha in leitor:
            nomes.append(linha[2]) 
    return nomes

classes_de_som = carregar_nomes_das_classes()

def simplificar_categoria(nome_original):
    """
    Agrupa as classes específicas do YAMNet em categorias macro predefinidas
    para facilitar a extração de dados e visualização do usuário.
    """
    nome_lower = nome_original.lower()
    mapeamento = {
        "Alerta máximo (emergência real)": ["siren", "civil defense", "fire alarm", "smoke detector", "alarm", "Police car (siren)", "Ambulance (siren)", "Fire engine (siren)","Emergency vehicle", "smoke alarm", "fire alarm"],
        "Alertas de veículos": ["foghorn", "police", "ambulance", "fire engine", "reversing beeps"],
        "Explosões e tiros": ["explosion", "gunshot", "gunfire", "machine gun", "artillery", "fireworks", "firecracker", "burst", "pop", "boom", "cap gun", "fusillade", "eruption"],
        "Alertas do celular / alarmes": ["telephone", "ringtone", "dial tone", "busy signal", "alarm clock", "buzzer"],
        "Alertas de trânsito": ["horn", "car alarm", "train whistle", "toot"],
        "Animais": ["animal", "pet", "livestock", "dog", "cat", "horse", "cow", "pig", "bird", "sheep", "goat", "fowl", "chicken", "turkey", "duck", "goose", "pigeon", "crow", "owl", "mouse", "rodent", "insect", "cricket", "mosquito", "fly", "bee", "frog", "snake", "whale", "bark", "yip", "howl", "bow-wow", "purr", "meow", "hiss", "caterwaul", "neigh", "moo", "oink", "bleat", "cluck", "gobble", "quack", "honk", "roar", "chirp", "tweet", "squawk", "coo", "caw", "hoot", "croak", "rattle"],
        "Choro": ["cry", "crying", "sobbing", "whimper"],
        "Gritos": ["shout", "bellow", "whoop", "yell", "screaming"],
        "Risadas": ["laugh", "laughter", "giggle", "snicker", "chuckle"],
        "Gemidos e murmúrios": ["wail", "moan", "sigh", "groan", "grunt"],
        "Sons do corpo / Fisiológicos": ["breathing", "wheeze", "snoring", "gasp", "pant", "snort", "cough", "throat clearing", "sneeze", "sniff", "chewing", "biting", "gargling", "stomach rumble", "burping", "eructation", "hiccup", "fart", "heart"],
        "Atenção casa": ["doorbell", "ding-dong", "knock", "tap", "door", "slam", "squeak", "microwave"],
        "Sons comuns da casa": ["blender", "sink", "bathtub", "hair dryer", "toothbrush", "vacuum", "dishes", "pots", "cutlery", "chopping", "frying", "cupboard", "drawer", "keys", "coin", "scissors", "shaver", "typing", "keyboard", "writing", "clock", "sewing machine", "fan", "air conditioning", "zipper", "step", "walk", "shuffle"],
        "Conversação e multidões": ["speech", "conversation", "narration", "monologue", "babbling", "whispering", "crowd", "applause", "chatter", "hubbub", "cheering"],
        "Música e Instrumentos": ["music", "singing", "choir", "instrument", "guitar", "piano", "drum", "violin", "flute", "jazz", "rock", "pop", "techno", "song", "percussion", "wood block", "tambourine", "gong", "bell", "chime", "accordion", "banjo", "ukulele", "brass", "orchestra", "bass", "cymbal", "hi-hat", "marimba", "xylophone", "harp", "harmonica", "beatboxing", "melody", "vocal"],
        "Veículos e transporte": ["car", "truck", "bus", "motorcycle", "train", "subway", "aircraft", "helicopter", "bicycle", "boat", "ship", "engine", "tire", "brake", "skidding", "race"],
        "Sons da natureza": ["wind", "rain", "thunder", "water", "stream", "ocean", "fire", "drop", "storm", "waterfall", "surf", "steam", "gurgling", "crackle", "rustling"],
        "Ferramentas e mecânica": ["drill", "mower", "chainsaw", "printer", "hammer", "jackhammer", "saw", "tool", "ratchet", "gear", "pulley"],
        "Impactos e ações físicas": ["bang", "slap", "smack", "smash", "crash", "breaking", "bouncing", "scratch", "tearing", "chop", "splinter", "crack", "clink", "shatter", "splash", "squish", "thump", "thud"],
        "Pequenos sons digitais/gerais": ["beep", "ping", "ding", "click", "rumble", "plop", "hum", "zing", "boing", "crunch", "bleep", "pulse"],
        "Ambiente acústico": ["silence", "echo", "noise", "static", "room", "inside", "outside", "reverberation", "distortion", "cacophony"]
    }
    for categoria, palavras_chave in mapeamento.items():
        for palavra in palavras_chave:
            if palavra in nome_lower:
                return categoria
    return nome_original

def tarefa_enviar_mensagem(url, payload):
    """Executa a requisição HTTP POST isolada para evitar bloqueio da thread principal de áudio."""
    try:
        resposta = requests.post(url, json=payload, timeout=5)
        if resposta.status_code == 200:
            print("\n📱 (Notificação push enviada via Telegram com sucesso!)")
    except Exception:
        # Exceções de rede são silenciadas intencionalmente para não poluir o log de processamento
        pass 

def enviar_telegram(cor, mensagem):
    """
    Gerencia o envio de notificações assíncronas validando as regras de Rate Limiting.
    Instancia uma nova Thread para garantir execução não-bloqueante (Non-blocking I/O).
    """
    agora = time.time()
    if (agora - ultimo_envio_telegram[cor]) >= COOLDOWN_TELEGRAM[cor]:
        ultimo_envio_telegram[cor] = agora 
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = { "chat_id": TELEGRAM_CHAT_ID, "text": mensagem }
        
        thread_telegram = threading.Thread(target=tarefa_enviar_mensagem, args=(url, payload))
        thread_telegram.start()

def gravar_e_analisar_audio():
    """
    Função core do sistema. Realiza a captura do buffer de áudio, submete ao 
    modelo YAMNet para extração de inferências e aplica lógica de debounce.
    """
    global contagem_deteccao 
    
    print(f"\n🎤 Capturando buffer de áudio ({DURACAO_SEGUNDOS}s)...")
    gravacao = sd.rec(int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM), samplerate=TAXA_AMOSTRAGEM, channels=1, dtype='float32')
    sd.wait()
    
    # Flatten e processamento da matriz de áudio via Tensor
    audio_1d = np.reshape(gravacao, -1)
    pontuacoes, _, _ = modelo_yamnet(audio_1d)
    probabilidades_medias = np.mean(pontuacoes, axis=0)

    agora = time.time()
    
    # Flags de detecção referentes ao frame atual de processamento
    detectou_neste_turno = { "azul": False, "vermelha": False, "amarela": False, "verde": False }
    
    for indice in range(len(classes_de_som)):
        nome_original = classes_de_som[indice].lower()
        prob_pct = probabilidades_medias[indice] * 100
        
        # Categoria Azul (Choro infantil) - Confidence Threshold: 25.0%
        if prob_pct >= 25.0 and any(t in nome_original for t in ["crying", "sobbing", "baby cry", "whimper"]):
            detectou_neste_turno["azul"] = True
                
        # Categoria Vermelha (Emergência) - Confidence Threshold: 12.0%
        if prob_pct >= 12.0 and any(t in nome_original for t in ["siren", "civil defense", "fire alarm", "smoke detector", "alarm", "Police car (siren)", "Ambulance (siren)", "Fire engine (siren)","Emergency vehicle", "smoke alarm", "fire alarm"]):
            detectou_neste_turno["vermelha"] = True
                
        # Categoria Amarela (Atenção Residencial) - Confidence Threshold: 25.0%
        if prob_pct >= 25.0 and any(t in nome_original for t in ["doorbell", "ding-dong", "knock", "door", "microwave"]):
            detectou_neste_turno["amarela"] = True
                
        # Categoria Verde (Alarmes Cotidianos) - Confidence Threshold: 10.0%
        if prob_pct >= 10.0 and any(t in nome_original for t in ["telephone", "ringtone" , "dial tone", "busy signal", "alarm clock", "buzzer"]):
            detectou_neste_turno["verde"] = True

    # ★ ・ ・ ・ ・ ・ ★ APLICAÇÃO DO FILTRO DE DEBOUNCING ★ ・ ・ ・ ・ ・ ★ 
    for cor in detectou_neste_turno:
        if detectou_neste_turno[cor]:
            contagem_deteccao[cor] += 1 # Incrementa validação consecutiva
        else:
            contagem_deteccao[cor] = 0  # Reseta o contador se a inferência falhar no frame

        # Validação do evento sonoro baseada nos limiares de confirmação
        if contagem_deteccao[cor] >= ALVOS_CONFIRMACAO[cor]:
            if cor == "azul":
                tempos_luzes["azul"] = agora + DURACAO_SEGUNDOS
                enviar_telegram("azul", "🟦 AVISO: Possível choro detectado no ambiente!")
            elif cor == "vermelha":
                tempos_luzes["vermelha"] = agora + 40.0
                enviar_telegram("vermelha", "🟥 EMERGÊNCIA: Sirene ou alarme de incêndio detectado!")
            elif cor == "amarela":
                tempos_luzes["amarela"] = agora + 20.0
                enviar_telegram("amarela", "🟨 ATENÇÃO: Som detectado na casa (Porta, campainha ou micro-ondas)!")
            elif cor == "verde":
                tempos_luzes["verde"] = agora + 10.0
                enviar_telegram("verde", "🟩 AVISO: O telefone ou um alarme está tocando!")
            
            # Reset do estado após o disparo bem-sucedido
            contagem_deteccao[cor] = 0

    # ★ ・ ・ ・ ・ ・ ★ RENDERIZAÇÃO DO STATUS (SIMULAÇÃO HARDWARE) ★ ・ ・ ・ ・ ・ ★
    luzes_on = []
    tempo_atual = time.time()
    
    if tempo_atual <= tempos_luzes["azul"]:
        luzes_on.append("\033[94m🟦 GPIO: ON | Categoria: AZUL (Choro)\033[0m")
    if tempo_atual <= tempos_luzes["vermelha"]:
        segundos_restantes = int(tempos_luzes["vermelha"] - tempo_atual)
        luzes_on.append(f"\033[91m🟥 GPIO: ON | Categoria: VERMELHA ({segundos_restantes}s restantes)\033[0m")
    if tempo_atual <= tempos_luzes["amarela"]:
        segundos_restantes = int(tempos_luzes["amarela"] - tempo_atual)
        luzes_on.append(f"\033[93m🟨 GPIO: ON | Categoria: AMARELA ({segundos_restantes}s restantes)\033[0m")
    if tempo_atual <= tempos_luzes["verde"]:
        segundos_restantes = int(tempos_luzes["verde"] - tempo_atual)
        luzes_on.append(f"\033[92m🟩 GPIO: ON | Categoria: VERDE ({segundos_restantes}s restantes)\033[0m")

    if luzes_on:
        print("\n" + "="*50)
        print("💡 STATUS DOS MÓDULOS DE SAÍDA (Simulação):")
        for luz in luzes_on:
            print(luz)
        print("="*50 + "\n")

    # ★ ・ ・ ・ ・ ・ ★ RELATÓRIO DE INFERÊNCIA DO MODELO ★ ・ ・ ・ ・ ・ ★
    indices_todos = np.argsort(probabilidades_medias)[::-1]
    print("🎧 Relatório Analítico (Top 5 Classes):")
    categorias_distintas = {} 

    for indice in indices_todos:
        nome_original = classes_de_som[indice]
        prob_atual = probabilidades_medias[indice]
        if prob_atual < 0.01 and len(categorias_distintas) > 0: continue
        categoria_macro = simplificar_categoria(nome_original)
        if categoria_macro in categorias_distintas: continue 
        
        categorias_distintas[categoria_macro] = prob_atual
        print(f" -> {categoria_macro}: {prob_atual * 100:.1f}%")
        if len(categorias_distintas) == 5: break

if __name__ == "__main__":
    print("🟢 SISTEMA INICIALIZADO: Processamento DSP, IA e Threads de IoT ativos.")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Rotina de interrupção acionada. Sistema encerrado de forma segura.")