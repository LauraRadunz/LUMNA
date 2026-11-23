"""

Reconhecimento de sons domésticos com YAMNet (rodando local, sem nuvem).

Fluxo: grava um bloco de 1,5 s -> YAMNet devolve a probabilidade das 521 classes

-> cada regra compara as suas classes com o limiar -> o debounce exige blocos

seguidos (só para azul e vermelha) -> o LED liga e fica ligado enquanto o som

continuar.

O terminal mostra tudo de cada bloco. O relatório (.md) guarda só:

  1) os sons que passaram do limiar de alguma categoria;

  2) os blocos que você salvar digitando o número (ou Enter) no terminal.

As regras (cores, classes, limiares) ficam no final do arquivo.

"""

import collections

import csv

import os

import threading

import time

from datetime import datetime

import numpy as np

import requests

import sounddevice as sd

import tensorflow_hub as hub

# Se existir um arquivo .env na pasta, carrega as variáveis dele (pip install python-dotenv)

try:

    from dotenv import load_dotenv

    load_dotenv()

except ImportError:

    pass

# ---------------------------------------------------------------------------

# CONFIGURAÇÕES

# ---------------------------------------------------------------------------

URL_MODELO = "https://tfhub.dev/google/yamnet/1"

TAXA_AMOSTRAGEM = 16000

DURACAO_SEGUNDOS = 1.5  # tamanho de cada frame

# O token e o chat id vêm de variáveis de ambiente (ou do .env), não ficam no código.

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")

TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# Mandar o bloco completo (LEDs + top 5 + classes monitoradas) no Telegram a cada 1,5 s.

# Com False, o Telegram só recebe o estado dos LEDs quando algum está ligado ou acabou de apagar.

ENVIAR_BLOCO_COMPLETO_TELEGRAM = False

# Estado de cada LED

contagem_deteccao = {}  # preenchidos em iniciar_estado()

led_ligado = {}

inicio_led = {}

# Últimos blocos processados (para poder salvar um deles no relatório com o teclado)

blocos_recentes = collections.deque(maxlen=200)  # ~5 minutos

contador_blocos = 0

arquivo_relatorio = None

def iniciar_estado():

    for cor in CORES:

        contagem_deteccao[cor] = 0

        led_ligado[cor] = False

        inicio_led[cor] = 0.0

# ---------------------------------------------------------------------------

# RELATÓRIO (Markdown)

# ---------------------------------------------------------------------------

def abrir_relatorio():

    """Cria o relatório .md na pasta do código, com data e hora no nome."""

    global arquivo_relatorio

    pasta = os.path.dirname(os.path.abspath(__file__))

    nome = datetime.now().strftime("relatorio_alertas_%Y-%m-%d_%H-%M-%S.md")

    caminho = os.path.join(pasta, nome)

    arquivo_relatorio = open(caminho, "w", encoding="utf-8")

    escrever_relatorio("# Relatório de alertas - LUMNA\n")

    escrever_relatorio(f"**Sessão iniciada em:** {datetime.now():%d/%m/%Y às %H:%M:%S}\n")

    escrever_relatorio(f"**Duração de cada bloco (frame):** {DURACAO_SEGUNDOS} s\n")

    escrever_relatorio("Este relatório guarda só os sons que passaram do limiar de alguma categoria "

                       "e os blocos salvos manualmente (💾).\n")

    escrever_relatorio("## Regras usadas\n")

    escrever_relatorio("| Categoria | LED | Limiar mínimo | Blocos seguidos para ligar | Classes (palavras-chave) |")

    escrever_relatorio("|---|---|---|---|---|")

    for regra in REGRAS:

        config = CORES[regra["cor"]]

        escrever_relatorio(f"| {regra['rotulo']} | {config['emoji']} {config['led']} | "

                           f"{regra['limiar']:.0f}% | {config['frames']} | {', '.join(regra['palavras'])} |")

    escrever_relatorio("\n## Registros\n")

    return caminho

def escrever_relatorio(texto):

    """Escreve e já grava no disco (assim nada se perde se o programa fechar)."""

    if arquivo_relatorio is None:

        return

    arquivo_relatorio.write(texto + "\n")

    arquivo_relatorio.flush()

