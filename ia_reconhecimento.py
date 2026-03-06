# Importando as bibliotecas (Igual ao 'import' do Java)
import tensorflow as tf
import tensorflow_hub as hub
import numpy as np
import sounddevice as sd
import csv

# 1. Configurações Iniciais (Constantes)
TAXA_AMOSTRAGEM = 16000 # 16 kHz, exigência do YAMNet
DURACAO_SEGUNDOS = 3    # Vamos escutar o ambiente de 3 em 3 segundos

print("Carregando o modelo YAMNet da internet... (Pode demorar um pouquinho na primeira vez)")
# Aqui carregamos o "cérebro". O TF Hub baixa o modelo direto do Google e guarda no cache.
modelo_yamnet = hub.load('https://tfhub.dev/google/yamnet/1')

# Função para pegar os nomes dos 521 sons (equivalente a um método em Java)
def carregar_nomes_das_classes():
    # O modelo já traz um arquivo CSV embutido com os nomes dos sons
    caminho_arquivo_csv = modelo_yamnet.class_map_path().numpy()
    nomes = []
    
    with open(caminho_arquivo_csv, 'r') as arquivo:
        leitor = csv.reader(arquivo)
        next(leitor) # Pula a primeira linha (cabeçalho)
        for linha in leitor:
            nomes.append(linha[2]) # A coluna 2 contém o nome do som em inglês
            
    return nomes

# Guardamos a lista de nomes numa variável
classes_de_som = carregar_nomes_das_classes()

def gravar_e_analisar_audio():
    print(f"\n🎤 Gravando {DURACAO_SEGUNDOS} segundos... Faça algum barulho (fale, bata palma, tussa)!")
    
    # Ativa o microfone. O 'dtype=float32' é porque a IA só entende números decimais
    gravacao = sd.rec(int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM), 
                      samplerate=TAXA_AMOSTRAGEM, 
                      channels=1, 
                      dtype='float32')
    
    sd.wait() # Pausa o código até terminar de gravar os 3 segundos
    print("🧠 Analisando o som...")

    # O microfone entrega uma matriz (Array 2D), mas o YAMNet quer uma linha reta (Array 1D)
    # O np.reshape faz esse "achatamento"
    audio_1d = np.reshape(gravacao, -1)

    # Passamos o áudio para a Inteligência Artificial!
    # Ela retorna 3 coisas, mas só nos importam as 'pontuacoes' (probabilidades)
    pontuacoes, embeddings, espectrograma = modelo_yamnet(audio_1d)

    # O YAMNet analisa o áudio em pedacinhos de meio segundo. 
    # Vamos fazer a média (mean) para saber a probabilidade do som nos 3 segundos inteiros.
    probabilidades_medias = np.mean(pontuacoes, axis=0)

    # Pega a posição (index) do som com a maior nota (Top 1)
    indice_vencedor = np.argmax(probabilidades_medias)
    som_detectado = classes_de_som[indice_vencedor]
    probabilidade = probabilidades_medias[indice_vencedor]

    # Imprime o resultado formatado (O 'f' antes da string é como concatenar com '+' no Java)
    print(f"Som principal detectado: ** {som_detectado} ** (Certeza: {probabilidade * 100:.2f}%)")


# Área de execução principal (É o 'public static void main(String[] args)' do Java!)
# --- Área de execução principal ---
if __name__ == "__main__":
    print("🟢 Iniciando o monitoramento contínuo! (Pressione Ctrl + C no terminal para parar)")
    
    # O 'try' tenta executar o código abaixo sem parar
    try:
        # O famoso "Loop Infinito"
        while True: 
            gravar_e_analisar_audio()
            
            # Imprime uma linha pontilhada só para separar as leituras e ficar bonito no terminal
            print("-" * 50) 
            
    # O 'except' captura o momento em que vocês apertam Ctrl+C no teclado
    except KeyboardInterrupt:
        print("\n🛑 Sistema de escuta encerrado por vocês.")