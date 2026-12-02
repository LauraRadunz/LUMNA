"""
LUMNA - site de configuração, servido pelo próprio Raspberry Pi na rede de casa.

Usa só a biblioteca padrão do Python (não precisa instalar nada).
Abra no celular ou computador conectado ao mesmo Wi-Fi:
    http://lumna.local:8080   (ou http://IP-DO-RASPBERRY:8080)

Segurança:
  - o token do Telegram NUNCA volta para o navegador (só os 4 últimos caracteres);
  - as ações (POST) só são aceitas em JSON, o que impede outras páginas abertas
    no navegador de mandar comandos para o LUMNA;
  - só os arquivos da pasta web/ são servidos; a pasta dados/ não fica acessível.
"""

import json
import logging
import os
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from configuracao import CATEGORIAS, CATEGORIAS_POR_ID, PASTA_BASE, RE_TOKEN, MODOS_LUZ, GANHOS_MIC
import telegram_bot

log = logging.getLogger("lumna.web")

PASTA_WEB = os.path.join(PASTA_BASE, "web")
ARQUIVOS_PUBLICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/logo.png": ("logo.png", "image/png"),
    "/favicon.ico": ("logo.png", "image/png"),
}
TAMANHO_MAX_CORPO = 10_000

# Comando para desligar o Raspberry. O instalar.sh dá permissão só para ele
# (arquivo /etc/sudoers.d/lumna), sem precisar de senha.
COMANDO_DESLIGAR = ["sudo", "-n", "/usr/bin/systemctl", "poweroff"]