def fechar_relatorio():

    global arquivo_relatorio

    if arquivo_relatorio is None:

        return

    ainda_ligados = [cor for cor in CORES if led_ligado[cor]]

    if ainda_ligados:

        escrever_relatorio("### Encerramento\n")

        for cor in ainda_ligados:

            duracao = desligar_led(cor)

            escrever_relatorio(f"{CORES[cor]['emoji']} LED {CORES[cor]['led']} desligado "

                               f"(sessão encerrada, ficou ligado por {duracao:.1f}s)\n")

    escrever_relatorio("---\n")

    escrever_relatorio(f"**Sessão encerrada em:** {datetime.now():%d/%m/%Y às %H:%M:%S}")

    arquivo_relatorio.close()

    arquivo_relatorio = None

def tabela_sons(sons):

    """sons = [(classe, porcentagem, [regras])] -> tabela Markdown."""

    linhas = ["| Som (classe do YAMNet) | Probabilidade | Regra |", "|---|---|---|"]

    for nome, porcentagem, rotulos in sons:

        linhas.append(f"| {nome} | {porcentagem:.1f}% | {' + '.join(rotulos)} |")

    return "\n".join(linhas)

def detectar_classes_adicionais(probabilidades, nomes):
    """Retorna classes escolhidas para registro, independentemente dos LEDs."""
    palavras = [p.lower() for p in MONITORAMENTO_RELATORIO["palavras"]]
    limiar = MONITORAMENTO_RELATORIO["limiar"]

    if not palavras:
        return []

    encontradas = [
        (nome, float(probabilidades[i]) * 100)
        for i, nome in enumerate(nomes)
        if float(probabilidades[i]) * 100 >= limiar
        and any(palavra in nome.lower() for palavra in palavras)
    ]
    encontradas.sort(key=lambda item: item[1], reverse=True)
    return encontradas


def registrar_monitoramento_adicional(bloco):
    """Registra classes configuradas mesmo quando nenhum LED é acionado."""
    sons = bloco["monitoramento_adicional"]
    if not sons:
        return

    escrever_relatorio(
        f"### 🔎 Monitoramento adicional - Bloco #{bloco['numero']} "
        f"({bloco['hora']:%H:%M:%S})\\n"
    )
    escrever_relatorio(
        f"Classes selecionadas com {MONITORAMENTO_RELATORIO['limiar']:.1f}% ou mais:\\n"
    )
    escrever_relatorio("| Classe | Probabilidade |\\n|---|---|")
    for nome, porcentagem in sons:
        escrever_relatorio(f"| {nome} | {porcentagem:.1f}% |")
    escrever_relatorio("")


def registrar_eventos(bloco, eventos):

    """Escreve no relatório o que aconteceu neste bloco (só se houve algum som acima do limiar ou mudança de LED)."""

    if not eventos:

        return

    escrever_relatorio(f"### Bloco #{bloco['numero']} - {bloco['hora']:%H:%M:%S}\n")

    for ev in eventos:

        config = CORES[ev["cor"]]

        titulo = f"{config['emoji']} **{ev['cor'].capitalize()} ({config['nome']})**"

        tipo = ev["tipo"]

        if tipo == "primeiro_frame":

            texto = (f"⏳ **primeiro frame** ({ev['n']}/{ev['total']}), aguardando confirmação. "

                     f"LED ainda desligado.")

        elif tipo == "acionada":

            texto = "✅ **ACIONADA - LED LIGADO**"

        elif tipo == "ativa":

            texto = "🔆 LED continua ligado, sons ativos neste bloco"

        elif tipo == "nao_confirmada":

            texto = "❌ sinal **não confirmado** (o bloco seguinte ficou abaixo do limiar). LED não ligou."

        else:  # desligada

            texto = f"⚫ **LED DESLIGADO** (ficou ligado por {ev['duracao']:.1f}s)"

        escrever_relatorio(f"{titulo}: {texto}\n")

        if ev.get("sons"):

            escrever_relatorio(tabela_sons(ev["sons"]) + "\n")

# ---------------------------------------------------------------------------

# MODELO E CLASSES

# ---------------------------------------------------------------------------

def carregar_modelo():

    print("Carregando o modelo YAMNet...")

    return hub.load(URL_MODELO)

def carregar_nomes_das_classes(modelo):

    """Lê o CSV que vem com o modelo e devolve os nomes das 521 classes."""

    caminho_csv = modelo.class_map_path().numpy().decode("utf-8")

    with open(caminho_csv, "r", encoding="utf-8") as arquivo:

        leitor = csv.reader(arquivo)

        next(leitor)  # pula o cabeçalho

        return [linha[2] for linha in leitor]

