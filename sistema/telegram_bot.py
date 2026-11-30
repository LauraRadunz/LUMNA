"""
LUMNA - envio de notificações pelo Telegram.

Usa só a biblioteca padrão do Python (urllib). O envio roda numa thread
separada para a requisição nunca travar a captura do microfone.
Só TEXTO sai da casa (nenhum áudio é enviado).
"""

import json
import logging
import threading
import urllib.error
import urllib.request

log = logging.getLogger("lumna.telegram")

API = "https://api.telegram.org/bot{token}/{metodo}"


class ErroTelegram(Exception):
    pass


def chamar(token, metodo, dados=None, timeout=8):
    """Chama um método da API do Telegram e devolve o campo 'result'."""
    if not token:
        raise ErroTelegram("Nenhum token configurado.")
    url = API.format(token=token, metodo=metodo)
    corpo = json.dumps(dados or {}).encode("utf-8")
    pedido = urllib.request.Request(url, data=corpo, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
            resultado = json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            descricao = json.loads(e.read().decode("utf-8")).get("description", "")
        except Exception:
            descricao = ""
        if e.code == 401:
            raise ErroTelegram("O Telegram recusou o token. Confira se copiou o token inteiro.") from None
        if e.code == 400 and "chat not found" in descricao.lower():
            raise ErroTelegram("Conversa não encontrada. Envie /start para o seu bot e tente de novo.") from None
        if e.code == 403:
            raise ErroTelegram("O bot foi bloqueado ou removido da conversa. Envie /start para ele de novo.") from None
        raise ErroTelegram(f"O Telegram respondeu com erro {e.code}. {descricao}".strip()) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErroTelegram("Sem conexão com o Telegram. Confira a internet do Raspberry.") from None
    if not resultado.get("ok"):
        raise ErroTelegram(resultado.get("description", "Erro desconhecido do Telegram."))
    return resultado.get("result")


def validar_token(token):
    """Confere o token com o Telegram e devolve o nome e o @usuário do bot."""
    bot = chamar(token, "getMe")
    return {"nome": bot.get("first_name", ""), "usuario": bot.get("username", "")}


def encontrar_conversas(token):
    """
    Procura as conversas que mandaram mensagem para o bot recentemente
    (a pessoa precisa ter enviado /start). Devolve da mais recente para a mais antiga.
    """
    atualizacoes = chamar(token, "getUpdates", {"limit": 100, "timeout": 0})
    conversas = {}
    for upd in atualizacoes:
        msg = upd.get("message") or upd.get("channel_post") or upd.get("my_chat_member") or {}
        chat = msg.get("chat")
        if not chat:
            continue
        nome = chat.get("title") or " ".join(
            p for p in [chat.get("first_name"), chat.get("last_name")] if p
        ) or chat.get("username") or str(chat["id"])
        conversas[chat["id"]] = {"id": chat["id"], "nome": nome, "tipo": chat.get("type", ""),
                                 "ordem": upd.get("update_id", 0)}
    return sorted(conversas.values(), key=lambda c: c["ordem"], reverse=True)


def enviar_mensagem(token, chat_id, texto):
    """Envio que espera a resposta (usado pelo botão de teste do site)."""
    return chamar(token, "sendMessage", {"chat_id": chat_id, "text": texto})


def enviar_em_segundo_plano(token, chat_id, texto):
    """Envio que não espera: usado pelos alertas, para não atrasar o microfone."""
    if not token or not chat_id:
        return

    def tarefa():
        try:
            enviar_mensagem(token, chat_id, texto)
            log.info("Notificação enviada pelo Telegram.")
        except ErroTelegram as e:
            log.warning("Telegram: %s", e)

    threading.Thread(target=tarefa, daemon=True).start()
