# Testes de calibração

Aqui está o código que usamos para descobrir quais classes da YAMNet entram em cada categoria e qual limiar faz sentido para cada uma, junto com os relatórios que ele gerou.

## O código

`reconhecimento_testes.py` roda no computador e mostra no terminal, a cada bloco de 1,5 s, as cinco classes mais prováveis, as classes monitoradas e quais "LEDs" acenderiam (os LEDs aqui são simulados com linhas coloridas no terminal).

Ao mesmo tempo, ele grava um relatório em Markdown com:

- as regras usadas naquela sessão (classes, limiar e quantos blocos seguidos são exigidos);
- todo bloco em que alguma regra passou do limiar, com o estado do LED: primeiro bloco esperando confirmação, acionado, mantido, não confirmado ou desligado;
- as classes de choro com 1% ou mais, mesmo sem acender nada;
- qualquer bloco que a gente quisesse guardar: é só apertar Enter (último bloco) ou digitar o número do bloco e apertar Enter.

Para rodar:

```bash
pip install numpy sounddevice tensorflow tensorflow-hub requests
python reconhecimento_testes.py
```

Para escolher o microfone, mude `MICROFONE_INDEX` no começo do arquivo (`python -m sounddevice` mostra a lista). As regras e os limiares ficam no final do arquivo.

## Os relatórios

Na pasta [`relatorios/`](relatorios) estão os relatórios originais, sem edição:

| Série | Data | O que foi testado |
|---|---|---|
| R1 a R4 | 20/11/2026 | campainha real da casa, alcance e a origem da classe *buzzer* |
| R5 a R7 | 20/11/2026 | portas fechando e batidas, em várias distâncias e limiares |
| R8 | 20/11/2026 | campainha de duas notas até mais de 10 m |
| R9 a R12 | 20 e 22/11/2026 | choro de adultos, de bebês e de cachorro |
| R13 | 22/11/2026 | notificações e toques de um celular Android |
| T1 | 23/11/2026 | choro e toques de celular a poucos centímetros, 3 m e 6 m |
| T2 | 23/11/2026 | sirenes e alarmes de emergência a poucos centímetros, 3 m e 6 m |

Os números dos blocos nos relatórios batem com os que citamos no artigo, então dá para conferir cada resultado.

Uma observação: nos cabeçalhos dos relatórios, o limiar aparece arredondado sem casa decimal (por exemplo, 6,5% aparece como "6%" e 1,5% como "2%"). Isso já foi corrigido no código desta pasta.

Os sons que usamos estão listados em [`docs/sons-de-teste.md`](../docs/sons-de-teste.md).