def montar_mapa_de_classes(nomes):

    """

    Descobre, uma vez só, quais índices da YAMNet pertencem a cada regra.

    Devolve {indice_da_classe: [posições na lista REGRAS]}.

    """

    mapa = {}

    for indice, nome in enumerate(nomes):

        nome_lower = nome.lower()

        for posicao, regra in enumerate(REGRAS):

            if any(palavra in nome_lower for palavra in regra["palavras"]):

                mapa.setdefault(indice, []).append(posicao)

    return mapa

def mostrar_classes_por_regra(nomes, mapa):

    """Mostra no início quais classes da YAMNet entraram em cada regra, para conferir."""

    print("\nClasses monitoradas:")

    for posicao, regra in enumerate(REGRAS):

        config = CORES[regra["cor"]]

        classes = [nomes[i] for i, regras in mapa.items() if posicao in regras]

        print(f" {config['emoji']} {regra['rotulo']} (limiar {regra['limiar']:.0f}%): {', '.join(classes)}")

        if not classes:

            print("    ⚠️ nenhuma classe encontrada, confira as palavras-chave no final do arquivo")

    print()

# ---------------------------------------------------------------------------

# TELEGRAM

# ---------------------------------------------------------------------------

def tarefa_enviar_mensagem(url, payload):

    """Roda numa thread separada para a requisição não travar a captura do microfone."""

    try:

        resposta = requests.post(url, json=payload, timeout=5)

        if resposta.status_code == 200:

            print("\n📱 Notificação enviada pelo Telegram.")

        else:

            print(f"\n⚠️ Telegram respondeu com erro {resposta.status_code}.")

    except requests.RequestException:

        pass  # sem internet: segue funcionando só com os LEDs

def enviar_telegram(texto):

    """Envia uma mensagem (numa thread, para não travar a captura)."""

    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:

        return

    url = f"https\://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": texto}

    threading.Thread(target=tarefa_enviar_mensagem, args=(url, payload)).start()

def avisar_estado_dos_leds(desligados, bloco):

    """

    A cada frame manda UMA mensagem com o estado dos LEDs: os que estão ligados

    e, se algum apagou neste frame, o aviso de que desligou. Se está tudo

    desligado e nada mudou, não manda nada (a não ser que

    ENVIAR_BLOCO_COMPLETO_TELEGRAM esteja True: aí manda o bloco inteiro sempre).

    """

    linhas = [f"{CORES[cor]['emoji']} LED {CORES[cor]['led']} ligado ({CORES[cor]['nome']})"

              for cor in CORES if led_ligado[cor]]

    linhas += [f"⚫ LED {CORES[cor]['led']} desligado" for cor in desligados]

    if ENVIAR_BLOCO_COMPLETO_TELEGRAM:

        cabecalho = f"Bloco #{bloco['numero']} ({bloco['hora']:%H:%M:%S})"

        linhas = [cabecalho] + (linhas or ["Todos os LEDs desligados"]) + linhas_do_bloco(bloco)

    if linhas:

        enviar_telegram("\n".join(linhas))

# ---------------------------------------------------------------------------

# DETECÇÃO

# ---------------------------------------------------------------------------

def capturar_audio():
    gravacao = sd.rec(
        int(DURACAO_SEGUNDOS * TAXA_AMOSTRAGEM),
        samplerate=TAXA_AMOSTRAGEM,
        channels=1,
        dtype="float32",
        device=1
    )
    sd.wait()
    return np.reshape(gravacao, -1)

def detectar_sons(probabilidades, nomes, mapa):

    """

    Devolve {cor: [(nome_da_classe, porcentagem, [rótulos das regras que ela passou])]}

    só com as classes que passaram do limiar neste frame, da mais provável para a menos.

    """

    por_cor = {cor: {} for cor in CORES}

    for indice, posicoes in mapa.items():

        porcentagem = probabilidades[indice] * 100

        for posicao in posicoes:

            regra = REGRAS[posicao]

            if porcentagem >= regra["limiar"]:

                _, rotulos = por_cor[regra["cor"]].setdefault(indice, (porcentagem, []))

                rotulos.append(regra["rotulo"])

    resultado = {}

    for cor, classes in por_cor.items():

        sons = [(nomes[i], pct, rotulos) for i, (pct, rotulos) in classes.items()]

        sons.sort(key=lambda s: s[1], reverse=True)

        resultado[cor] = sons

    return resultado

def ligar_led(cor):

    led_ligado[cor] = True

    inicio_led[cor] = time.time()

def desligar_led(cor):

    """Desliga o LED e devolve por quantos segundos ele ficou ligado."""

    led_ligado[cor] = False

    return time.time() - inicio_led[cor]

