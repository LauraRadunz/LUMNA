import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv

TAXA_AMOSTRAGEM = 16000 
DURACAO_SEGUNDOS = 1,5    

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
    
    # Dicionário com as suas alterações: Synthesizer em Alerta Máximo e Microwave em Atenção Casa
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
        
        # Synthesizer removido daqui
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

def gravar_e_analisar_audio():
    print(f"\n🎤 Escutando o ambiente...")
    gravacao = sd.rec(int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM), samplerate=TAXA_AMOSTRAGEM, channels=1, dtype='float32')
    sd.wait()
    
    audio_1d = np.reshape(gravacao, -1)
    pontuacoes, _, _ = modelo_yamnet(audio_1d)
    probabilidades_medias = np.mean(pontuacoes, axis=0)

    # --- SISTEMA DE LUZES / CORES ---
    alertas_disparados = []
    
    for indice in range(len(classes_de_som)):
        nome_original = classes_de_som[indice].lower()
        prob_pct = probabilidades_medias[indice] * 100
        
        # AZUL (>= 25%)
        if prob_pct >= 25.0 and any(t in nome_original for t in ["crying", "sobbing", "baby cry", "infant cry", "whimper"]):
            msg = "\033[94m🟦 LUZ AZUL ATIVADA: Possível choro detectado!\033[0m"
            if msg not in alertas_disparados: alertas_disparados.append(msg)
                
        # VERMELHO (> 12%)
        if prob_pct > 12.0 and any(t in nome_original for t in ["siren", "civil defense", "fire alarm", "smoke detector", "smoke alarm", "synthesizer"]):
            msg = "\033[91m🟥 LUZ VERMELHA ATIVADA: Alerta Máximo / Emergência!\033[0m"
            if msg not in alertas_disparados: alertas_disparados.append(msg)
                
        # AMARELO (> 10%)
        if prob_pct > 10.0 and any(t in nome_original for t in ["doorbell", "ding-dong", "knock", "tap", "door", "slam", "squeak", "microwave"]):
            msg = "\033[93m🟨 LUZ AMARELA ATIVADA: Atenção em casa (Porta/Batidas/Micro-ondas)!\033[0m"
            if msg not in alertas_disparados: alertas_disparados.append(msg)
                
        # VERDE (> 10%)
        if prob_pct > 10.0 and any(t in nome_original for t in ["telephone", "ringtone", "dtmf", "dial tone", "busy signal", "alarm clock"]):
            msg = "\033[92m🟩 LUZ VERDE ATIVADA: Telefone ou Alarme tocando!\033[0m"
            if msg not in alertas_disparados: alertas_disparados.append(msg)

    # Imprime os alertas coloridos antes das categorias
    if alertas_disparados:
        print("\n" + "="*50)
        for alerta in alertas_disparados:
            print(alerta)
        print("="*50 + "\n")


    # --- EXIBIÇÃO TOP 5 PADRÃO ---
    indices_todos = np.argsort(probabilidades_medias)[::-1]
    print("🎧 Top 5 CATEGORIAS detectadas:")
    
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
    print("🟢 Iniciando monitoramento com SISTEMA DE CORES e ALARMES!")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")