/*
  LUMNA - módulo de luz (ESP32 + fita de LED RGB endereçável WS2812B)

  Recebe os comandos do Raspberry Pi pela rede Wi-Fi (UDP, porta 4210) e
  controla a fita de LED. Pode haver quantos módulos quiser (um por cômodo):
  todos recebem os mesmos comandos por broadcast, sem configurar IP.

  O ESP32 cuida sozinho do tempo de desligamento: cada comando diz por
  quantos milissegundos a cor fica acesa. Se o Raspberry ou a rede caírem,
  a luz apaga sozinha quando o tempo acabar.

  Com mais de um alerta aceso ao mesmo tempo, há dois modos (escolhidos no site):
    REVEZAR   -> a fita inteira troca de cor a cada 1 segundo;
    ALTERNADO -> as cores ficam lado a lado, um LED de cada cor
                 (ex.: amarelo, azul, amarelo, azul...).
  A ordem segue a prioridade (emergência primeiro).

  Bibliotecas (Arduino IDE > Ferramentas > Gerenciar bibliotecas):
    - "WiFiManager" de tzapu
    - "Adafruit NeoPixel" da Adafruit
  Placa: "ESP32 Dev Module" (pacote esp32 da Espressif).

  Primeira vez / Wi-Fi novo:
    o ESP32 cria a rede "LUMNA-Config". Conecte o celular nela, uma página
    abre sozinha: escolha o Wi-Fi da casa e digite a senha. Pronto.
    Para trocar de Wi-Fi depois: segure o botão BOOT por 5 segundos.

  Protocolo (texto):
    LUMNA ON <prioridade> <categoria> <RRGGBB> <ms>
    LUMNA OFF <categoria>
    LUMNA OFF ALL
    LUMNA MODO REVEZAR | ALTERNADO
    LUMNA PING   ->  responde  LUMNA PONG <nome> <ip> <qtd_leds>
    LUMNA VIVO   ->  "o Raspberry está ouvindo" (a cada 1 s; sem ele por 30 s, os 3 primeiros LEDs piscam em branco fraco)
*/

#include <WiFi.h>
#include <WiFiUdp.h>
#include <WiFiManager.h>
#include <Adafruit_NeoPixel.h>

// ------------------------- AJUSTE AQUI -------------------------
#define PINO_FITA      4       // GPIO ligado ao DIN da fita
#define QTD_LEDS       59      // quantidade de LEDs da fita
#define BRILHO         150     // 0 a 255 (limite para não exigir demais da fonte)
#define NOME_MODULO    "Sala"  // nome que aparece no site (sem espaços)
#define PINO_BOTAO     0       // botão BOOT da placa
// ---------------------------------------------------------------

#define PORTA_UDP        4210
#define MAX_ALERTAS      8
#define TROCA_COR_MS     1000UL
#define MAX_DURACAO_MS   (60UL * 60UL * 1000UL)   // trava de segurança: 1 hora

// Sinal de falha: o Raspberry Pi manda "LUMNA VIVO" a cada segundo enquanto está
// ouvindo de verdade. Se ficar SEM_SINAL_MS sem esse aviso (Raspberry desligado,
// Wi-Fi caiu, microfone mudo, programa travado), os primeiros LEDs piscam em branco
// fraco, para a pessoa saber que o LUMNA não está protegendo a casa.
#define SEM_SINAL_MS     30000UL
#define LEDS_FALHA       3
#define COR_FALHA        0x303030      // branco fraco

Adafruit_NeoPixel fita(QTD_LEDS, PINO_FITA, NEO_GRB + NEO_KHZ800);
WiFiUDP udp;

struct Alerta {
  bool usado;
  char id[16];
  uint8_t prioridade;
  uint32_t cor;
  unsigned long inicio;
  unsigned long duracao;
};
Alerta alertas[MAX_ALERTAS];