def atualizar_leds(sons_por_cor):

    """

    Regras do LED:

    - desligado: liga depois de N frames seguidos com som acima do limiar

      (azul e vermelha N=2, amarela e verde N=1);

    - ligado: continua ligado enquanto o som aparecer; no primeiro frame sem som, desliga.

    Devolve (cores que desligaram neste frame, eventos para o relatório).

    """

    desligados = []

    eventos = []

    for cor, config in CORES.items():

        sons = sons_por_cor[cor]

        if not sons:

            if 0 < contagem_deteccao[cor] < config["frames"] and not led_ligado[cor]:

                eventos.append({"cor": cor, "tipo": "nao_confirmada"})

            contagem_deteccao[cor] = 0

            if led_ligado[cor]:

                duracao = desligar_led(cor)

                desligados.append(cor)

                eventos.append({"cor": cor, "tipo": "desligada", "duracao": duracao})

            continue

        contagem_deteccao[cor] += 1

        if led_ligado[cor]:

            eventos.append({"cor": cor, "tipo": "ativa", "sons": sons})

        elif contagem_deteccao[cor] >= config["frames"]:

            ligar_led(cor)

            eventos.append({"cor": cor, "tipo": "acionada", "sons": sons})

        else:

            # ainda esperando confirmação (ex.: azul e vermelha precisam de 2 frames)

            eventos.append({"cor": cor, "tipo": "primeiro_frame", "sons": sons,

                            "n": contagem_deteccao[cor], "total": config["frames"]})

    return desligados, eventos

# ---------------------------------------------------------------------------

# SAÍDA NO TERMINAL

# ---------------------------------------------------------------------------

def mostrar_status_dos_leds(sons_por_cor):

    """Mostra os LEDs acesos com os sons e as probabilidades do frame atual."""

    acesos = [cor for cor in CORES if led_ligado[cor]]

    print("\n" + "=" * 50)

    print("💡 STATUS DOS LEDs (simulação):")

    if not acesos:

        print("   Todos os LEDs desligados")

    for cor in acesos:

        config = CORES[cor]

        print(f"{config['ansi']}{config['emoji']} GPIO: ON | {config['nome']} ({cor.upper()})\033[0m")

        for nome, porcentagem, rotulos in sons_por_cor[cor]:

            print(f"{config['ansi']}      {nome}: {porcentagem:.1f}%\033[0m")

    print("=" * 50 + "\n")

def mostrar_classes_do_bloco(bloco):

    """Mostra no terminal, a cada bloco, as classes e probabilidades (top 5 + monitoradas)."""

    print("🎧 " + "\n".join(linhas_do_bloco(bloco)))

# ---------------------------------------------------------------------------

# BLOCOS: guardar e salvar no relatório

# ---------------------------------------------------------------------------

def guardar_bloco(numero, probabilidades, nomes, mapa):

    """Guarda os dados do bloco na memória, para dar para salvá-lo no relatório depois."""

    top5 = [(nomes[i], probabilidades[i] * 100) for i in np.argsort(probabilidades)[::-1][:5]]

    monitoradas = [(nomes[i], probabilidades[i] * 100, [REGRAS[p]["rotulo"] for p in posicoes])

                   for i, posicoes in mapa.items() if probabilidades[i] * 100 >= 1.0]

    monitoradas.sort(key=lambda m: m[1], reverse=True)

    bloco = {

        "numero": numero,

        "hora": datetime.now(),

        "leds": [],  # preenchido depois que os LEDs são atualizados

        "top5": top5,

        "monitoradas": monitoradas,

        "monitoramento_adicional": [],

    }

    blocos_recentes.append(bloco)

    return bloco

def linhas_do_bloco(bloco):

    """Top 5 do YAMNet e classes monitoradas com 1% ou mais, em linhas de texto (terminal e Telegram)."""

    linhas = ["Top 5 classes do YAMNet:"]

    linhas += [f"  - {nome}: {pct:.1f}%" for nome, pct in bloco["top5"]]

    linhas.append("Classes monitoradas com 1% ou mais:")

    if not bloco["monitoradas"]:

        linhas.append("  (nenhuma)")

    linhas += [f"  - {nome}: {pct:.1f}% [{' + '.join(rotulos)}]"

               for nome, pct, rotulos in bloco["monitoradas"]]

    linhas.append(
        f"Monitoramento adicional ({MONITORAMENTO_RELATORIO['limiar']:.1f}% ou mais):"
    )
    if bloco["monitoramento_adicional"]:
        linhas += [
            f"  - {nome}: {pct:.1f}%"
            for nome, pct in bloco["monitoramento_adicional"]
        ]
    else:
        linhas.append("  (nenhuma)")

    return linhas

