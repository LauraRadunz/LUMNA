# Apêndice D – Hardware, comunicação com os módulos de luz e microfone

Complemento da Seção 4.3 do artigo "LUMNA: Sistema Integrado de Reconhecimento e Alerta Visual de Sons Domésticos para Pessoas com Deficiência Auditiva utilizando Inteligência Artificial e IoT".

## D.1 Divisão de tarefas entre as placas

A arquitetura de hardware proposta divide as tarefas entre dois ambientes lógicos e duas linguagens de programação:

- o software desenvolvido em Python atua no módulo central (Raspberry Pi), responsável pelo gerenciamento do fluxo de áudio, pelo processamento de matrizes matemáticas via NumPy [Harris et al. 2020] e pela execução do framework TensorFlow [Abadi et al. 2016];
- o software desenvolvido em C++ atua no ESP32 [Espressif Systems 2022], responsável pelo controle do nó de atuação periférico e pelo gerenciamento direto das fitas de LED RGB.

Essa divisão de tarefas entre as placas busca garantir controle no hardware de sinalização: depois que o módulo central envia o sinal de acionamento, o ESP32 assume a temporização de desligamento e o controle de cor de forma autônoma. Com isso, o módulo central continua com capacidade computacional livre para manter a escuta ininterrupta do ambiente doméstico.

Essa divisão também facilita a expansão do sistema. O módulo central poderia controlar as fitas de LED diretamente, mas isso prenderia os alertas a um único ponto da casa. Como o ESP32 custa bem menos que um segundo Raspberry Pi, é possível instalar um módulo de luz por cômodo sem aumentar na mesma proporção o custo total. Os módulos ESP32 funcionam, assim, como periféricos de baixo custo, replicados conforme a necessidade de cobertura da casa.

## D.2 Envio dos comandos

O módulo central envia os comandos aos módulos ESP32 pela rede Wi-Fi local, por mensagens UDP em difusão (broadcast), de modo que todos os módulos da residência recebem o mesmo comando sem que seja necessário configurar o endereço de cada um. Cada comando informa a categoria, a cor e por quanto tempo a luz deve permanecer acesa; enquanto o som continua sendo detectado, o comando é reenviado a cada segundo, renovando esse tempo. Para sons curtos, como o toque de uma campainha, um único bloco acima do limiar basta para acender a luz, que continua acesa pelo tempo definido para a categoria (2 minutos, no caso da campainha) mesmo depois que o som termina (Seção 4.1 do artigo). Se o módulo central ou a rede falharem, cada ESP32 apaga a luz sozinho ao fim do tempo recebido, sem que ela fique acesa indefinidamente.

## D.3 Sinal de que o sistema está ouvindo

Para que uma falha não passe despercebida, o módulo central também envia aos módulos, a cada segundo, um sinal de que está ouvindo. Esse sinal só é enviado quando o reconhecimento está de fato funcionando: o último bloco foi analisado há menos de 10 segundos e o microfone captou algum som nos últimos 2 minutos, o que detecta, por exemplo, um transmissor sem fio sem bateria. Se o sinal deixar de chegar por 30 segundos, seja porque o módulo central desligou, a rede Wi-Fi caiu, o programa travou ou o microfone ficou mudo, os três primeiros LEDs de cada fita passam a piscar em branco fraco. Se a falha durar mais de 2 minutos e houver internet, o sistema também avisa pelo Telegram, e avisa de novo quando volta a ouvir.

## D.4 Alertas simultâneos

Quando mais de uma categoria está ativa ao mesmo tempo, a fita exibe as cores em ordem de prioridade (emergência, choro, porta e campainha, celular, buzzer e choro de cachorro), de uma de duas formas escolhidas pelo usuário: a fita inteira alterna entre as cores a cada segundo, ou os LEDs exibem as cores intercaladas ao longo da fita.

## D.5 Uso em outro computador

Embora o Raspberry Pi tenha sido adotado como módulo central de referência neste projeto, a camada de software responsável pela captação de áudio e execução da rede YAMNet foi desenvolvida sem dependências específicas do hardware do Raspberry Pi. Isso significa que o núcleo de processamento pode ser executado em qualquer computador compatível com Python, TensorFlow e a biblioteca sounddevice, incluindo um computador doméstico convencional. O uso do Raspberry Pi se justifica pelo baixo consumo energético e pela possibilidade de operação contínua e dedicada, mas não representa um requisito obrigatório para o funcionamento do sistema.

## D.6 Microfone: canais, taxa de amostragem e posicionamento

O kit de microfones de lapela USB usado na versão final é reconhecido como um único dispositivo de dois canais, um por microfone; o sistema grava os dois canais e, a cada bloco, analisa o que captou mais energia sonora, o que permite posicionar cada microfone em um ponto diferente da casa. Microfones que não operam diretamente em 16 kHz são gravados em sua taxa nativa e convertidos para a taxa exigida pela YAMNet.

Além do tipo de microfone, a posição dele na casa influencia a captação. No protótipo, foi usado um kit de dois microfones de lapela sem fio, cujo receptor fica conectado ao módulo central por USB. Assim, cada microfone pode ficar perto de uma fonte de interesse, como a porta de entrada ou o berço, enquanto o módulo central fica em outro ponto da casa, dentro do alcance do sinal. Em contrapartida, os transmissores sem fio funcionam com bateria e precisam ser recarregados. Para cobrir a casa com um único ponto de captação, o ideal seria um microfone omnidirecional, que capta sons de todas as direções, em uma área comum ou de maior circulação. Sons de cômodos distantes ou separados por paredes chegam mais fracos e recebem probabilidades menores da YAMNet. Na série R, a mesma campainha de duas notas atingiu 90% a 6 ou 7 m da entrada, sem paredes no caminho, e apenas 10,5% na cozinha, com uma parede e uma curva entre a fonte e o microfone.

O código do módulo central está na pasta `sistema/`, e o firmware dos módulos de luz, em `sistema/esp32/lumna_esp32/lumna_esp32.ino`.

As referências citadas estão completas na lista de referências do artigo.