bool modoAlternado = false;           // false = REVEZAR, true = ALTERNADO
uint32_t mostrado[QTD_LEDS];
uint32_t desejado[QTD_LEDS];
unsigned long ultimoShow = 0;
unsigned long ultimoVivo = 0;         // última vez que chegou "LUMNA VIVO"
bool primeiraVez = true;

// ---------------------------------------------------------------
void aplicarFita() {
  // só atualiza se mudou; reenvia a cada 2 s mesmo assim (corrige ruído na linha de dados)
  bool mudou = primeiraVez || memcmp(mostrado, desejado, sizeof(desejado)) != 0;
  if (!mudou && millis() - ultimoShow < 2000) return;
  for (int i = 0; i < QTD_LEDS; i++) fita.setPixelColor(i, desejado[i]);
  fita.show();
  memcpy(mostrado, desejado, sizeof(desejado));
  ultimoShow = millis();
  primeiraVez = false;
}

bool estaAtivo(const Alerta &a) {
  return a.usado && (millis() - a.inicio < a.duracao);
}

int procurar(const char *id) {
  for (int i = 0; i < MAX_ALERTAS; i++)
    if (alertas[i].usado && strcmp(alertas[i].id, id) == 0) return i;
  return -1;
}

void ligarAlerta(const char *id, uint8_t prioridade, uint32_t cor, unsigned long ms) {
  if (ms > MAX_DURACAO_MS) ms = MAX_DURACAO_MS;
  int i = procurar(id);
  if (i < 0) {
    for (int j = 0; j < MAX_ALERTAS; j++)
      if (!estaAtivo(alertas[j])) { i = j; break; }
  }
  if (i < 0) return;   // sem espaço (não deve acontecer: são 6 categorias)
  alertas[i].usado = true;
  strncpy(alertas[i].id, id, sizeof(alertas[i].id) - 1);
  alertas[i].id[sizeof(alertas[i].id) - 1] = '\0';
  alertas[i].prioridade = prioridade;
  alertas[i].cor = cor;
  alertas[i].inicio = millis();
  alertas[i].duracao = ms;
}

void desligarAlerta(const char *id) {
  for (int i = 0; i < MAX_ALERTAS; i++)
    if (alertas[i].usado && (strcmp(id, "ALL") == 0 || strcmp(alertas[i].id, id) == 0))
      alertas[i].usado = false;
}

// ---------------------------------------------------------------
void tratarPacote() {
  int tamanho = udp.parsePacket();
  if (tamanho <= 0) return;

  char buf[128];
  int n = udp.read(buf, sizeof(buf) - 1);
  if (n <= 0) return;
  buf[n] = '\0';

  char *salvo;
  char *p0 = strtok_r(buf, " \r\n", &salvo);
  char *cmd = strtok_r(NULL, " \r\n", &salvo);
  if (!p0 || !cmd || strcmp(p0, "LUMNA") != 0) return;

  if (strcmp(cmd, "ON") == 0) {
    char *prio = strtok_r(NULL, " \r\n", &salvo);
    char *id   = strtok_r(NULL, " \r\n", &salvo);
    char *hex  = strtok_r(NULL, " \r\n", &salvo);
    char *ms   = strtok_r(NULL, " \r\n", &salvo);
    if (!prio || !id || !hex || !ms || strlen(hex) != 6) return;
    uint32_t cor = strtoul(hex, NULL, 16);               // 0xRRGGBB
    ligarAlerta(id, (uint8_t)atoi(prio), cor, strtoul(ms, NULL, 10));
  }
  else if (strcmp(cmd, "OFF") == 0) {
    char *id = strtok_r(NULL, " \r\n", &salvo);
    if (id) desligarAlerta(id);
  }
  else if (strcmp(cmd, "VIVO") == 0) {
    ultimoVivo = millis();
  }
  else if (strcmp(cmd, "MODO") == 0) {
    char *modo = strtok_r(NULL, " \r\n", &salvo);
    if (modo) modoAlternado = (strcmp(modo, "ALTERNADO") == 0);
  }
  else if (strcmp(cmd, "PING") == 0) {
    char resposta[96];
    snprintf(resposta, sizeof(resposta), "LUMNA PONG %s %s %d",
             NOME_MODULO, WiFi.localIP().toString().c_str(), QTD_LEDS);
    udp.beginPacket(udp.remoteIP(), udp.remotePort());
    udp.write((const uint8_t *)resposta, strlen(resposta));
    udp.endPacket();
  }
}