def salvar_bloco(numero=None):

    """Escreve no relatório um bloco guardado (o último, se nenhum número for dado)."""

    blocos = list(blocos_recentes)

    if not blocos:

        print("⚠️ Ainda não há nenhum bloco para salvar.")

        return

    if numero is None:

        bloco = blocos[-1]

    else:

        achados = [b for b in blocos if b["numero"] == numero]

        if not achados:

            print(f"⚠️ Bloco #{numero} não está mais guardado (ficam os últimos {blocos_recentes.maxlen}).")

            return

        bloco = achados[0]

    leds = ", ".join(f"{CORES[c]['emoji']} {CORES[c]['led']}" for c in bloco["leds"]) or "nenhum"

    escrever_relatorio(f"### 💾 Bloco #{bloco['numero']} - salvo manualmente\n")

    escrever_relatorio(f"**Capturado às:** {bloco['hora']:%H:%M:%S}\n")

    escrever_relatorio(f"**LEDs ligados:** {leds}\n")

    escrever_relatorio("**Top 5 do YAMNet**\n")

    escrever_relatorio("| Classe | Probabilidade |\n|---|---|")

    for nome, pct in bloco["top5"]:

        escrever_relatorio(f"| {nome} | {pct:.1f}% |")

    escrever_relatorio("\n**Classes monitoradas com 1% ou mais**\n")

    if bloco["monitoradas"]:

        escrever_relatorio("| Classe | Probabilidade | Regra |\n|---|---|---|")

        for nome, pct, rotulos in bloco["monitoradas"]:

            escrever_relatorio(f"| {nome} | {pct:.1f}% | {' + '.join(rotulos)} |")

        escrever_relatorio("")

    else:

        escrever_relatorio("Nenhuma.\n")

    escrever_relatorio(
        f"\\n**Monitoramento adicional "
        f"({MONITORAMENTO_RELATORIO['limiar']:.1f}% ou mais)**\\n"
    )
    if bloco["monitoramento_adicional"]:
        escrever_relatorio("| Classe | Probabilidade |\\n|---|---|")
        for nome, pct in bloco["monitoramento_adicional"]:
            escrever_relatorio(f"| {nome} | {pct:.1f}% |")
        escrever_relatorio("")
    else:
        escrever_relatorio("Nenhuma.\\n")

    print(f"💾 Bloco #{bloco['numero']} salvo no relatório.")

def escutar_teclado():

    """

    Roda numa thread à parte, esperando você digitar no terminal:

      Enter           -> salva o último bloco processado

      número + Enter  -> salva aquele bloco (o número aparece no topo de cada bloco)

    """

    while True:

        try:

            texto = input().strip()

        except EOFError:

            return

        if texto == "":

            salvar_bloco()

        elif texto.isdigit():

            salvar_bloco(int(texto))

        else:

            print("Digite só Enter (salva o último bloco) ou o número do bloco e Enter.")

# ---------------------------------------------------------------------------

# LOOP PRINCIPAL

# ---------------------------------------------------------------------------

def processar_frame(probabilidades, nomes, mapa):

    global contador_blocos

    contador_blocos += 1

    bloco = guardar_bloco(contador_blocos, probabilidades, nomes, mapa)
    bloco["monitoramento_adicional"] = detectar_classes_adicionais(probabilidades, nomes)

    sons_por_cor = detectar_sons(probabilidades, nomes, mapa)

    desligados, eventos = atualizar_leds(sons_por_cor)

    bloco["leds"] = [cor for cor in CORES if led_ligado[cor]]

    registrar_eventos(bloco, eventos)            # relatório: eventos dos LEDs
    registrar_monitoramento_adicional(bloco)      # registro independente dos LEDs

    avisar_estado_dos_leds(desligados, bloco)    # Telegram

    mostrar_status_dos_leds(sons_por_cor)        # terminal: tudo

    mostrar_classes_do_bloco(bloco)

def gravar_e_analisar_audio(modelo, nomes, mapa):

    print(f"\n🎤 Bloco #{contador_blocos + 1} - {datetime.now():%H:%M:%S} - capturando áudio ({DURACAO_SEGUNDOS}s)...")

    audio = capturar_audio()

    pontuacoes, _, _ = modelo(audio)

    probabilidades = np.mean(pontuacoes, axis=0)

    processar_frame(probabilidades, nomes, mapa)

