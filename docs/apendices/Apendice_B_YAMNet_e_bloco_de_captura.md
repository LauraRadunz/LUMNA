# Apêndice B – Funcionamento da YAMNet e escolha do bloco de captura

Complemento das Seções 3.3 e 4.3 do artigo "LUMNA: Sistema Integrado de Reconhecimento e Alerta Visual de Sons Domésticos para Pessoas com Deficiência Auditiva utilizando Inteligência Artificial e IoT".

## B.1 Como a YAMNet processa o áudio

No presente sistema, utiliza-se a rede neural YAMNet, desenvolvida pela Google, em sua forma pré-treinada original, sem módulos externos de extração de características nem classificador secundário. O modelo funciona como uma cadeia única de processamento, ilustrada na Figura 1 do artigo.

Primeiro, o áudio, capturado em mono a 16 kHz, é convertido internamente em um espectrograma Mel: uma representação que organiza a energia do som por faixa de frequência ao longo do tempo, como uma partitura visual em que cada ponto indica a intensidade de uma frequência em um instante. Essa representação passa por uma rede convolucional da arquitetura MobileNet [Howard et al. 2017], feita para dispositivos de baixo poder computacional.

Na saída, o modelo entrega 521 pontuações entre 0 e 1, uma para cada classe sonora derivada da ontologia AudioSet [Gemmeke et al. 2017, TensorFlow s.d.].

## B.2 O que significam as pontuações

Essas pontuações são independentes entre si: cada uma indica a confiança do modelo naquela classe, e elas não somam 100%. Por isso, várias classes podem ter pontuação alta ao mesmo tempo, e um valor baixo, como 2%, não significa "2% de chance", mas apenas uma confiança pequena naquela classe. Na prática, isso permite que a rede indique mais de um som no mesmo trecho de áudio, característica aproveitada pelo algoritmo descrito na Seção 4.1 do artigo. No artigo, por simplicidade, essas pontuações são chamadas de probabilidade e expressas em porcentagem.

## B.3 Escolha do bloco de captura de 1,5 segundo

A duração de cada bloco de captura foi definida nos testes preliminares (Seção 4.2.1 do artigo), comparando blocos entre 0,5 e 3,0 segundos. Sons breves, como a campainha e o apito do micro-ondas, e sons contínuos, como a sirene e o choro de bebê, foram reproduzidos várias vezes com cada duração. Blocos curtos (0,5 segundo) dividiam os sons breves entre dois blocos, o que baixava a probabilidade e, às vezes, impedia que o limiar fosse atingido. Blocos longos (acima de 2,0 segundos) diluíam esses mesmos sons no meio de outros ruídos do ambiente. A duração de 1,5 segundo foi a que menos perdeu sons breves sem prejudicar os contínuos e foi adotada como padrão. Trechos curtos como esse também são comuns na classificação de sons ambientais: Piczak [Piczak 2015], por exemplo, analisou o áudio em segmentos de cerca de 0,95 e 2,3 segundos.

Esses testes não tiveram registro numérico, apenas a observação das autoras. O resultado, porém, é coerente com a forma como a probabilidade de cada bloco é calculada: como ela é a média das janelas internas da YAMNet, um som breve dentro de um bloco longo pesa pouco nessa média. Com 1,5 segundo, os sons das quatro etapas da Seção 4.2 do artigo foram reconhecidos de forma satisfatória (Seção 5.1 do artigo). Uma comparação registrada entre durações diferentes fica como possível refinamento.

## B.4 Bloco de captura e janela interna da YAMNet

A janela de 1,5 segundo é o bloco de captura controlado pelo programa em Python e não deve ser confundida com a janela interna da YAMNet. Segundo a documentação do modelo, a rede analisa o áudio em janelas fixas de 0,96 segundo, avançando 0,48 segundo de cada vez, ou seja, com 50% de sobreposição [TensorFlow s.d.]. A duração de 0,96 segundo foi definida no treinamento e não pode ser alterada sem treinar a rede novamente; já o avanço de 0,48 segundo é um parâmetro de configuração, mantido neste trabalho no valor padrão. Assim, cada bloco de 1,5 segundo é dividido pela YAMNet em janelas sobrepostas de 0,96 segundo, e a escolha do bloco define apenas de quanto em quanto tempo o sistema analisa o ambiente e responde a ele.

As referências citadas estão completas na lista de referências do artigo.
