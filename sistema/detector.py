"""
LUMNA - captura do microfone, YAMNet e lógica de acionamento dos alertas.

Fluxo de cada bloco de 1,5 s:
  microfone -> YAMNet (521 probabilidades, média das janelas internas)
  -> cada regra compara as suas classes com o seu limiar
  -> confirmação: a categoria precisa aparecer em N blocos SEGUIDOS para ligar
     (choro e emergência: 2 blocos; porta, celular e buzzer: 1 bloco)
  -> LED liga + notificação no Telegram (uma por acionamento; depois que o LED
     apaga, só notifica de novo passado o cooldown da categoria)
  -> enquanto o som continua, o LED continua aceso
  -> quando o som para, o LED fica aceso mais X segundos (tempo de cada
     categoria, ajustável no site) e então apaga.

O áudio é processado só na memória e descartado: nada é gravado em disco
nem enviado para a internet.
"""

import collections
import csv
import io
import logging
import os
import queue
import threading
import time
import wave
from datetime import datetime

import numpy as np

from configuracao import CATEGORIAS, CATEGORIAS_POR_ID, PASTA_BASE
import telegram_bot

log = logging.getLogger("lumna.detector")

URL_MODELO = "https://www.kaggle.com/models/google/yamnet/TensorFlow2/yamnet/1"
TAXA_AMOSTRAGEM = 16000
DURACAO_BLOCO_S = 1.5

# O modelo é baixado só na PRIMEIRA vez e fica guardado nesta pasta.
# Depois disso o sistema funciona sem internet.
os.environ.setdefault("TFHUB_CACHE_DIR", os.path.join(PASTA_BASE, "modelo_cache"))


# Sinal de vida: o sistema só se considera "ouvindo" se analisou um bloco há pouco
# e se o microfone não está totalmente mudo (ex.: transmissor sem fio sem bateria,
# que manda silêncio absoluto). Uma casa silenciosa ainda tem ruído de fundo acima disso.
BLOCO_ATRASADO_S = 10
NIVEL_MUDO = 2            # na escala 0-100 do site (cerca de -59 dB)
MUDO_POR_S = 120


def converter_taxa(audio, taxa_origem, taxa_destino):
    """
    Converte a taxa de amostragem (ex.: 48 kHz -> 16 kHz) com filtro passa-baixa.
    Sem o filtro, os sons agudos acima de 8 kHz "dobram" para dentro da faixa
    que o YAMNet analisa (aliasing) e viram ruído que atrapalha o reconhecimento.
    """
    if taxa_origem == taxa_destino:
        return audio.astype(np.float32)
    corte = 0.9 * min(taxa_origem, taxa_destino) / 2 / taxa_origem   # frequência de corte normalizada
    n = np.arange(-64, 65)
    filtro = 2 * corte * np.sinc(2 * corte * n) * np.blackman(len(n))
    filtro /= filtro.sum()
    filtrado = np.convolve(audio, filtro, mode="same")
    n_saida = int(round(len(audio) * taxa_destino / taxa_origem))
    posicoes = np.arange(n_saida) * (taxa_origem / taxa_destino)
    return np.interp(posicoes, np.arange(len(filtrado)), filtrado).astype(np.float32)


