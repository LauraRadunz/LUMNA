"""
LUMNA - categorias de alerta e configurações do usuário.

Aqui ficam:
  - as CATEGORIAS (regras calibradas nos testes: classes do YAMNet, limiares,
    frames de confirmação) e os valores padrão de cor e de tempo aceso;
  - a leitura e a gravação das preferências que o usuário muda pelo site
    (dados/config.json);
  - o token do Telegram, guardado SEPARADO em dados/segredos.json, com
    permissão só para o dono do arquivo (nunca fica escrito no código).
"""

import json
import os
import re
import threading

PASTA_BASE = os.path.dirname(os.path.abspath(__file__))
PASTA_DADOS = os.path.join(PASTA_BASE, "dados")
ARQUIVO_CONFIG = os.path.join(PASTA_DADOS, "config.json")
ARQUIVO_SEGREDOS = os.path.join(PASTA_DADOS, "segredos.json")

# ---------------------------------------------------------------------------
# CATEGORIAS
# ---------------------------------------------------------------------------
# Cada categoria tem uma ou mais REGRAS. Uma regra é: "se alguma classe do
# YAMNet cujo nome contém uma destas palavras passar deste limiar (%), a
# categoria foi detectada neste bloco de 1,5 s".
#
#   frames     : blocos seguidos com detecção para LIGAR o LED (anti falso positivo)
#   duracao_s  : quanto tempo o LED continua aceso DEPOIS que o som parou
#                (padrão; o usuário pode mudar no site)
#   cor        : cor padrão do LED (o usuário pode mudar no site)
#   cooldown_s : depois que o LED APAGA, quanto tempo esperar antes de mandar
#                outra notificação no Telegram para a mesma categoria. Enquanto o
#                LED continua aceso, nunca manda notificação repetida.
#   prioridade : ordem em que as cores se revezam na fita quando há mais de
#                um alerta ao mesmo tempo (1 = primeiro)
#
# As palavras são comparadas em minúsculo com o nome das 521 classes do YAMNet.
CATEGORIAS = [
    {
        "id": "emergencia",
        "nome": "Emergência",
        "descricao": "Sirenes (polícia, ambulância, bombeiros), alarme de incêndio e detector de fumaça.",
        "icone": "🚨",
        "cor": "#FF0000",
        "duracao_s": 120,       # 2 minutos
        "frames": 2,
        "prioridade": 1,
        "cooldown_s": 60,
        "mensagem": "🚨 EMERGÊNCIA: sirene ou alarme de incêndio detectado!",
        "regras": [
            {"rotulo": "Alerta máximo", "limiar": 12.0,
             "palavras": ["siren", "civil defense", "fire alarm", "smoke detector",
                          "police car (siren)", "ambulance (siren)", "fire engine (siren)",
                          "emergency vehicle", "smoke alarm"]},
        ],
    },
    {
        "id": "choro",
        "nome": "Choro",
        "descricao": "Choro de bebê ou de pessoa, soluços e gemidos de choro.",
        "icone": "👶",
        "cor": "#0000FF",
        "duracao_s": 10,
        "frames": 2,
        "prioridade": 2,
        "cooldown_s": 120,
        "mensagem": "👶 AVISO: possível choro detectado!",
        "regras": [
            {"rotulo": "Choro", "limiar": 20.0,
             "palavras": ["crying", "sobbing", "baby cry", "whimper"],
             "excluir": ["whimper (dog)"]},   # o choro de cachorro tem categoria própria
        ],
    },
    {
        "id": "casa",
        "nome": "Porta e campainha",
        "descricao": "Campainha (ding-dong) e batidas na porta.",
        "icone": "🚪",
        "cor": "#FFB400",
        "duracao_s": 120,       # 2 minutos
        "frames": 1,
        "prioridade": 3,
        "cooldown_s": 10,
        "mensagem": "🚪 ATENÇÃO: campainha ou batida na porta!",
        "regras": [
            {"rotulo": "Batidas", "limiar": 20.0,
             "palavras": ["doorbell", "ding-dong", "knock"]},
            {"rotulo": "Campainha", "limiar": 10.0,
             "palavras": ["doorbell", "ding-dong"]},
        ],
    },
    {
        "id": "celular",
        "nome": "Celular e telefone",
        "descricao": "Toque de celular, telefone tocando e alarmes do celular.",
        "icone": "📱",
        "cor": "#00FF00",
        "duracao_s": 30,
        "frames": 1,
        "prioridade": 4,
        "cooldown_s": 10,
        "mensagem": "📱 AVISO: o telefone ou um alarme do celular está tocando!",
        "regras": [
            # 12% (antes 6,5%): elevado depois do teste do protótipo integrado,
            # em que 6,5% gerou acionamentos indevidos com o microfone de lapela.
            {"rotulo": "Celular/alarmes", "limiar": 12.0,
             "palavras": ["telephone", "ringtone", "telephone bell ringing"]},
        ],
    },
    {
        "id": "buzzer",
        "nome": "Buzzer e vibração",
        "descricao": "Som de buzzer (zumbido elétrico) e vibração de aparelhos, como o celular vibrando.",
        "icone": "📳",
        "cor": "#FF00FF",       # magenta: bem diferente de vermelho, azul, amarelo e verde
        "duracao_s": 30,
        "frames": 1,
        "prioridade": 5,
        "cooldown_s": 10,
        "mensagem": "📳 AVISO: buzzer ou vibração detectado!",
        "regras": [
            {"rotulo": "Buzzer", "limiar": 30.0, "palavras": ["buzzer"]},
        ],
    },
    {
        "id": "cachorro",
        "nome": "Choro de cachorro",
        "descricao": "Cachorro chorando ou ganindo. Vem desligado: ative se tiver cachorro em casa.",
        "icone": "🐕",
        "cor": "#00E5FF",       # ciano: diferente das outras cinco cores
        "ativa": False,         # desligada por padrão (nem toda casa tem cachorro)
        "duracao_s": 10,
        "frames": 2,
        "prioridade": 6,
        "cooldown_s": 120,
        "mensagem": "🐕 AVISO: possível choro de cachorro detectado!",
        "regras": [
            {"rotulo": "Choro de cachorro", "limiar": 2.0, "palavras": ["whimper (dog)"]},
        ],
    },
]