def main():

    iniciar_estado()

    modelo = carregar_modelo()

    nomes = carregar_nomes_das_classes(modelo)

    mapa = montar_mapa_de_classes(nomes)

    mostrar_classes_por_regra(nomes, mapa)

    caminho = abrir_relatorio()

    print(f"📝 Relatório sendo gravado em: {caminho}\n")

    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:

        print("⚠️ TELEGRAM_TOKEN / TELEGRAM_CHAT_ID não definidos: sem notificações no Telegram.\n")

    print("🟢 Sistema iniciado. Ctrl+C para encerrar.")

    print("💾 Para salvar um bloco no relatório: Enter (último bloco) ou número do bloco + Enter.\n")

    threading.Thread(target=escutar_teclado, daemon=True).start()

    try:

        while True:

            gravar_e_analisar_audio(modelo, nomes, mapa)

            print("-" * 50)

    except KeyboardInterrupt:

        print("\n🛑 Sistema encerrado.")

    finally:

        fechar_relatorio()

# ---------------------------------------------------------------------------

# CORES E REGRAS

# ---------------------------------------------------------------------------

# CORES: o que é comum a cada LED.

#   frames   : frames de 1,5 s seguidos acima do limiar para LIGAR o LED (anti falso positivo).

#              Depois de ligado, o LED fica ligado enquanto o som continuar e desliga quando some.

#   led      : nome da cor usado nas mensagens do Telegram.

CORES = {

    "azul": {

        "nome": "Choro", "led": "azul", "emoji": "🟦", "ansi": "\033[94m",

        "frames": 2,

    },

    "vermelha": {

        "nome": "Alerta máximo (emergência real)", "led": "vermelho", "emoji": "🟥", "ansi": "\033[91m",

        "frames": 2,

    },

    "amarela": {

        "nome": "Atenção da casa", "led": "amarelo", "emoji": "🟨", "ansi": "\033[93m",

        "frames": 1,

    },

    "verde": {

        "nome": "Alertas do celular / alarmes", "led": "verde", "emoji": "🟩", "ansi": "\033[92m",

        "frames": 1,

    },

}

# REGRAS: classes e limiar de confiança. A amarela tem duas regras (batidas e campainha)

# que acendem o mesmo LED: as batidas precisam de limiar mais alto que a campainha.

# Tudo em minúsculo. Basta o nome da classe da YAMNet conter a palavra.

REGRAS = [

    {

        "cor": "vermelha", "rotulo": "Alerta máximo", "limiar": 12.0,

        "palavras": ["siren", "civil defense", "fire alarm", "smoke detector",

                     "police car (siren)", "ambulance (siren)", "fire engine (siren)",

                     "emergency vehicle", "smoke alarm"],

    },

    {

        "cor": "azul", "rotulo": "Choro", "limiar": 20.0,

        "palavras": ["crying", "sobbing", "baby cry", "whimper", "whimper (dog)"],

    },

    {
    
            "cor": "azul", "rotulo": "Choro", "limiar": 1.5,
    
            "palavras": ["whimper (dog)"],
    
        },

    {

        "cor": "verde", "rotulo": "Celular/alarmes", "limiar": 6.5,

        "palavras": ["telephone", "ringtone", "telephone bell ringing"],

    },

    {

        "cor": "amarela", "rotulo": "Batidas", "limiar": 20.0,

        "palavras": ["doorbell", "ding-dong", "knock"],

    },

    {

        "cor": "amarela", "rotulo": "Campainha", "limiar": 10.0,

        "palavras": ["doorbell", "ding-dong", "buzzer"],

    },

 ]

# MONITORAMENTO INDEPENDENTE DO LED:
# Toda classe cujo nome contenha uma destas palavras-chave será registrada
# automaticamente no relatório quando atingir o limiar abaixo, mesmo que
# o LED correspondente não seja acionado.
#
# Altere "limiar" e a lista "palavras" conforme o teste.
# As palavras são procuradas dentro do nome das classes do YAMNet (sem diferenciar maiúsculas).
MONITORAMENTO_RELATORIO = {
    "limiar": 1.0,
    "palavras": [
        "siren", "civil defense", "fire alarm", "smoke detector", "police car (siren)", "ambulance (siren)", "fire engine (siren)", "emergency vehicle", "smoke alarm",
    ],
}

if __name__ == "__main__":

    main()