class Detector:
    def __init__(self, config):
        self.config = config
        self.trava = threading.Lock()
        self.estado = {
            c["id"]: {"contagem": 0, "ligado": False, "inicio": 0.0, "ultimo_som": 0.0, "sons": [],
                       "desligou_em": None}
            for c in CATEGORIAS
        }
        self.historico = collections.deque(maxlen=60)
        self.status = {
            "fase": "iniciando",      # iniciando | carregando_modelo | ouvindo | erro
            "erro": "",
            "blocos": 0,
            "ultimo_bloco": None,
            "ouvindo_agora": [],       # top 3 classes do último bloco (só para diagnóstico no site)
            "microfone_nome": "",
            "nivel": 0,                # volume do último bloco, 0 a 100 (para conferir o microfone pelo site)
        }
        self.modelo = None
        self.nomes = []
        self.mapa = {}
        self._taxa_por_dispositivo = {}
        self._fluxo = None
        self._fluxo_disp = "nenhum"
        self._fila = None
        self._sobra = None
        self.escuta = collections.deque(maxlen=6)   # ~9 s de áudio, só na memória
        self._ultimo_som = time.time()               # última vez que o microfone captou algo

    # ------------------------------------------------------------------
    # MODELO
    # ------------------------------------------------------------------
    def carregar_modelo(self):
        self.status["fase"] = "carregando_modelo"
        log.info("Carregando o modelo YAMNet (na primeira vez ele é baixado da internet)...")
        import tensorflow_hub as hub   # import aqui: o site já funciona enquanto o TensorFlow carrega
        self.modelo = hub.load(URL_MODELO)
        caminho_csv = self.modelo.class_map_path().numpy()
        if isinstance(caminho_csv, bytes):
            caminho_csv = caminho_csv.decode("utf-8")
        with open(caminho_csv, "r", encoding="utf-8") as arquivo:
            leitor = csv.reader(arquivo)
            next(leitor)
            self.nomes = [linha[2] for linha in leitor]
        self.montar_mapa()
        log.info("Modelo carregado: %d classes.", len(self.nomes))

    def montar_mapa(self):
        """Descobre uma vez só quais índices do YAMNet pertencem a cada regra de cada categoria."""
        self.mapa = {}   # indice -> [(id_categoria, limiar, rotulo)]
        for indice, nome in enumerate(self.nomes):
            nome_lower = nome.lower()
            for cat in CATEGORIAS:
                for regra in cat["regras"]:
                    if any(p in nome_lower for p in regra["palavras"]) and \
                            not any(nome_lower == x for x in regra.get("excluir", [])):
                        self.mapa.setdefault(indice, []).append((cat["id"], regra["limiar"], regra["rotulo"]))
        for cat in CATEGORIAS:
            classes = sorted({self.nomes[i] for i, rs in self.mapa.items() if any(r[0] == cat["id"] for r in rs)})
            log.info("  %s %s: %s", cat["icone"], cat["nome"], ", ".join(classes) or "NENHUMA CLASSE (confira as palavras)")

    # ------------------------------------------------------------------
    # MICROFONE
    # ------------------------------------------------------------------
    def _escolher_dispositivo(self, sd):
        """
        Usa o microfone escolhido no site. Se nenhum foi escolhido, procura
        sozinho um microfone USB (o Raspberry Pi 3 não tem microfone próprio).
        """
        escolhido = self.config.get("microfone")
        if escolhido is not None:
            return escolhido
        if "auto" not in self._taxa_por_dispositivo:
            auto = None
            for i, d in enumerate(sd.query_devices()):
                if d.get("max_input_channels", 0) > 0 and "usb" in d["name"].lower():
                    auto = i
                    log.info("Microfone USB encontrado automaticamente: %s", d["name"])
                    break
            self._taxa_por_dispositivo["auto"] = auto
        return self._taxa_por_dispositivo["auto"]

    def _config_do_dispositivo(self, sd, dispositivo):
        """
        Descobre quantos canais usar e a taxa de amostragem.
        - Kits de lapela com 2 microfones costumam aparecer como UM dispositivo
          estéreo: cada microfone é um canal. Gravamos os dois.
        - Muitos microfones USB não aceitam 16 kHz direto: nesse caso grava na
          taxa deles e converte.
        """
        if dispositivo in self._taxa_por_dispositivo:
            return self._taxa_por_dispositivo[dispositivo]
        info = sd.query_devices(dispositivo, "input")
        canais = max(1, min(2, int(info.get("max_input_channels", 1))))
        try:
            sd.check_input_settings(device=dispositivo, samplerate=TAXA_AMOSTRAGEM, channels=canais, dtype="float32")
            taxa = TAXA_AMOSTRAGEM
        except Exception:
            taxa = int(info["default_samplerate"])
            log.info("O microfone não aceita 16 kHz; gravando a %d Hz e convertendo.", taxa)
        log.info("Microfone: %s (%d canal/canais, %d Hz)", info["name"], canais, taxa)
        self._taxa_por_dispositivo[dispositivo] = (taxa, canais, info["name"])
        return self._taxa_por_dispositivo[dispositivo]

    def _fechar_fluxo(self):
        if self._fluxo is not None:
            try:
                self._fluxo.stop()
                self._fluxo.close()
            except Exception:
                pass
        self._fluxo = None
        self._fluxo_disp = "nenhum"

    def _abrir_fluxo(self, sd, dispositivo, taxa, canais):
        """
        Grava SEM PAUSAS: o microfone fica aberto o tempo todo e cada pedaço de
        áudio que chega vai para uma fila. Antes, o sistema gravava 1,5 s, parava
        para analisar e só depois gravava de novo; no Raspberry Pi 3 a análise é
        lenta, então partes do som eram perdidas entre um bloco e outro.
        """
        self._fechar_fluxo()
        self._fila = queue.Queue()

        def ao_chegar(dados, _frames, _tempo, situacao):
            if situacao.input_overflow:
                self.status["avisos_audio"] = self.status.get("avisos_audio", 0) + 1
            self._fila.put(dados.copy())

        self._fluxo = sd.InputStream(samplerate=taxa, channels=canais, dtype="float32",
                                     device=dispositivo, callback=ao_chegar)
        self._fluxo.start()
        self._fluxo_disp = dispositivo
        self._sobra = np.zeros((0, canais), dtype=np.float32)

    def capturar_audio(self):
        import sounddevice as sd
        dispositivo = self._escolher_dispositivo(sd)
        taxa, canais, nome = self._config_do_dispositivo(sd, dispositivo)
        if self._fluxo is None or self._fluxo_disp != dispositivo:
            self._abrir_fluxo(sd, dispositivo, taxa, canais)

        necessario = int(DURACAO_BLOCO_S * taxa)
        pedacos = [self._sobra]
        total = len(self._sobra)
        while total < necessario:
            pedaco = self._fila.get(timeout=5)   # sem áudio por 5 s = microfone com problema
            pedacos.append(pedaco)
            total += len(pedaco)
        gravacao = np.concatenate(pedacos)

        # Se a análise atrasou e acumulou áudio demais, descarta o mais antigo
        # para o sistema continuar reagindo ao som de AGORA.
        if len(gravacao) > 3 * necessario:
            self.status["blocos_descartados"] = self.status.get("blocos_descartados", 0) + 1
            gravacao = gravacao[-necessario:]
        self._sobra = gravacao[necessario:]
        gravacao = gravacao[:necessario]

        # Com 2 microfones: usa, a cada bloco, o canal que captou mais som
        # (o microfone mais perto da fonte). Assim nenhum dos dois é ignorado.
        energia = np.sqrt(np.mean(np.square(gravacao), axis=0))
        canal = int(np.argmax(energia))
        audio = np.ascontiguousarray(gravacao[:, canal])

        if taxa != TAXA_AMOSTRAGEM:
            audio = converter_taxa(audio, taxa, TAXA_AMOSTRAGEM)

        # Ganho escolhido no site (para microfones que captam baixo demais)
        ganho = float(self.config.get("ganho_mic") or 1)
        if ganho != 1:
            audio = audio * ganho
        saturado = float(np.mean(np.abs(audio) >= 0.99))
        audio = np.clip(audio, -1.0, 1.0).astype(np.float32)

        db = 20 * np.log10(float(np.sqrt(np.mean(np.square(audio)))) + 1e-9)
        self.status["microfone_nome"] = nome + (f" (microfone {canal + 1} de {canais})" if canais > 1 else "")
        self.status["microfone_taxa"] = taxa
        self.status["nivel"] = int(np.clip((db + 60) / 60 * 100, 0, 100))   # -60 dB..0 dB -> 0..100
        self.status["saturado"] = saturado > 0.001
        if self.status["nivel"] > NIVEL_MUDO:
            self._ultimo_som = time.time()
        self.escuta.append(audio)    # últimos segundos, só na memória, para o botão "Ouvir" do site
        return audio

    def problema_de_escuta(self):
        """Devolve None se está tudo bem, ou um texto explicando por que o sistema não está ouvindo."""
        agora = time.time()
        if self.status["fase"] == "carregando_modelo" or self.status["fase"] == "iniciando":
            return None
        if self.status["fase"] == "erro":
            return self.status.get("erro") or "erro no reconhecimento"
        ultimo = self.status.get("ultimo_bloco")
        if not ultimo or agora - ultimo > BLOCO_ATRASADO_S:
            return "nenhum som está sendo analisado"
        if agora - self._ultimo_som > MUDO_POR_S:
            return "o microfone não capta nenhum som há mais de 2 minutos (sem bateria ou desconectado?)"
        return None

    def esta_ouvindo(self):
        return self.status["fase"] == "ouvindo" and self.problema_de_escuta() is None

    def gravacao_de_teste_wav(self):
        """Últimos segundos captados (já como o YAMNet recebe), em WAV. Nada é salvo em disco."""
        if not self.escuta:
            return None
        audio = np.concatenate(list(self.escuta))
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        saida = io.BytesIO()
        with wave.open(saida, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(TAXA_AMOSTRAGEM)
            w.writeframes(pcm)
        return saida.getvalue()

    @staticmethod
    def listar_microfones():
        try:
            import sounddevice as sd
            dispositivos = sd.query_devices()
        except Exception as e:
            log.warning("Não foi possível listar os microfones: %s", e)
            return []
        return [{"indice": i, "nome": d["name"]}
                for i, d in enumerate(dispositivos) if d.get("max_input_channels", 0) > 0]

    # ------------------------------------------------------------------
    # LÓGICA DE DETECÇÃO
    # ------------------------------------------------------------------
    def detectar(self, probabilidades):
        """Devolve {id_categoria: [(classe, %, rótulo)]} só com o que passou do limiar neste bloco."""
        por_cat = {c["id"]: {} for c in CATEGORIAS}
        for indice, regras in self.mapa.items():
            pct = float(probabilidades[indice]) * 100
            for cid, limiar, rotulo in regras:
                if pct >= limiar:
                    por_cat[cid].setdefault(indice, (self.nomes[indice], round(pct, 1), rotulo))
        return {cid: sorted(sons.values(), key=lambda s: s[1], reverse=True) for cid, sons in por_cat.items()}

    def processar_bloco(self, probabilidades, agora=None):
        """Atualiza o estado de cada categoria a partir das probabilidades de um bloco."""
        agora = time.time() if agora is None else agora
        sons_por_cat = self.detectar(probabilidades)
        prefs = self.config.todas_categorias()
        acionadas = []
        notificar = []

        with self.trava:
            for cat in CATEGORIAS:
                cid = cat["id"]
                est = self.estado[cid]
                p = prefs[cid]

                if not p["ativa"]:
                    est["contagem"] = 0
                    if est["ligado"]:
                        self._desligar(cid, agora, "categoria desativada")
                    continue

                sons = sons_por_cat[cid]
                if sons:
                    est["contagem"] += 1
                    est["sons"] = sons
                    if est["ligado"]:
                        est["ultimo_som"] = agora           # som continua: renova o tempo aceso
                    elif est["contagem"] >= cat["frames"]:
                        est["ligado"] = True
                        est["inicio"] = agora
                        est["ultimo_som"] = agora
                        est["contagem"] = 0
                        acionadas.append(cid)
                        # Telegram: só avisa de novo se o LED ficou apagado por pelo menos
                        # o cooldown da categoria (ex.: choro 2 min, emergência 1 min).
                        apagado_ha = None if est["desligou_em"] is None else agora - est["desligou_em"]
                        if apagado_ha is None or apagado_ha >= cat["cooldown_s"]:
                            notificar.append(cid)
                        else:
                            log.info("%s: sem notificação (apagou há só %.0f s; cooldown %d s).",
                                     cat["nome"], apagado_ha, cat["cooldown_s"])
                        self.historico.appendleft({
                            "categoria": cid, "inicio": agora, "fim": None,
                            "sons": [s[0] for s in sons[:3]],
                        })
                        log.info("%s ACIONADA: %s", cat["nome"], ", ".join(f"{s[0]} {s[1]}%" for s in sons[:3]))
                else:
                    est["contagem"] = 0

                if est["ligado"] and agora - est["ultimo_som"] > p["duracao_s"]:
                    self._desligar(cid, agora, "tempo esgotado")

            self.status["blocos"] += 1
            self.status["ultimo_bloco"] = agora
            ordem = np.argsort(probabilidades)[::-1][:3]
            self.status["ouvindo_agora"] = [(self.nomes[i], round(float(probabilidades[i]) * 100, 1)) for i in ordem]

        for cid in notificar:
            self._notificar(cid)
        return acionadas

    def _desligar(self, cid, agora, motivo):
        est = self.estado[cid]
        est["ligado"] = False
        est["contagem"] = 0
        est["desligou_em"] = agora
        for item in self.historico:
            if item["categoria"] == cid and item["fim"] is None:
                item["fim"] = agora
                break
        log.info("%s apagou (%s, ficou %.0f s aceso).", CATEGORIAS_POR_ID[cid]["nome"], motivo, agora - est["inicio"])

    def verificar_tempos(self, agora=None):
        """Apaga as categorias cujo tempo acabou (chamado também fora do ciclo do microfone)."""
        agora = time.time() if agora is None else agora
        prefs = self.config.todas_categorias()
        with self.trava:
            for cid, est in self.estado.items():
                if est["ligado"] and (not prefs[cid]["ativa"] or agora - est["ultimo_som"] > prefs[cid]["duracao_s"]):
                    self._desligar(cid, agora, "tempo esgotado" if prefs[cid]["ativa"] else "categoria desativada")

    def alertas_acesos(self):
        """Lista para o controlador dos LEDs: [(prioridade, id, cor, ms_restantes)]."""
        agora = time.time()
        self.verificar_tempos(agora)
        prefs = self.config.todas_categorias()
        saida = []
        with self.trava:
            for cat in CATEGORIAS:
                est = self.estado[cat["id"]]
                if est["ligado"]:
                    p = prefs[cat["id"]]
                    restante = p["duracao_s"] - (agora - est["ultimo_som"])
                    if restante > 0:
                        saida.append((cat["prioridade"], cat["id"], p["cor"], int(restante * 1000)))
        return saida

    def _notificar(self, cid):
        if not self.config.get("telegram_ativo"):
            return
        token = self.config.token_telegram()
        chat_id = self.config.chat_id_telegram()
        if token and chat_id:
            texto = f"{CATEGORIAS_POR_ID[cid]['mensagem']}\n🕒 {datetime.now():%d/%m/%Y %H:%M:%S}"
            telegram_bot.enviar_em_segundo_plano(token, chat_id, texto)

    # ------------------------------------------------------------------
    # LAÇO PRINCIPAL
    # ------------------------------------------------------------------
    def rodar(self):
        while self.modelo is None:
            try:
                self.carregar_modelo()
            except Exception as e:
                self.status.update(fase="erro", erro=f"Não foi possível carregar o modelo YAMNet: {e}")
                log.error(self.status["erro"])
                time.sleep(30)

        falhas_seguidas = 0
        self.status.update(fase="ouvindo", erro="")
        log.info("🟢 Sistema ouvindo o ambiente.")
        while True:
            try:
                audio = self.capturar_audio()
                inicio = time.time()
                pontuacoes, _, _ = self.modelo(audio)
                self.status["tempo_analise_s"] = round(time.time() - inicio, 2)
                probabilidades = np.mean(pontuacoes, axis=0)
                self.processar_bloco(probabilidades)
                if falhas_seguidas:
                    self.status.update(fase="ouvindo", erro="")
                falhas_seguidas = 0
            except Exception as e:
                falhas_seguidas += 1
                self._taxa_por_dispositivo.clear()
                self._fechar_fluxo()
                self.status.update(fase="erro", erro=f"Problema com o microfone: {e}")
                log.error("Erro na captura/análise (%d): %s", falhas_seguidas, e)
                time.sleep(min(5 * falhas_seguidas, 30))