CATEGORIAS_POR_ID = {c["id"]: c for c in CATEGORIAS}

DURACAO_MIN_S = 3
DURACAO_MAX_S = 30 * 60

RE_COR = re.compile(r"^#[0-9A-Fa-f]{6}$")
MODOS_LUZ = ("revezar", "alternado")
GANHOS_MIC = (1, 2, 4, 8)
RE_TOKEN = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,50}$")

# ---------------------------------------------------------------------------
# CONFIGURAÇÕES DO USUÁRIO (mudam pelo site)
# ---------------------------------------------------------------------------

_trava = threading.Lock()


def _config_padrao():
    return {
        "categorias": {
            c["id"]: {"ativa": c.get("ativa", True), "cor": c["cor"], "duracao_s": c["duracao_s"]}
            for c in CATEGORIAS
        },
        # Como a fita mostra vários alertas ao mesmo tempo:
        #   "revezar"   -> a fita inteira troca de cor a cada 1 s
        #   "alternado" -> LEDs alternados ao longo da fita (amarelo, azul, amarelo, azul...)
        "modo_luz": "revezar",
        "microfone": None,          # None = microfone padrão do sistema
        # Multiplica o volume captado (1 = sem mudança). Útil quando o microfone
        # capta baixo demais e o YAMNet "acha" que é silêncio.
        "ganho_mic": 1,
        "telegram_ativo": True,
        "telegram_chat_id": None,
        "telegram_chat_nome": None,
        # Lista opcional de IPs dos ESP32. Vazia = envia por broadcast para a
        # rede local inteira (funciona com quantos ESP32 houver, sem configurar IP).
        "esp32_ips": [],
        "porta_udp_esp32": 4210,
    }


def _garantir_pasta():
    os.makedirs(PASTA_DADOS, exist_ok=True)
    try:
        os.chmod(PASTA_DADOS, 0o700)
    except OSError:
        pass


