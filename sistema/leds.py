"""
LUMNA - comunicação com os módulos de luz (ESP32) pela rede local, via UDP.

Protocolo (texto simples, porta 4210):
  Raspberry -> ESP32
    LUMNA ON <prioridade> <categoria> <RRGGBB> <ms>   acende a cor por <ms> milissegundos
    LUMNA OFF <categoria>                              apaga aquela categoria
    LUMNA OFF ALL                                      apaga tudo
    LUMNA MODO REVEZAR | ALTERNADO                     como mostrar vários alertas juntos
    LUMNA PING                                         "quem está aí?"
    LUMNA VIVO                                         "estou ouvindo" (a cada 1 s, só se o microfone
                                                       estiver funcionando; sem ele por 30 s, o ESP32 avisa)
  ESP32 -> Raspberry
    LUMNA PONG <nome> <ip> <qtd_leds>                  resposta ao PING

O ESP32 cuida sozinho do tempo de desligamento: se o Raspberry travar ou a
rede cair, a luz apaga quando o tempo enviado acabar. Enquanto o alerta
continua, o Raspberry reenvia o comando a cada segundo (assim um pacote
perdido, uma cor trocada no site ou um ESP32 que acabou de ligar se
acertam sozinhos).

Por padrão os comandos vão por broadcast: TODOS os ESP32 da rede recebem,
sem precisar configurar IP. Dá para ter um ESP32 por cômodo.
"""

import logging
import socket
import threading
import time

log = logging.getLogger("lumna.leds")

INTERVALO_REENVIO_S = 1.0
INTERVALO_PING_S = 10.0
MODULO_SOME_APOS_S = 35.0


class ControladorLeds:
    def __init__(self, config, obter_alertas, esta_ouvindo=None):
        """
        obter_alertas(): função que devolve a lista de alertas acesos agora,
        no formato [(prioridade, id_categoria, "#RRGGBB", ms_restantes), ...]
        esta_ouvindo(): devolve True se o reconhecimento está funcionando de verdade.
        Enquanto for True, os ESP32 recebem "LUMNA VIVO"; se parar de chegar,
        eles mostram o sinal de falha na fita.
        """
        self.config = config
        self.obter_alertas = obter_alertas
        self.esta_ouvindo = esta_ouvindo or (lambda: True)
        self._testes = {}              # id -> (prioridade, cor, fim)
        self._enviados_antes = set()
        self._modulos = {}             # ip -> {"nome", "ip", "leds", "visto"}
        self._trava = threading.Lock()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.bind(("", 0))
        self.sock.settimeout(1.0)

    # ------------------------------------------------------------------
    def iniciar(self):
        threading.Thread(target=self._laco_envio, name="leds-envio", daemon=True).start()
        threading.Thread(target=self._laco_recebe, name="leds-recebe", daemon=True).start()

    def _destinos(self):
        porta = int(self.config.get("porta_udp_esp32") or 4210)
        ips = self.config.get("esp32_ips") or ["255.255.255.255"]
        return [(ip, porta) for ip in ips]

    def _enviar(self, texto):
        dados = texto.encode("ascii")
        for destino in self._destinos():
            try:
                self.sock.sendto(dados, destino)
            except OSError as e:
                # rede fora do ar: não pode travar nada, tenta de novo no próximo ciclo
                log.debug("Falha ao enviar para %s: %s", destino, e)

    # ------------------------------------------------------------------
    def testar_cor(self, cid, prioridade, cor, segundos=4):
        """Acende a cor por alguns segundos (botão 'Testar no LED' do site)."""
        with self._trava:
            self._testes[cid] = (prioridade, cor, time.time() + segundos)
        self._enviar(f"LUMNA ON {prioridade} {cid} {cor.lstrip('#').upper()} {int(segundos * 1000)}")

    def apagar_tudo(self):
        self._enviar("LUMNA OFF ALL")

    def modulos(self):
        agora = time.time()
        with self._trava:
            return [
                {"nome": m["nome"], "ip": m["ip"], "leds": m["leds"],
                 "ha_segundos": int(agora - m["visto"])}
                for m in self._modulos.values()
                if agora - m["visto"] < MODULO_SOME_APOS_S
            ]

    # ------------------------------------------------------------------
    def _alertas_atuais(self):
        alertas = {}
        for prioridade, cid, cor, ms in self.obter_alertas():
            alertas[cid] = (prioridade, cor, ms)
        agora = time.time()
        with self._trava:
            for cid, (prioridade, cor, fim) in list(self._testes.items()):
                if fim <= agora:
                    del self._testes[cid]
                elif cid not in alertas:
                    alertas[cid] = (prioridade, cor, int((fim - agora) * 1000))
        return alertas

    def _laco_envio(self):
        ultimo_ping = 0.0
        while True:
            try:
                alertas = self._alertas_atuais()
                modo = "ALTERNADO" if self.config.get("modo_luz") == "alternado" else "REVEZAR"
                self._enviar(f"LUMNA MODO {modo}")
                if self.esta_ouvindo():
                    self._enviar("LUMNA VIVO")
                for cid, (prioridade, cor, ms) in alertas.items():
                    self._enviar(f"LUMNA ON {prioridade} {cid} {cor.lstrip('#').upper()} {max(ms, 0)}")
                for cid in self._enviados_antes - set(alertas):
                    self._enviar(f"LUMNA OFF {cid}")
                self._enviados_antes = set(alertas)

                if time.time() - ultimo_ping >= INTERVALO_PING_S:
                    self._enviar("LUMNA PING")
                    ultimo_ping = time.time()
            except Exception:
                log.exception("Erro no envio aos ESP32")
            time.sleep(INTERVALO_REENVIO_S)

    def _laco_recebe(self):
        while True:
            try:
                dados, (ip, _porta) = self.sock.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                time.sleep(1)
                continue
            partes = dados.decode("ascii", "replace").split()
            if len(partes) >= 2 and partes[0] == "LUMNA" and partes[1] == "PONG":
                nome = partes[2] if len(partes) > 2 else "ESP32"
                leds = partes[4] if len(partes) > 4 else "?"
                with self._trava:
                    novo = ip not in self._modulos
                    self._modulos[ip] = {"nome": nome, "ip": ip, "leds": leds, "visto": time.time()}
                if novo:
                    log.info("Módulo de luz encontrado: %s (%s)", nome, ip)