void atualizarFita() {
  // junta os alertas ativos em ordem de prioridade
  int ativos[MAX_ALERTAS];
  int n = 0;
  for (int i = 0; i < MAX_ALERTAS; i++) {
    if (!estaAtivo(alertas[i])) { alertas[i].usado = false; continue; }
    int pos = n++;
    while (pos > 0 && alertas[ativos[pos - 1]].prioridade > alertas[i].prioridade) {
      ativos[pos] = ativos[pos - 1];
      pos--;
    }
    ativos[pos] = i;
  }

  // sem alertas e sem sinal de vida há mais de 30 s: pisca o aviso de falha
  bool semSinal = millis() - ultimoVivo > SEM_SINAL_MS;
  bool piscaLigado = (millis() / 1000) % 3 == 0;              // 1 s aceso a cada 3 s

  for (int i = 0; i < QTD_LEDS; i++) {
    if (n == 0) {
      desejado[i] = (semSinal && piscaLigado && i < LEDS_FALHA) ? COR_FALHA : 0;
    } else if (modoAlternado) {
      desejado[i] = alertas[ativos[i % n]].cor;                // A, B, A, B...
    } else {
      desejado[i] = alertas[ativos[(millis() / TROCA_COR_MS) % n]].cor;  // fita inteira revezando
    }
  }
  aplicarFita();
}

void verificarBotaoReset() {
  static unsigned long apertadoDesde = 0;
  if (digitalRead(PINO_BOTAO) == LOW) {
    if (apertadoDesde == 0) apertadoDesde = millis();
    if (millis() - apertadoDesde > 5000) {
      fita.fill(fita.Color(255, 255, 255)); fita.show();
      WiFiManager wm;
      wm.resetSettings();
      delay(500);
      ESP.restart();
    }
  } else {
    apertadoDesde = 0;
  }
}

// ---------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  pinMode(PINO_BOTAO, INPUT_PULLUP);

  fita.begin();
  fita.setBrightness(BRILHO);
  fita.fill(fita.Color(0, 0, 40));   // azul fraco: conectando
  fita.show();

  WiFiManager wm;
  wm.setConfigPortalTimeout(300);    // 5 min sem configurar: reinicia e tenta de novo
  wm.setAPCallback([](WiFiManager *) {
    fita.fill(fita.Color(80, 40, 0)); // laranja: esperando configuração do Wi-Fi
    fita.show();
    Serial.println("Conecte-se na rede LUMNA-Config para configurar o Wi-Fi.");
  });
  if (!wm.autoConnect("LUMNA-Config")) {
    ESP.restart();
  }
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(false);              // responde mais rápido aos pacotes

  udp.begin(PORTA_UDP);
  ultimoVivo = millis();             // dá 30 s para o Raspberry aparecer depois de ligar
  Serial.printf("LUMNA pronto. Modulo %s, IP %s, porta %d\n",
                NOME_MODULO, WiFi.localIP().toString().c_str(), PORTA_UDP);

  // sinal de "pronto": pisca verde
  for (int i = 0; i < 2; i++) {
    fita.fill(fita.Color(0, 120, 0)); fita.show(); delay(200);
    fita.clear(); fita.show(); delay(200);
  }
}

void loop() {
  tratarPacote();
  atualizarFita();
  verificarBotaoReset();
  delay(5);
}
