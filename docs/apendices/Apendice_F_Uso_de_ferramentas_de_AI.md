# Apêndice F – Uso de ferramentas de AI generativa

Versão completa da Seção 7 (Ferramentas de Apoio à Pesquisa e Redação) do artigo "LUMNA: Sistema Integrado de Reconhecimento e Alerta Visual de Sons Domésticos para Pessoas com Deficiência Auditiva utilizando Inteligência Artificial e IoT".

## F.1 Na pesquisa e na redação

Durante o desenvolvimento deste trabalho, foram utilizadas ferramentas de AI generativa como apoio em etapas específicas, todas registradas na declaração de uso de AI generativa que acompanha o artigo.

- No início do trabalho, o Gemini foi usado para orientar a estrutura de um artigo científico.
- Gemini e Claude foram usados na revisão ortográfica, gramatical, de coesão e de coerência dos textos escritos pelas autoras e no aprimoramento da redação de trechos em que elas já haviam reunido as informações, como a descrição e os resultados dos testes.
- O Claude fez a formatação final no modelo da SBC.
- ChatGPT, Gemini e Claude auxiliaram na busca de referências bibliográficas, como complemento das buscas manuais, e na identificação de erros no código.
- O NotebookLM foi usado apenas para transcrever literalmente os áudios gravados durante os testes.
- O Gemini também gerou a imagem da logo, a partir do nome e da descrição do sistema definidos pelas autoras.

## F.2 No código

O ChatGPT foi usado para adaptar o código de testes das autoras, acrescentando a função que grava os relatórios de cada sessão com os dados definidos por elas.

O Claude foi usado no firmware do ESP32 e na adaptação do código das autoras para a versão final no Raspberry Pi, mantendo a lógica de reconhecimento desenvolvida por elas e acrescentando a comunicação com o ESP32, o tempo de luz acesa, o cooldown e a leitura de dois microfones. Esse apoio se justifica porque a programação de microcontroladores e a integração entre placas não fazem parte do curso técnico em informática cursado pelas autoras, e aprender esses conteúdos desde o início não seria viável dentro do prazo do trabalho, conciliado com as demais atividades do curso.

O Claude também foi usado na construção da interface web de configuração, a partir da estrutura, dos requisitos e dos casos de uso definidos pelas autoras, e na criação de um modo de demonstração, baseado no código delas, que simula os sons de cada categoria para testar a interface e os módulos ESP32 sem microfone.

## F.3 Nas figuras, nos números e no repositório

O Claude deu suporte ao cálculo das medianas apresentadas na Seção 5.1 do artigo, a partir dos valores registrados pelo sistema, para evitar erros numéricos, desenhou a Figura 7 a partir do conteúdo definido pelas autoras e ajudou a organizar os arquivos do projeto para o repositório público no GitHub, formato com o qual as autoras não tinham experiência.

## F.4 Autoria

A concepção do sistema, o nome, a escolha das tecnologias, o código de reconhecimento e sua lógica de filtragem, a definição das categorias e dos limiares, o planejamento e a execução de todos os testes, a pesquisa bibliográfica e a produção do conteúdo do artigo são de autoria das autoras. Todo conteúdo produzido com apoio de AI foi revisado por elas: as referências foram conferidas na fonte original, os números e as medianas foram conferidos com os relatórios de teste e o código foi testado em execução.
