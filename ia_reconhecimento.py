import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv
import time  # NOVO: Necessário para os carimbos de tempo

TAXA_AMOSTRAGEM = 16000 
DURACAO_SEGUNDOS = 1.5    

# ================= CONFIGURAÇÕES DE TEMPO DOS LEDs =================
# Dicionário para guardar o "horário de validade" de cada luz
tempos_luzes = {
    "azul": 0.0,
    "vermelha": 0.0,
    "amarela": 0.0,
    "verde": 0.0
}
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
        "Atenção casa": ["doorbell", "ding-dong", "knock", "tap", "door", "slam", "squeak", "microwave"],
        "Choro": ["cry", "crying", "sobbing", "whimper"]
        # (Você pode manter o restante do seu mapeamento original aqui, resumi para focar na lógica)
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

    # Pegamos o horário exato de AGORA
    agora = time.time()
    
    for indice in range(len(classes_de_som)):
        nome_original = classes_de_som[indice].lower()
        prob_pct = probabilidades_medias[indice] * 100
        
        # AZUL (Choro) - Ativo apenas enquanto reconhece.
        # Adicionamos apenas a duração do ciclo atual (1.5s) para ela apagar logo depois.
        if prob_pct >= 25.0 and any(t in nome_original for t in ["crying", "sobbing", "baby cry", "infant cry", "whimper"]):
            tempos_luzes["azul"] = agora + DURACAO_SEGUNDOS
                
        # VERMELHO (Emergência) - 40 segundos
        if prob_pct > 12.0 and any(t in nome_original for t in ["siren", "civil defense", "fire alarm", "smoke detector", "smoke alarm", "synthesizer"]):
            tempos_luzes["vermelha"] = agora + 40.0
                
        # AMARELO (Atenção Casa) - 20 segundos
        if prob_pct > 10.0 and any(t in nome_original for t in ["doorbell", "ding-dong", "knock", "tap", "door", "slam", "squeak", "microwave"]):
            tempos_luzes["amarela"] = agora + 20.0
                
        # VERDE (Celular/Alarmes) - 10 segundos
        if prob_pct > 10.0 and any(t in nome_original for t in ["telephone", "ringtone", "dtmf", "dial tone", "busy signal", "alarm clock"]):
            tempos_luzes["verde"] = agora + 10.0


    # --- EXIBIÇÃO DO STATUS DAS LUZES ---
    # Aqui o sistema verifica se o "horário de validade" de cada luz ainda é maior que o horário de agora.
    luzes_on = []
    tempo_atual = time.time()
    
    if tempo_atual <= tempos_luzes["azul"]:
        luzes_on.append("\033[94m🟦 LUZ AZUL: ON (Choro detectado neste exato momento)\033[0m")
        
    if tempo_atual <= tempos_luzes["vermelha"]:
        segundos_restantes = int(tempos_luzes["vermelha"] - tempo_atual)
        luzes_on.append(f"\033[91m🟥 LUZ VERMELHA: ON (Permanece por mais {segundos_restantes}s)\033[0m")
        
    if tempo_atual <= tempos_luzes["amarela"]:
        segundos_restantes = int(tempos_luzes["amarela"] - tempo_atual)
        luzes_on.append(f"\033[93m🟨 LUZ AMARELA: ON (Permanece por mais {segundos_restantes}s)\033[0m")
        
    if tempo_atual <= tempos_luzes["verde"]:
        segundos_restantes = int(tempos_luzes["verde"] - tempo_atual)
        luzes_on.append(f"\033[92m🟩 LUZ VERDE: ON (Permanece por mais {segundos_restantes}s)\033[0m")

    # Se tiver alguma luz acesa, imprime o painel para vocês verem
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
    print("🟢 Iniciando monitoramento com TEMPORIZADORES DE LUZES!")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")