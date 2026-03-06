import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv

# --- Códigos de Cor para o Terminal ---
C_AZUL = '\033[94m'
C_VERMELHO = '\033[91m'
C_AMARELO = '\033[93m'
C_VERDE = '\033[92m'
C_ROXO = '\033[95m'
C_RESET = '\033[0m' # Volta para a cor normal do terminal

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
historico_probabilidades = {}

def processar_som(nome_original):
    nome_lower = nome_original.lower()
    
    # 🔵 AZUL: Choros
    if any(p in nome_lower for p in ["cry", "weep", "sob"]):
        return "Choro", C_AZUL, "AZUL"
        
    # 🔴 VERMELHO: Perigo extremo e Sirenes
    if any(p in nome_lower for p in ["siren", "fire alarm", "smoke detector", "gunshot", "explosion", "emergency"]):
        return "Perigo/Incêndio", C_VERMELHO, "VERMELHO"
        
    # 🟡 AMARELO: Coisas da casa
    if any(p in nome_lower for p in ["doorbell", "microwave", "washing machine", "blender", "vacuum", "domestic sounds"]):
        return "Aviso Doméstico", C_AMARELO, "AMARELO"
        
    # 🟢 VERDE: Celular e Notificações
    if any(p in nome_lower for p in ["alarm clock", "ringtone", "telephone", "cell phone", "notification"]):
        return "Dispositivo/Notificação", C_VERDE, "VERDE"
        
    # 🟣 ROXO: Atenção intermediária (Buzina, cães latindo, vidro quebrando, gritos)
    if any(p in nome_lower for p in ["glass", "shatter", "dog", "bark", "car alarm", "horn", "screaming"]):
        return "Atenção/Alerta", p, C_ROXO, "ROXO"

    # ⚪ SUPER LISTA DE MÚSICA (Fica sem cor especial no terminal)
    palavras_musica = [
        "music", "instrument", "piano", "keyboard", "guitar", "bass", 
        "drum", "percussion", "cymbal", "tambourine", "rattle", "maraca", 
        "xylophone", "glockenspiel", "vibraphone", "marimba", "harp", 
        "gong", "synthesizer", "sampler", "violin", "cello", "viola", 
        "flute", "sax", "trumpet", "trombone", "tuba", "brass", 
        "woodwind", "clarinet", "oboe", "bassoon", "harmonica", "accordion", 
        "bagpipes", "kazoo", "orchestra", "band", "symphony", "ensemble", 
        "choir", "chorus", "singing", "chant", "concert",
        "pop", "rock", "jazz", "blues", "hip hop", "rap", "country", 
        "reggae", "classical", "metal", "punk", "electronic", "dance", 
        "techno", "house", "trance", "dubstep", "ambient", "ska", "gospel", 
        "soul", "funk", "disco", "tune", "beat", "melody", "harmony", "rhythm", "vocal", "lyric", "song", "album", "artist", "band", "concert", "festival", "orchestra", "symphony", "choir", "chorus", "singing", "chant", "pop", "rock", "jazz", "blues", "hip hop", "rap", "country", "reggae", "classical", "metal", "punk", "electronic", "dance", "techno", "house", "trance", "dubstep", "ambient", "ska", "gospel", "soul", "funk", "disco"
    ]
    if any(p in nome_lower for p in palavras_musica):
        return "Música", C_RESET, None
    
    # Se não for nada disso, retorna o nome normal sem cor
    return nome_original, C_RESET, None

def gravar_e_analisar_audio():
    global historico_probabilidades 
    
    print(f"\n🎤 Escutando o ambiente...")
    gravacao = sd.rec(int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM), samplerate=TAXA_AMOSTRAGEM, channels=1, dtype='float32')
    sd.wait()
    
    audio_1d = np.reshape(gravacao, -1)
    pontuacoes, _, _ = modelo_yamnet(audio_1d)
    probabilidades_medias = np.mean(pontuacoes, axis=0)

    indices_top20 = np.argsort(probabilidades_medias)[-20:][::-1]

    print("🎧 Top 5 sons DISTINTOS detectados:")
    
    sons_distintos = {} 
    novo_historico = {}

    for indice in indices_top20:
        nome_original = classes_de_som[indice]
        prob_atual = probabilidades_medias[indice]
        
        # Agora nossa função retorna 3 coisas!
        categoria_macro, cor_ansi, nome_cor = processar_som(nome_original)
        
        if categoria_macro in sons_distintos:
            continue 
            
        sons_distintos[categoria_macro] = prob_atual
        
        prob_anterior = historico_probabilidades.get(categoria_macro, 0.0)
        salto = prob_atual - prob_anterior
        novo_historico[categoria_macro] = prob_atual
        
        # Prepara a tag de luz se houver cor
        tag_luz = f" [{cor_ansi}LUZ {nome_cor}{C_RESET}]" if nome_cor else ""
        
        # Imprime colorido!
        print(f" -> {cor_ansi}{categoria_macro}{C_RESET}{tag_luz}: {prob_atual * 100:.1f}% (Variação: {salto * 100:+.1f}%)")
        
        # Mantém as regras de alerta rápido
        if salto > 0.15:
            print(f"   ⚠️ ATENÇÃO: '{categoria_macro}' começou repentinamente!")
            
        if nome_cor and prob_atual > 0.05:
            print(f"   🚨 ALERTA CRÍTICO: Categoria {cor_ansi}{nome_cor}{C_RESET} acionada no ambiente!")
            
        if len(sons_distintos) == 5:
            break

    historico_probabilidades = novo_historico

if __name__ == "__main__":
    print("🟢 Iniciando monitoramento com Mapeamento de Cores!")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")