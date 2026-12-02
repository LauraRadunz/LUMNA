# LUMNA – sistema

Sistema que reconhece sons da casa com o YAMNet no Raspberry Pi, acende fitas de LED nos ESP32 e avisa pelo Telegram. As configurações são feitas por um site que roda no próprio Raspberry.

```
sistema/
├── lumna.py            ← programa principal (rode este no Raspberry)
├── configuracao.py     ← CATEGORIAS: classes, limiares, frames, cores e tempos padrão
├── detector.py         ← microfone + YAMNet + lógica de confirmação e tempo aceso
├── leds.py             ← comandos para os ESP32 (UDP na rede local)
├── telegram_bot.py     ← notificações no Telegram
├── servidor_web.py     ← site de configuração
├── web/                ← página do site (index.html) e logo
├── demo.py             ← modo demonstração (sem microfone e sem TensorFlow)
├── instalar.sh         ← instalação automática no Raspberry
├── requirements.txt
└── esp32/lumna_esp32/lumna_esp32.ino   ← firmware do módulo de luz
```

## 1. Como funciona

```
Microfone USB → Raspberry Pi 3 (YAMNet local) ──UDP Wi-Fi──→ ESP32 + fita LED (1 por cômodo)
                         │
                         ├── site de configuração (http://lumna.local:8080), só na rede de casa
                         └── Telegram (só texto, só quando um alerta é acionado)
```

A cada bloco de 1,5 s:

1. O YAMNet devolve a probabilidade das 521 classes.
2. Cada regra compara as suas classes com o seu limiar.
3. A categoria só **liga** depois de N blocos seguidos acima do limiar.
4. Ao ligar: a luz acende em todos os ESP32 e chega **uma** notificação no Telegram. Enquanto o LED continua aceso, **não chega notificação repetida**, mesmo que fique aceso por 30 minutos.
5. Enquanto o som continua, a luz continua acesa.
6. Quando o som para, a luz fica acesa por mais o **tempo da categoria** e então apaga.
7. Depois que o LED apaga, começa o **cooldown** da categoria. Se o som voltar dentro desse prazo, a luz acende de novo, mas sem nova notificação. Passado o cooldown, a próxima detecção gera uma notificação nova.

O ESP32 controla o desligamento sozinho: cada comando informa por quanto tempo a luz fica acesa. Se o Raspberry ou a rede caírem, a luz apaga ao fim desse tempo.

## 2. Categorias

| Categoria (no site) | Cor padrão | Regras (classes do YAMNet) | Limiar | Blocos p/ ligar | Fica acesa depois do som | Cooldown do Telegram (após apagar) |
|---|---|---|---|---|---|---|
| Emergência | 🔴 vermelho | siren, civil defense, fire alarm, smoke detector, police car (siren), ambulance (siren), fire engine (siren), emergency vehicle, smoke alarm | 12% | 2 | 2 min | 1 min |
| Choro | 🔵 azul | crying, sobbing, baby cry, whimper (sem whimper (dog)) | 20% | 2 | 10 s | 2 min |
| Porta e campainha | 🟡 amarelo | Batidas: doorbell, ding-dong, knock | 20% | 1 | 2 min | 10 s |
| | | Campainha: doorbell, ding-dong | 10% | | | |
| Celular e telefone | 🟢 verde | telephone, ringtone, telephone bell ringing | 12% | 1 | 30 s | 10 s |
| Buzzer e vibração | 🟣 magenta | buzzer | 30% | 1 | 30 s | 10 s |
| Choro de cachorro (**vem desligada**) | 🩵 ciano | whimper (dog) | 2% | 2 | 10 s | 2 min |

As regras de calibração ficam em `configuracao.py`. O usuário não as altera pelo site. Os cooldowns também ficam em `configuracao.py` (campo `cooldown_s`). Pelo site o usuário pode **ligar/desligar** cada categoria, escolher a **cor** e o **tempo aceso**.

Quando há mais de um alerta aceso ao mesmo tempo, o usuário escolhe no site como a fita mostra as cores:

- **Revezar:** a fita inteira troca de cor a cada 1 s.
- **Alternado:** as cores ficam lado a lado, um LED de cada cor (amarelo, azul, amarelo, azul...).

