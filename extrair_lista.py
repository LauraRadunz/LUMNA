import csv
import tensorflow_hub as hub

print("Acessando o cérebro do YAMNet...")
modelo = hub.load('https://tfhub.dev/google/yamnet/1')
caminho_csv = modelo.class_map_path().numpy()

# Cria um arquivo de texto no seu computador com todos os sons
with open('lista_de_521_sons.txt', 'w', encoding='utf-8') as arquivo_txt:
    with open(caminho_csv, 'r') as arquivo_csv:
        leitor = csv.reader(arquivo_csv)
        next(leitor) # Pula o cabeçalho
        for linha in leitor:
            arquivo_txt.write(linha[2] + '\n')

print("✅ Sucesso! Abra o arquivo 'lista_de_521_sons.txt' que acabou de aparecer na sua pasta!")