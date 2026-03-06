import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv

# --- Configurações Iniciais ---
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

def simplificar_categoria(nome_original):
    nome_lower = nome_original.lower()
    
    # 1. SUPER LISTA DE MÚSICA (Atualizada e mais segura!)
    # Retiramos 'horn' para não confundir com buzina de carro.
    # Adicionamos orquestras, bandas, sinfonias e conjuntos.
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
        "soul", "funk", "disco", "tune", "beat", "melody", "rhythm", "harmony", 
        "chorus", "verse", "bridge", "A capella", "opera", "aria", "lullaby",
        "anthem", "jingle", "theme", "soundtrack", "score", "composition", 
        "improvisation", "jam session", "solo", "duet", "trio", "quartet", 
        "quintet", "sextet", "septet", "octet", "nonet", "decatet", "orchestra", 
        "band", "symphony", "ensemble", "choir", "chorus", "singing", "chant", "concert"
    ]
    
    # Verifica se ALGUMA das palavras musicais está no nome do som
    if any(palavra in nome_lower for palavra in palavras_musica):
        return "Música"
    
    # 2. Grupo Choro
    if "cry" in nome_lower or "weep" in nome_lower or "sob" in nome_lower:
        return "Choro"
        
    # 3. Grupo Voz
    if "speech" in nome_lower or "conversation" in nome_lower or "talk" in nome_lower or "shout" in nome_lower:
        return "Voz Humana"
        
    # 4. Grupo Alertas/Alarmes (Buzinas entram aqui ou mantêm o nome original)
    if "alarm" in nome_lower or "siren" in nome_lower or "bell" in nome_lower or "beep" in nome_lower or "horn" in nome_lower:
        return "Alarme/Campainha/Buzina"
        
    return nome_original

# Lista de sons que merecem um aviso especial se aparecerem
sons_criticos = [
    "Choro", 
    "Alarme/Campainha/Buzina"
]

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
        
        # Filtra o nome antes de colocar na tela
        categoria_macro = simplificar_categoria(nome_original)
        
        # Anti-repetição
        if categoria_macro in sons_distintos:
            continue 
            
        sons_distintos[categoria_macro] = prob_atual
        
        # Calcula variação (salto)
        prob_anterior = historico_probabilidades.get(categoria_macro, 0.0)
        salto = prob_atual - prob_anterior
        novo_historico[categoria_macro] = prob_atual
        
        print(f" -> {categoria_macro}: {prob_atual * 100:.1f}% (Variação: {salto * 100:+.1f}%)")
        
        # Regras de Alerta
        if salto > 0.15:
            print(f"   ⚠️ ATENÇÃO: '{categoria_macro}' começou repentinamente!")
            
        if categoria_macro in sons_criticos and prob_atual > 0.05:
            print(f"   🚨 ALERTA CRÍTICO: Identificamos '{categoria_macro}' no ambiente!")
            
        if len(sons_distintos) == 5:
            break

    historico_probabilidades = novo_historico

if __name__ == "__main__":
    print("🟢 Iniciando monitoramento! (Buzinas agora disparam alertas de segurança)")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")