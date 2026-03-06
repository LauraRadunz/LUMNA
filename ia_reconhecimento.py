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

# 1. A NOSSA MEMÓRIA (Equivalente ao HashMap do Java)
# Vai guardar o nome do som e a probabilidade dele no ciclo anterior
historico_probabilidades = {}

# 2. LISTA DE SONS CRÍTICOS (Em inglês, como o YAMNet reconhece)
# Se algum desses aparecer no Top 5, mesmo com probabilidade baixa, nós vamos alertar!
sons_criticos = [
    "Crying, weeping",       # Choro genérico
    "Baby cry, infant cry",  # Choro de bebê
    "Doorbell",              # Campainha
    "Siren",                 # Sirene
    "Alarm clock"            # Despertador/Alarme
]

def gravar_e_analisar_audio():
    # Avisamos o Python que vamos usar a variável global de memória
    global historico_probabilidades 
    
    print(f"\n🎤 Escutando o ambiente...")
    gravacao = sd.rec(int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM), samplerate=TAXA_AMOSTRAGEM, channels=1, dtype='float32')
    sd.wait()
    
    audio_1d = np.reshape(gravacao, -1)
    pontuacoes, _, _ = modelo_yamnet(audio_1d)
    probabilidades_medias = np.mean(pontuacoes, axis=0)

    # 3. PEGANDO O TOP 5
    # O argsort ordena do menor para o maior. 
    # Pegamos os 5 últimos [-5:] e invertemos a ordem [::-1] para o maior ficar no topo.
    indices_top5 = np.argsort(probabilidades_medias)[-5:][::-1]

    print("🎧 Top 5 sons detectados agora:")
    
    novo_historico = {} # Memória temporária para o ciclo atual

    # 4. O FILTRO MATEMÁTICO
    for indice in indices_top5:
        nome_som = classes_de_som[indice]
        prob_atual = probabilidades_medias[indice]
        
        # Busca a probabilidade desse som no ciclo anterior (se não achar, assume 0.0)
        prob_anterior = historico_probabilidades.get(nome_som, 0.0)
        
        # Calcula a diferença (o salto)
        salto = prob_atual - prob_anterior
        
        # Salva na memória temporária para o próximo ciclo
        novo_historico[nome_som] = prob_atual
        
        print(f" -> {nome_som}: {prob_atual * 100:.1f}% (Variação: {salto * 100:+.1f}%)")
        
        # --- REGRAS DE ALERTA ---
        
        # Regra A: Som Repentino (Subiu mais de 15% de uma vez)
        if salto > 0.15:
            print(f"   ⚠️ ATENÇÃO: '{nome_som}' começou repentinamente!")
            
        # Regra B: Som Crítico no fundo (Está na nossa lista e passou de 5% de certeza)
        if nome_som in sons_criticos and prob_atual > 0.05:
            print(f"   🚨 ALERTA CRÍTICO: Identificamos '{nome_som}' no ambiente!")

    # Atualiza a memória global para a próxima rodada
    historico_probabilidades = novo_historico


# --- Área de execução principal ---
if __name__ == "__main__":
    print("🟢 Iniciando o monitoramento avançado com Filtro Top 5!")
    try:
        while True: 
            gravar_e_analisar_audio()
            print("-" * 50) 
    except KeyboardInterrupt:
        print("\n🛑 Sistema encerrado.")