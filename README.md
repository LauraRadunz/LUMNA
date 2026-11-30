<p align="center">
  <img src="docs/imagens/logo.jpg" width="160" alt="Logo do LUMNA">
</p>

<h1 align="center">LUMNA</h1>
<p align="center">Autonomia auditiva e acessibilidade acústica</p>

---

O LUMNA é o nosso Trabalho de Conclusão de Curso de **Técnico em Informática do IFPR – Campus Cascavel (2026)**.

A ideia surgiu de uma pergunta simples: como uma pessoa surda ou com perda auditiva fica sabendo que a campainha tocou, que o bebê começou a chorar ou que o alarme de incêndio disparou, sem depender de outra pessoa e sem mandar o áudio da própria casa para a nuvem?

Nossa resposta foi um sistema de baixo custo que escuta o ambiente, reconhece esses sons com uma rede neural rodando **no próprio aparelho** e avisa de duas formas: acendendo fitas de LED com uma cor para cada tipo de som e mandando uma mensagem no Telegram.

## Como funciona

```mermaid
flowchart LR
    M[Microfone USB] --> R[Raspberry Pi<br/>YAMNet + regras]
    R -- Wi-Fi / UDP --> E1[ESP32 + fita LED<br/>sala]
    R -- Wi-Fi / UDP --> E2[ESP32 + fita LED<br/>quarto]
    R -- só texto --> T[Telegram]
    C[Celular da pessoa] -- configura --> S[Site no Raspberry]
    S --- R
```

1. O microfone grava blocos de 1,5 segundo.
2. A [YAMNet](https://www.kaggle.com/models/google/yamnet), uma rede pré-treinada do Google que conhece 521 tipos de som, diz a probabilidade de cada um.
3. Nossas regras separam o que interessa em seis categorias e exigem que o som se repita por alguns blocos antes de avisar, para evitar alarmes falsos.
4. O Raspberry manda a cor para os ESP32 de cada cômodo e, se for o caso, uma mensagem no Telegram.

| Categoria | Cor padrão | Exemplos |
|---|---|---|
| Emergência | vermelho | sirenes, alarme de incêndio, detector de fumaça |
| Choro | azul | choro de bebê |
| Porta e campainha | amarelo | campainha, batidas na porta |
| Celular e telefone | verde | toque de celular e de telefone |
| Buzzer e vibração | magenta | campainha vibratória, buzzer |
| Choro de cachorro | ciano | cachorro chorando (vem desligada) |

Pelo celular, a pessoa liga e desliga cada categoria, escolhe as cores, define quanto tempo a luz fica acesa e conecta o próprio bot do Telegram. Nenhum áudio é gravado ou sai da casa.

## O que tem neste repositório

| Pasta | Conteúdo |
|---|---|
| [`sistema/`](sistema) | Versão final: o programa do Raspberry Pi, o site de configuração e o firmware do ESP32. Tem um guia de instalação próprio. |
| [`testes/`](testes) | O código que usamos para calibrar o sistema e os relatórios gerados por ele nas séries de teste R e T. |
| [`docs/`](docs) | Imagens e a lista dos sons usados nos testes. |
| [`artigo/`](artigo) | O artigo do TCC. |

## Rodando

O passo a passo completo (Raspberry, ESP32 e Telegram) está em [`sistema/README.md`](sistema/README.md).

Para só ver o site funcionando, sem microfone e sem TensorFlow, basta ter Python 3 e rodar:

```bash
cd sistema
python3 demo.py
```

e abrir `http://localhost:8080`. O modo demonstração simula os sons de cada categoria.

## Como testamos

Os limiares de cada categoria não saíram de um palpite: foram ajustados ao longo de vários testes, primeiro observando o terminal e depois com relatórios gerados automaticamente pelo próprio código. Em cada teste, uma de nós tocava o som, anotava distância, volume e barreiras no caminho e narrava tudo em áudio, enquanto o programa registrava as probabilidades bloco a bloco.

Os detalhes de cada etapa estão no artigo e na pasta [`testes/`](testes).

## Vídeo e imagens

- Vídeo do sistema funcionando: [LINK DO VÍDEO]
- Fotos do protótipo: [`docs/imagens/`](docs/imagens)

## Autoras

- Laura Radünz Pedro – lauraradunzpedro@gmail.com
- Emanuella Bedim Zaniolo – zaniolo.emanuella@gmail.com

Orientação: Thiago Berticelli Ló e Roberta Vanessa Rojo Parcianello 

## Licença

[ESCOLHER A LICENÇA, por exemplo MIT]
