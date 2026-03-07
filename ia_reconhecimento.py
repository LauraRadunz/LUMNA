import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv

TAXA_AMOSTRAGEM = 16000 
DURACAO_SEGUNDOS = 3    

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
    
    # Dicionário expandido baseado nas 521 classes do YAMNet
    mapeamento = {
        "Alerta máximo (emergência real)": ["siren", "fire alarm", "smoke detector"],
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
        
        "Atenção casa": ["doorbell", "ding-dong", "knock", "tap", "door", "slam", "squeak"],
        "Sons comuns da casa": ["blender", "sink", "bathtub", "hair dryer", "toothbrush", "vacuum", "dishes", "pots", "cutlery", "chopping", "frying", "microwave", "cupboard", "drawer", "keys", "coin", "scissors", "shaver", "typing", "keyboard", "writing", "clock", "sewing machine", "fan", "air conditioning", "zipper", "step", "walk", "shuffle"],
        
        "Conversação e multidões": ["speech", "conversation", "narration", "monologue", "babbling", "whispering", "crowd", "applause", "chatter", "hubbub", "cheering"],
        
        "Música e Instrumentos": ["music", "singing", "choir", "instrument", "guitar", "piano", "drum", "violin", "flute", "jazz", "rock", "pop", "techno", "song", "percussion", "wood block", "tambourine", "rattle", "gong", "bell", "chime", "accordion", "banjo", "ukulele", "synthesizer", "brass", "orchestra", "bass", "cymbal", "hi-hat", "marimba", "xylophone", "harp", "harmonica", "beatboxing", "melody", "vocal"],
        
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
    print("🟢 Iniciando monitoramento focado nas Top 5 Categorias (Filtro em Inglês)!")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")