A ordem segue a prioridade: emergência, choro, porta, celular, buzzer e choro de cachorro. O botão **Ver na fita como fica** acende duas categorias juntas por 6 s.

## 3. Raspberry sem tela: como a pessoa acessa

O Raspberry fica ligado num canto da casa, só com o microfone USB e a fonte. Não precisa de monitor.
- O site fica **disponível para toda a rede Wi-Fi da casa**. Qualquer celular conectado ao mesmo Wi-Fi abre **http://lumna.local:8080** ou **http://IP-DO-RASPBERRY:8080**.
- Toda vez que o Raspberry liga, o bot do Telegram **manda o endereço do painel** (se o Telegram já estiver configurado). Assim a pessoa sempre tem o link no celular, mesmo se o IP mudar.
- Na primeira configuração, quando ainda não há Telegram, use `http://lumna.local:8080`. Se o celular não abrir endereços `.local` (alguns Androids), o IP do Raspberry aparece na lista de aparelhos conectados do roteador ou do app do provedor de internet.
- **Wi-Fi do Raspberry sem tela:** ao gravar o cartão SD com o **Raspberry Pi Imager**, clique em "Editar configurações" e preencha o nome do Wi-Fi e a senha, o hostname `lumna`, um usuário e senha, e ative o SSH. Assim o Raspberry já liga conectado e dá para instalar tudo pelo computador com `ssh usuario@lumna.local`.

**Microfone USB:** o sistema procura sozinho um microfone com "USB" no nome. Kits de **2 microfones de lapela** costumam aparecer como um único dispositivo estéreo, um microfone em cada canal. O LUMNA grava os dois e, a cada bloco de 1,5 s, analisa o que captou mais som. A seção "Microfone" do site mostra qual microfone está em uso e uma barra de volume para conferir. Microfones que não aceitam 16 kHz são gravados na taxa deles (ex.: 48 kHz) e convertidos com filtro.

**Se o microfone não reconhece bem os sons**, use a seção "Microfone" do site:
- **Barra de nível:** se quase não sobe com um som normal na sala, o microfone está captando baixo. Aumente o **Ganho** (2x, 4x ou 8x). Se aparecer o aviso de som estourado, diminua.
- **Ouvir últimos segundos:** toca o que o LUMNA acabou de captar, do jeito que chega ao modelo. Dá para perceber se o som está abafado, cortado ou chiando.
- **Diagnóstico (seção Agora):** mostra as classes que o YAMNet está ouvindo no momento e quanto tempo leva a análise de cada bloco.
- Muitos kits de lapela sem fio têm **redução de ruído** ligada no transmissor ou no receptor. Ela é feita para voz e corta outros sons (choro, campainha, alarmes). Desligue.
- Confira também o volume de captura do sistema: `alsamixer`, tecla **F6** para escolher o microfone USB, **F4** para captura, e suba o nível.

**Aviso de falha (sinal de vida).** Enquanto o reconhecimento está funcionando, o Raspberry manda aos ESP32 um sinal "estou ouvindo" a cada segundo. Se esse sinal sumir por 30 s, porque o Raspberry desligou, o Wi-Fi caiu, o programa travou ou o microfone ficou mudo (por exemplo, o transmissor sem fio sem bateria), **os 3 primeiros LEDs da fita piscam em branco fraco**. Se o problema durar mais de 2 minutos e houver internet, o Telegram também avisa ("O LUMNA parou de ouvir"), e avisa de novo quando voltar. É normal ver esse pisca-pisca depois de usar o botão "Desligar". Raspberry e ESP32 precisam estar com a versão nova do código; com o ESP32 novo e o Raspberry antigo, a fita fica piscando o aviso.

## 4. Instalação no Raspberry Pi 3

Use o **Raspberry Pi OS 64 bits**. O TensorFlow não tem versão para o sistema de 32 bits.

```bash
# copie a pasta sistema para o Raspberry (pendrive, scp ou git) e depois:
cd sistema
bash instalar.sh
```

O script instala as dependências, muda o nome do aparelho para `lumna` e deixa o sistema **iniciando sozinho** quando o Raspberry liga.

