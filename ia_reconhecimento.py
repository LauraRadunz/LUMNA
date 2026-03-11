import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv
import time
import threading
import requests  # Biblioteca para conectar na internet

TAXA_AMOSTRAGEM = 16000 
DURACAO_SEGUNDOS = 1.5    

# ================= CONFIGURAÇÕES DO TELEGRAM =================
# Substituam as duas variáveis abaixo com os dados que vocês pegaram no Telegram!
TELEGRAM_TOKEN = "8588625234:AAFXuJzVSKRhuMC38b5mB2mI9ASeKxIVZlk"
TELEGRAM_CHAT_ID = "8112807679"

# Anti-spam: Tempo mínimo (em segundos) antes de repetir a mesma cor no Telegram
# Colocamos o mesmo tempo das luzes para fazer sentido.
COOLDOWN_TELEGRAM = {
    "azul": 10.0,     # Choro manda a cada 10s se continuar chorando
    "vermelha": 40.0, # Emergência a cada 40s
    "amarela": 20.0,  # Atenção a cada 20s
    "verde": 10.0     # Alarmes/telefone a cada 10s
}

ultimo_envio_telegram = { "azul": 0.0, "vermelha": 0.0, "amarela": 0.0, "verde": 0.0 }
# ==============================================================

# ================= CONFIGURAÇÕES DE TEMPO DOS LEDs =================
tempos_luzes = { "azul": 0.0, "vermelha": 0.0, "amarela": 0.0, "verde": 0.0 }
# ===================================================================

print("Carregando o modelo YAMNet...")
modelo_yamnet = hub.load('https://tfhub.dev/google/yamnet/1')

def carregar_nomes_das_classes():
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
    nome_lower = nome_original.lower()
    
    mapeamento = {
        "Alerta máximo (emergência real)": ["siren", "fire alarm", "smoke detector", "synthesizer"],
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

# Função exclusiva para enviar a mensagem via Telegram
# Esse é o "entregador" que roda em paralelo, sem travar o microfone
def tarefa_enviar_mensagem(url, payload):
    try:
        resposta = requests.post(url, json=payload, timeout=5)
        if resposta.status_code == 200:
            print("\n📱 (Mensagem entregue no Telegram!)")
        else:
            print(f"\n⚠️ Erro do Telegram: {resposta.text}")
    except Exception as e:
        print(f"\n⚠️ Falha na internet ao enviar: {e}")

# Essa é a função principal que checa o tempo e chama o entregador
def enviar_telegram(cor, mensagem):
    agora = time.time()
    
    # Verifica o anti-spam
    if (agora - ultimo_envio_telegram[cor]) >= COOLDOWN_TELEGRAM[cor]:
        ultimo_envio_telegram[cor] = agora # Atualiza o relógio
        
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = { "chat_id": TELEGRAM_CHAT_ID, "text": mensagem }
        
        # Aqui está a mágica: criamos uma "Thread" (linha de execução paralela)
        # O programa dispara a função tarefa_enviar_mensagem e segue a vida instantaneamente!
        thread_telegram = threading.Thread(target=tarefa_enviar_mensagem, args=(url, payload))
        thread_telegram.start()

def gravar_e_analisar_audio():
    print(f"\n🎤 Escutando o ambiente...")
    gravacao = sd.rec(int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM), samplerate=TAXA_AMOSTRAGEM, channels=1, dtype='float32')
    sd.wait()
    
    audio_1d = np.reshape(gravacao, -1)
    pontuacoes, _, _ = modelo_yamnet(audio_1d)
    probabilidades_medias = np.mean(pontuacoes, axis=0)

    agora = time.time()
    
    for indice in range(len(classes_de_som)):
        nome_original = classes_de_som[indice].lower()
        prob_pct = probabilidades_medias[indice] * 100
        
        # AZUL (Choro) 
        if prob_pct >= 25.0 and any(t in nome_original for t in ["crying", "sobbing", "baby cry", "infant cry", "whimper"]):
            tempos_luzes["azul"] = agora + DURACAO_SEGUNDOS
            enviar_telegram("azul", "🟦 AVISO: Possível choro detectado no ambiente!")
                
        # VERMELHO (Emergência - 40s)
        if prob_pct > 12.0 and any(t in nome_original for t in ["siren", "civil defense", "fire alarm", "smoke detector", "smoke alarm", "synthesizer"]):
            tempos_luzes["vermelha"] = agora + 40.0
            enviar_telegram("vermelha", "🟥 EMERGÊNCIA: Sirene ou alarme de incêndio detectado!")
                
        # AMARELO (Atenção Casa - 20s)
        if prob_pct > 10.0 and any(t in nome_original for t in ["doorbell", "ding-dong", "knock", "tap", "door", "slam", "squeak", "microwave"]):
            tempos_luzes["amarela"] = agora + 20.0
            enviar_telegram("amarela", "🟨 ATENÇÃO: Som detectado na casa (Porta, batidas ou eletrodoméstico)!")
                
        # VERDE (Celular/Alarmes - 10s)
        if prob_pct > 10.0 and any(t in nome_original for t in ["telephone", "ringtone", "dtmf", "dial tone", "busy signal", "alarm clock"]):
            tempos_luzes["verde"] = agora + 10.0
            enviar_telegram("verde", "🟩 AVISO: O telefone ou um alarme está tocando!")

    # --- EXIBIÇÃO DO STATUS DAS LUZES NO TERMINAL ---
    luzes_on = []
    tempo_atual = time.time()
    
    if tempo_atual <= tempos_luzes["azul"]:
        luzes_on.append("\033[94m🟦 LUZ AZUL: ON (Choro detectado)\033[0m")
        
    if tempo_atual <= tempos_luzes["vermelha"]:
        segundos_restantes = int(tempos_luzes["vermelha"] - tempo_atual)
        luzes_on.append(f"\033[91m🟥 LUZ VERMELHA: ON ({segundos_restantes}s restantes)\033[0m")
        
    if tempo_atual <= tempos_luzes["amarela"]:
        segundos_restantes = int(tempos_luzes["amarela"] - tempo_atual)
        luzes_on.append(f"\033[93m🟨 LUZ AMARELA: ON ({segundos_restantes}s restantes)\033[0m")
        
    if tempo_atual <= tempos_luzes["verde"]:
        segundos_restantes = int(tempos_luzes["verde"] - tempo_atual)
        luzes_on.append(f"\033[92m🟩 LUZ VERDE: ON ({segundos_restantes}s restantes)\033[0m")

    if luzes_on:
        print("\n" + "="*50)
        print("💡 STATUS DOS LEDs (Simulação):")
        for luz in luzes_on:
            print(luz)
        print("="*50 + "\n")

    # --- EXIBIÇÃO TOP 5 PADRÃO ---
    indices_todos = np.argsort(probabilidades_medias)[::-1]
    print("🎧 Top 5 CATEGORIAS detectadas:")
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
    print("🟢 SISTEMA INICIADO: LEDs Inteligentes + Integração com Telegram ativados!")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")