# Apêndice C – Interface de configuração, Telegram e privacidade

Complemento da Seção 4.4 do artigo "LUMNA: Sistema Integrado de Reconhecimento e Alerta Visual de Sons Domésticos para Pessoas com Deficiência Auditiva utilizando Inteligência Artificial e IoT".

## C.1 Como a interface é servida

Para a configuração do sistema, foi desenvolvida uma interface web servida pelo próprio módulo central e acessível por qualquer celular ou computador conectado à mesma rede Wi-Fi da residência. A interface foi construída com HTML, CSS e JavaScript, e o servidor que a disponibiliza foi escrito em Python com o módulo http.server, da biblioteca padrão da linguagem, sem frameworks como o Flask, para que não fosse necessário instalar pacotes adicionais. Esse servidor roda no mesmo programa que executa a YAMNet. Por não depender de servidores externos, ela mantém a proposta de processamento local: as preferências e as credenciais do usuário ficam armazenadas apenas no dispositivo.

## C.2 Funções da interface

Pela interface, o usuário:

- ativa ou desativa cada categoria (uma categoria desativada não acende a luz nem gera notificação);
- escolhe a cor de cada categoria em uma paleta ou em um seletor livre de cores;
- testa a cor diretamente na fita de LED;
- define por quanto tempo a luz permanece acesa após o som;
- escolhe como a fita exibe vários alertas simultâneos;
- ajusta o ganho do microfone;
- ouve os últimos segundos captados, que ficam apenas na memória e nunca são gravados;
- desliga o aparelho com segurança antes de tirá-lo da tomada.

A interface também mostra os alertas ativos no momento, os módulos ESP32 conectados, o microfone em uso, com um indicador do nível sonoro captado, e um histórico dos alertas recentes, sem armazenar nenhum áudio.

## C.3 Conexão com o Telegram

A conexão com o Telegram é feita por um tutorial passo a passo na própria interface:

1. o usuário cria o seu bot por meio do BotFather;
2. cola o token gerado em um campo da interface;
3. envia uma mensagem de início ao bot;
4. pede que o sistema identifique a conversa, o que dispensa conhecer o identificador do chat.

O token não fica gravado no código: ele é validado junto ao Telegram e armazenado em um arquivo no módulo central com permissão de leitura restrita, e a interface nunca o exibe por completo. Dessa forma, o mesmo código pode ser instalado para diferentes usuários sem expor credenciais. Como o módulo central opera sem tela, o sistema envia pelo Telegram, a cada inicialização, o endereço da interface.

## C.4 Privacidade e segurança

O sistema trata de forma diferente três tipos de informação:

- **Áudio:** é analisado apenas no módulo central e nunca é gravado em disco nem enviado para fora da rede doméstica. A função de ouvir os últimos segundos usa somente os cerca de 9 segundos mais recentes, mantidos na memória.
- **Notificações do Telegram:** contêm apenas a categoria do alerta e o horário, além do endereço da interface quando o aparelho liga, e dependem de internet.
- **Reconhecimento, luzes e interface:** funcionam sem internet, mas precisam da rede Wi-Fi local, pois é por ela que o módulo central se comunica com os módulos ESP32. A internet só é necessária na primeira vez que o sistema é ligado, para baixar o modelo YAMNet, que depois fica salvo no módulo central.

Como limitação, a interface e os comandos enviados aos módulos não têm senha: qualquer aparelho conectado à mesma rede Wi-Fi pode abrir a interface, alterar as configurações e ouvir os últimos segundos captados, ou enviar comandos às fitas de LED. Em uma versão futura, a interface deveria exigir senha e os comandos deveriam ser autenticados.

O código da interface está em `sistema/web/index.html` e `sistema/servidor_web.py`, e o da integração com o Telegram, em `sistema/telegram_bot.py`.