- Site: **http://lumna.local:8080**, no celular ou computador conectado ao mesmo Wi-Fi. Se o `.local` não abrir (acontece em alguns Androids antigos), use o IP do Raspberry, que aparece no log.
- Ver o log: `journalctl -u lumna -f`
- Reiniciar: `sudo systemctl restart lumna`
- Rodar à mão, sem o serviço: `venv/bin/python lumna.py`
- **Desligar:** pelo botão **Desligar o LUMNA** no final do site. Espere a luz verde da placa parar de piscar (uns 20 s) e só então tire da tomada. Tirar da tomada com o sistema ligado pode corromper o cartão SD. Se instalou com uma versão antiga do `instalar.sh`, rode-o de novo para liberar o botão.

Na **primeira vez** o modelo YAMNet é baixado da internet e fica salvo em `modelo_cache/`. Depois disso o reconhecimento funciona **sem internet**. Só o Telegram precisa de internet.

> O Pi 3 tem só 1 GB de RAM e o TensorFlow é pesado: o modelo pode levar alguns minutos para carregar. Enquanto isso o site já funciona e mostra "Carregando IA…".

## 5. Montagem do ESP32

1. Na Arduino IDE, instale o pacote de placas **esp32** (Espressif) e as bibliotecas **WiFiManager** (tzapu) e **Adafruit NeoPixel**.
2. Abra `esp32/lumna_esp32/lumna_esp32.ino` e ajuste no topo, se precisar: `PINO_FITA` (padrão GPIO 4), `QTD_LEDS` (já está em **59**) e `NOME_MODULO` (ex.: `Quarto`, sem espaços).
3. Grave na placa ("ESP32 Dev Module").
4. Na primeira vez, a fita fica **laranja** e o ESP32 cria a rede **LUMNA-Config**. Conecte o celular nela, escolha o Wi-Fi da casa e digite a senha. Quando conectar, a fita pisca **verde**.
5. No site, em "Agora", o módulo aparece em *Módulos de luz conectados*. Use **💡 Testar no LED** em cada categoria.

Para trocar de Wi-Fi, segure o botão **BOOT** do ESP32 por 5 s.

Ligação da fita WS2812B: **DIN → GPIO 4**, **GND da fita = GND do ESP32 = GND da fonte**, **5 V da fita → fonte 5 V**. Não alimente a fita pelo pino 5 V do ESP32. Em fitas longas, um resistor de ~330 Ω no DIN e um capacitor de 1000 µF na entrada da fonte ajudam. `BRILHO` limita o consumo (2 m com 60 LEDs/m em branco total podem passar de 7 A).

Todos os ESP32 da rede recebem os comandos por **broadcast**, sem configurar IP. Para ter mais um cômodo, basta gravar o mesmo firmware em outro ESP32 e mudar o `NOME_MODULO`. Se o roteador bloquear broadcast, coloque os IPs dos ESP32 em `dados/config.json`, no campo `"esp32_ips": ["192.168.0.50", "192.168.0.51"]`.

## 6. Privacidade e onde o site fica hospedado

- O site **roda no próprio Raspberry** e só é acessível pela rede Wi-Fi da casa. Não há servidor externo nem nuvem.
- O áudio é analisado **na memória** e descartado. Só os últimos ~9 s ficam na memória, para o botão "Ouvir" do site. Nada é salvo em disco nem enviado.
- O **token do Telegram não fica no código**. O usuário cola o token no site, e ele é guardado em `dados/segredos.json`, com permissão de leitura só para o usuário do sistema (`chmod 600`). O site nunca devolve o token ao navegador, só mostra os 4 últimos caracteres. A pasta `dados/` está no `.gitignore` e não é servida pelo site.
- O **chat ID é descoberto automaticamente**: a pessoa envia `/start` ao bot e clica em "Encontrar minha conversa". Por isso o **mesmo código serve para qualquer cliente**: cada aparelho guarda o próprio token, a própria conversa e as próprias preferências.
- Ainda dá para usar as variáveis de ambiente `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`. Se estiverem definidas, elas têm prioridade sobre o que foi salvo pelo site.
- Só **texto** sai da casa: a mensagem do alerta enviada ao Telegram.

## 7. Modo demonstração

Para testar o site e os ESP32 sem microfone e sem TensorFlow, em qualquer computador com Python 3 e o numpy:

```bash
pip install numpy
python3 demo.py
```

Ele simula campainha, choro, celular, sirene e buzzer, com a mesma lógica real de confirmação, tempos, LEDs e Telegram. Serve também para mostrar à banca.