def _ler_json(caminho):
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _gravar_json(caminho, dados, privado=False):
    """Grava num arquivo temporário e troca de nome (não corrompe se faltar luz)."""
    _garantir_pasta()
    temporario = caminho + ".tmp"
    fd = os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if privado else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(temporario, caminho)
    if privado:
        os.chmod(caminho, 0o600)


class Configuracao:
    """Guarda as preferências em memória e no disco. Segura para várias threads."""

    def __init__(self):
        self._dados = _config_padrao()
        salvo = _ler_json(ARQUIVO_CONFIG)
        for chave, valor in salvo.items():
            if chave == "categorias" and isinstance(valor, dict):
                for cid, prefs in valor.items():
                    if cid in self._dados["categorias"] and isinstance(prefs, dict):
                        self._dados["categorias"][cid].update(prefs)
            elif chave in self._dados:
                self._dados[chave] = valor
        self._segredos = _ler_json(ARQUIVO_SEGREDOS)

    # ---------- leitura ----------
    def get(self, chave):
        with _trava:
            return self._dados.get(chave)

    def categoria(self, cid):
        with _trava:
            return dict(self._dados["categorias"][cid])

    def todas_categorias(self):
        with _trava:
            return {cid: dict(p) for cid, p in self._dados["categorias"].items()}

    # ---------- escrita ----------
    def _salvar(self):
        _gravar_json(ARQUIVO_CONFIG, self._dados)

    def definir(self, chave, valor):
        with _trava:
            self._dados[chave] = valor
            self._salvar()

    def atualizar_categoria(self, cid, ativa=None, cor=None, duracao_s=None):
        if cid not in CATEGORIAS_POR_ID:
            raise ValueError("Categoria desconhecida.")
        with _trava:
            prefs = self._dados["categorias"][cid]
            if ativa is not None:
                prefs["ativa"] = bool(ativa)
            if cor is not None:
                if not RE_COR.match(str(cor)):
                    raise ValueError("Cor inválida (use o formato #RRGGBB).")
                prefs["cor"] = str(cor).upper()
            if duracao_s is not None:
                d = int(duracao_s)
                if not DURACAO_MIN_S <= d <= DURACAO_MAX_S:
                    raise ValueError(f"O tempo deve ficar entre {DURACAO_MIN_S} s e {DURACAO_MAX_S // 60} min.")
                prefs["duracao_s"] = d
            self._salvar()
            return dict(prefs)

    def restaurar_categoria(self, cid):
        padrao = CATEGORIAS_POR_ID[cid]
        return self.atualizar_categoria(cid, ativa=padrao.get("ativa", True), cor=padrao["cor"],
                                        duracao_s=padrao["duracao_s"])

    # ---------- token do Telegram (segredo) ----------
    def token_telegram(self):
        """Token salvo pelo site. A variável de ambiente TELEGRAM_TOKEN, se existir, tem prioridade."""
        return os.getenv("TELEGRAM_TOKEN") or self._segredos.get("telegram_token") or ""

    def salvar_token(self, token):
        token = (token or "").strip()
        if not RE_TOKEN.match(token):
            raise ValueError("Isso não parece um token do Telegram. Ele tem o formato 123456789:ABCdef...")
        with _trava:
            self._segredos["telegram_token"] = token
            _gravar_json(ARQUIVO_SEGREDOS, self._segredos, privado=True)

    def remover_token(self):
        with _trava:
            self._segredos.pop("telegram_token", None)
            self._segredos.pop("telegram_bot", None)
            _gravar_json(ARQUIVO_SEGREDOS, self._segredos, privado=True)
            self._dados["telegram_chat_id"] = None
            self._dados["telegram_chat_nome"] = None
            self._salvar()

    def bot_info(self):
        return self._segredos.get("telegram_bot") or {}

    def salvar_bot_info(self, info):
        with _trava:
            self._segredos["telegram_bot"] = info
            _gravar_json(ARQUIVO_SEGREDOS, self._segredos, privado=True)

    def chat_id_telegram(self):
        return os.getenv("TELEGRAM_CHAT_ID") or self.get("telegram_chat_id")