def ip_local():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def criar_servidor(config, detector, leds, porta=8080):
    inicio_sistema = time.time()

    def estado_completo():
        prefs = config.todas_categorias()
        agora = time.time()
        categorias = []
        with detector.trava:
            for cat in CATEGORIAS:
                est = detector.estado[cat["id"]]
                p = prefs[cat["id"]]
                restante = max(0, p["duracao_s"] - (agora - est["ultimo_som"])) if est["ligado"] else 0
                categorias.append({
                    "id": cat["id"], "nome": cat["nome"], "descricao": cat["descricao"],
                    "icone": cat["icone"], "ativa": p["ativa"], "cor": p["cor"],
                    "duracao_s": p["duracao_s"], "cor_padrao": cat["cor"],
                    "duracao_padrao": cat["duracao_s"], "aceso": est["ligado"],
                    "restante_s": int(restante),
                })
            historico = [
                {"categoria": h["categoria"], "nome": CATEGORIAS_POR_ID[h["categoria"]]["nome"],
                 "icone": CATEGORIAS_POR_ID[h["categoria"]]["icone"],
                 "ha_segundos": int(agora - h["inicio"]),
                 "duracao_s": int((h["fim"] or agora) - h["inicio"]), "ativo": h["fim"] is None}
                for h in list(detector.historico)[:20]
            ]
            status = dict(detector.status)
        if status["ultimo_bloco"]:
            status["ultimo_bloco_ha_s"] = round(agora - status["ultimo_bloco"], 1)
        token = config.token_telegram()
        bot = config.bot_info()
        return {
            "sistema": {**status, "ligado_ha_s": int(agora - inicio_sistema), "endereco": f"http://{ip_local()}:{porta}"},
            "categorias": categorias,
            "telegram": {
                "token_configurado": bool(token),
                "token_final": token[-4:] if token else "",
                "token_por_ambiente": bool(os.getenv("TELEGRAM_TOKEN")),
                "bot_usuario": bot.get("usuario", ""),
                "bot_nome": bot.get("nome", ""),
                "chat_configurado": bool(config.chat_id_telegram()),
                "chat_nome": config.get("telegram_chat_nome") or "",
                "ativo": bool(config.get("telegram_ativo")),
            },
            "microfone": config.get("microfone"),
            "ganho_mic": config.get("ganho_mic") or 1,
            "modo_luz": config.get("modo_luz"),
            "modulos": leds.modulos(),
            "historico": historico,
        }

    # ---------------- ações da API ----------------
    def api_categoria(cid, corpo):
        config.atualizar_categoria(cid, ativa=corpo.get("ativa"), cor=corpo.get("cor"),
                                   duracao_s=corpo.get("duracao_s"))
        detector.verificar_tempos()
        return {"ok": True}

    def api_categoria_padrao(cid, _corpo):
        config.restaurar_categoria(cid)
        return {"ok": True}

    def api_testar_cor(cid, corpo):
        cor = corpo.get("cor") or config.categoria(cid)["cor"]
        config.atualizar_categoria(cid, cor=cor)   # valida o formato
        leds.testar_cor(cid, CATEGORIAS_POR_ID[cid]["prioridade"], cor)
        n = len(leds.modulos())
        if n == 0:
            return {"ok": True, "aviso": "Comando enviado, mas nenhum módulo de luz respondeu ainda. Confira se o ESP32 está ligado e no mesmo Wi-Fi."}
        return {"ok": True, "mensagem": f"Cor enviada para {n} módulo(s) de luz por 4 segundos."}

    def api_token(corpo):
        token = (corpo.get("token") or "").strip()
        if not RE_TOKEN.match(token):
            raise ValueError("Isso não parece um token do Telegram. Ele tem o formato 123456789:ABCdef...")
        bot = telegram_bot.validar_token(token)    # só salva se o Telegram aceitar
        trocou = token != config.token_telegram()
        config.salvar_token(token)
        config.salvar_bot_info(bot)
        if trocou:   # bot novo: a conversa antiga não vale mais
            config.definir("telegram_chat_id", None)
            config.definir("telegram_chat_nome", None)
        return {"ok": True, "mensagem": f"Bot @{bot['usuario']} conectado!", "bot_usuario": bot["usuario"]}

    def api_detectar_chat(_corpo):
        token = config.token_telegram()
        conversas = telegram_bot.encontrar_conversas(token)
        if not conversas:
            raise ValueError("Ainda não encontrei nenhuma mensagem. Abra a conversa com o seu bot, "
                             "toque em INICIAR (ou envie /start) e clique aqui de novo.")
        escolhida = conversas[0]
        config.definir("telegram_chat_id", escolhida["id"])
        config.definir("telegram_chat_nome", escolhida["nome"])
        telegram_bot.enviar_mensagem(token, escolhida["id"],
                                     "✅ LUMNA conectado! Os alertas da casa vão chegar nesta conversa.")
        return {"ok": True, "mensagem": f"Conversa “{escolhida['nome']}” conectada. Uma mensagem de confirmação foi enviada."}

    def api_testar_telegram(_corpo):
        token, chat = config.token_telegram(), config.chat_id_telegram()
        if not chat:
            raise ValueError("Primeiro conecte a sua conversa (passo 3).")
        telegram_bot.enviar_mensagem(token, chat, "🔔 Teste do LUMNA: as notificações estão funcionando!")
        return {"ok": True, "mensagem": "Mensagem de teste enviada. Confira o Telegram."}

    def api_telegram_ativo(corpo):
        config.definir("telegram_ativo", bool(corpo.get("ativo")))
        return {"ok": True}

    def api_remover_token(_corpo):
        config.remover_token()
        return {"ok": True, "mensagem": "Token e conversa removidos deste aparelho."}

    def api_modo_luz(corpo):
        modo = corpo.get("modo")
        if modo not in MODOS_LUZ:
            raise ValueError("Modo de luz inválido.")
        config.definir("modo_luz", modo)
        return {"ok": True}

    def api_testar_modo(_corpo):
        """Acende duas categorias ativas ao mesmo tempo para a pessoa ver como fica."""
        prefs = config.todas_categorias()
        ativas = [c for c in CATEGORIAS if prefs[c["id"]]["ativa"]][:2]
        if len(ativas) < 2:
            raise ValueError("Ative pelo menos duas categorias para testar.")
        for cat in ativas:
            leds.testar_cor(cat["id"], cat["prioridade"], prefs[cat["id"]]["cor"], segundos=6)
        nomes = " e ".join(c["nome"] for c in ativas)
        return {"ok": True, "mensagem": f"Mostrando {nomes} juntos por 6 segundos."}

    def api_microfone(corpo):
        indice = corpo.get("indice")
        if indice is not None:
            indice = int(indice)
            if indice not in {m["indice"] for m in detector.listar_microfones()}:
                raise ValueError("Microfone não encontrado.")
        config.definir("microfone", indice)
        return {"ok": True, "mensagem": "Microfone alterado. Vale a partir do próximo bloco de áudio."}

    def api_ganho(corpo):
        ganho = int(corpo.get("ganho", 1))
        if ganho not in GANHOS_MIC:
            raise ValueError("Ganho inválido.")
        config.definir("ganho_mic", ganho)
        return {"ok": True, "mensagem": f"Ganho do microfone: {ganho}x."}

    def api_desligar(corpo):
        if corpo.get("confirmar") is not True:
            raise ValueError("Confirme para desligar.")
        if os.getenv("LUMNA_DEMO"):
            return {"ok": True, "mensagem": "Modo demonstração: no Raspberry de verdade, ele desligaria agora."}
        # Confere antes se o LUMNA tem permissão (o instalar.sh novo cria essa permissão)
        teste = subprocess.run(["sudo", "-n", "-l"] + COMANDO_DESLIGAR[2:], capture_output=True)
        if teste.returncode != 0:
            raise ValueError("Sem permissão para desligar. Rode de novo o instalar.sh no Raspberry "
                             "(ou desligue pelo terminal: sudo shutdown now).")
        leds.apagar_tudo()
        log.info("Desligamento pedido pelo site.")

        def desligar():
            time.sleep(2)   # dá tempo da resposta chegar ao celular
            subprocess.run(COMANDO_DESLIGAR)
        threading.Thread(target=desligar, daemon=True).start()
        return {"ok": True, "mensagem": "Desligando… Espere a luz verde da placa parar de piscar "
                                         "(uns 20 segundos) e então tire da tomada."}

    rotas_post = {
        "/api/telegram/token": api_token,
        "/api/telegram/detectar-chat": api_detectar_chat,
        "/api/telegram/testar": api_testar_telegram,
        "/api/telegram/ativo": api_telegram_ativo,
        "/api/telegram/remover": api_remover_token,
        "/api/microfone": api_microfone,
        "/api/microfone/ganho": api_ganho,
        "/api/sistema/desligar": api_desligar,
        "/api/modo-luz": api_modo_luz,
        "/api/modo-luz/testar": api_testar_modo,
    }

    class Manipulador(BaseHTTPRequestHandler):
        server_version = "LUMNA"
        sys_version = ""

        def log_message(self, formato, *args):
            log.debug("%s - %s", self.address_string(), formato % args)

        def _json(self, dados, codigo=200):
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            caminho = urlparse(self.path).path
            if caminho == "/api/estado":
                return self._json(estado_completo())
            if caminho == "/api/microfones":
                return self._json({"microfones": detector.listar_microfones()})
            if caminho == "/api/microfone/escuta.wav":
                wav = detector.gravacao_de_teste_wav()
                if not wav:
                    return self._json({"erro": "Ainda não há áudio captado."}, 404)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(wav)
                return
            if caminho in ARQUIVOS_PUBLICOS:
                nome, tipo = ARQUIVOS_PUBLICOS[caminho]
                try:
                    with open(os.path.join(PASTA_WEB, nome), "rb") as f:
                        conteudo = f.read()
                except FileNotFoundError:
                    return self._json({"erro": "Arquivo não encontrado."}, 404)
                self.send_response(200)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(conteudo)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(conteudo)
                return
            self._json({"erro": "Página não encontrada."}, 404)

        def do_POST(self):
            caminho = urlparse(self.path).path
            try:
                # Só aceita pedidos em JSON, como os que o próprio site envia. O navegador
                # não deixa outra página mandar esse cabeçalho para cá sem permissão, então
                # um site qualquer aberto no celular não consegue desligar o LUMNA nem
                # trocar o token do Telegram.
                tipo = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if tipo != "application/json":
                    return self._json({"erro": "Envie os dados em JSON."}, 415)
                tamanho = int(self.headers.get("Content-Length") or 0)
                if tamanho > TAMANHO_MAX_CORPO:
                    return self._json({"erro": "Pedido grande demais."}, 413)
                corpo = json.loads(self.rfile.read(tamanho) or b"{}") if tamanho else {}
                if not isinstance(corpo, dict):
                    raise ValueError("Formato inválido.")

                if caminho in rotas_post:
                    return self._json(rotas_post[caminho](corpo))

                # /api/categorias/<id>  |  /api/categorias/<id>/testar  |  /api/categorias/<id>/padrao
                partes = caminho.strip("/").split("/")
                if len(partes) >= 3 and partes[:2] == ["api", "categorias"] and partes[2] in CATEGORIAS_POR_ID:
                    cid = partes[2]
                    acao = partes[3] if len(partes) > 3 else ""
                    funcoes = {"": api_categoria, "testar": api_testar_cor, "padrao": api_categoria_padrao}
                    if acao in funcoes:
                        return self._json(funcoes[acao](cid, corpo))
                return self._json({"erro": "Ação não encontrada."}, 404)
            except (ValueError, TypeError, telegram_bot.ErroTelegram) as e:
                return self._json({"erro": str(e)}, 400)
            except Exception:
                log.exception("Erro no site")
                return self._json({"erro": "Erro interno. Veja o registro do sistema."}, 500)

    servidor = ThreadingHTTPServer(("0.0.0.0", porta), Manipulador)
    servidor.daemon_threads = True
    return servidor
