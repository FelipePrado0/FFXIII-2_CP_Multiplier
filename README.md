# Multiplicador de CP — Final Fantasy XIII-2 (Steam)

Script externo em Python que multiplica o CP (Crystarium Points) ganho ao
final de cada batalha, por um fator configurável. Não existe trainer público
com essa função — as tabelas da comunidade só oferecem "Infinite CP"
(congelar o valor), não multiplicador de ganho. Este projeto foi feito do zero.

- **Jogo:** FINAL FANTASY XIII-2 (Steam)
- **Executável:** `...\steamapps\common\FINAL FANTASY XIII-2\alba_data\prog\win\bin\ffxiii2img.exe`
- **Arquitetura do jogo:** 32-bit (ponteiros de 4 bytes)
- **Script final:** [`cp_multiplier.py`](cp_multiplier.py)

---

## Índice

1. [Como funciona (visão geral)](#1-como-funciona-visão-geral)
2. [Por que NÃO usamos injeção de código (lição aprendida)](#2-por-que-não-usamos-injeção-de-código-lição-aprendida)
3. [Como achar os ponteiros do zero (Cheat Engine)](#3-como-achar-os-ponteiros-do-zero-cheat-engine)
4. [Os valores encontrados](#4-os-valores-encontrados)
5. [O código explicado](#5-o-código-explicado)
6. [Como usar](#6-como-usar)
7. [Troubleshooting](#7-troubleshooting)

---

## 1. Como funciona (visão geral)

O script **não modifica o código do jogo**. Ele roda como processo separado,
lê o valor de CP na memória do jogo em loop (polling a cada 50ms) e, quando
detecta que uma batalha terminou (CP subiu e depois estabilizou), escreve o
valor multiplicado **uma única vez**.

```
┌─────────────────────┐          ┌──────────────────────────┐
│   ffxiii2img.exe    │          │    cp_multiplier.py      │
│   (jogo rodando)    │          │    (processo separado)   │
│                     │          │                          │
│  memória:           │ ◄─read── │  loop 50ms:              │
│   CP Serah = 374    │          │   1. lê CP via ponteiro  │
│   CP Noel  = 644    │ ──write► │   2. detecta ganho       │
│                     │          │   3. espera estabilizar  │
└─────────────────────┘          │   4. escreve CP × X      │
                                 └──────────────────────────┘
```

### Fluxo de decisão por personagem (a cada tick de 50ms)

```
                        ┌──────────────┐
                        │ lê CP atual  │
                        └──────┬───────┘
                               │
                ┌──────────────┴──────────────┐
                │  valor mudou desde o último │
                │          tick?              │
                └──┬────────────────────────┬─┘
              sim  │                        │ não
                   ▼                        ▼
        ┌─────────────────────┐   ┌────────────────────┐
        │ subiu? marca        │   │ stable_count += 1  │
        │ rising = True       │   └─────────┬──────────┘
        │ stable_count = 0    │             │
        └─────────────────────┘             ▼
                                ┌───────────────────────────┐
                                │ rising == True  E          │
                                │ stable_count == 12 (~0.6s)?│
                                └──────┬────────────────────┘
                                       │ sim
                                       ▼
                          ┌─────────────────────────────┐
                          │ ganho = atual - baseline    │
                          │ escreve atual + ganho×(X-1) │
                          │ baseline = novo valor       │
                          │ rising = False              │
                          └─────────────────────────────┘

        Caso especial: CP CAIU abaixo do baseline (gastou no
        Crystarium) → só realinha baseline, NÃO multiplica.
```

A espera de estabilização (12 ticks × 50ms ≈ 0.6s sem mudança) existe porque
o jogo **anima** o CP subindo gradualmente na tela de resultado — o valor na
memória é incrementado em vários passos pequenos, não de uma vez. Multiplicar
durante a animação causaria multiplicação em cadeia (ver seção 2).

---

## 2. Por que NÃO usamos injeção de código (lição aprendida)

A primeira tentativa foi a abordagem clássica de trainer: **Cheat Engine
Auto Assembler**, hookando a instrução que soma CP ao total:

```asm
ffxiii2img.exe+58ECB9:  add [ecx+edx+0002BD18],esi   ; esi = CP a somar
```

O hook inseria `imul esi,[cpMultiplier]` antes do `add`. **Resultado: CP
explodiu para centenas de milhares.**

### Causa raiz

Essa instrução não roda uma vez por batalha — ela roda **dezenas de vezes**,
porque é o loop da animação de CP subindo na tela. Cada tick da animação
soma um pedacinho do CP, e o hook multiplicava **cada pedacinho**,
compondo exponencialmente:

```
SEM hook:   tick1 +10 │ tick2 +10 │ tick3 +10 │ ... = +57 total ✓
COM hook:   tick1 +20 │ tick2 +20 │ tick3 +20 │ ... = +114... e o jogo
            recalcula os ticks restantes sobre o total inflado → bola de neve
```

### Segunda lição: breakpoint em jogo = risco de deadlock

Ao tentar diagnosticar com breakpoint no disassembler (`Toggle Breakpoint`
em `58ECB9`), o jogo congelou **permanentemente** — mesmo removendo o
breakpoint. Causa: a thread pausada segurava um lock interno; as outras
threads ficaram esperando pra sempre. Única saída: matar o processo
(Gerenciador de Tarefas → Finalizar `ffxiii2img.exe`). O save em disco não
é afetado, só o estado em RAM.

**Conclusão:** para valores animados em tela, abordagem externa (polling
pós-estabilização) é mais segura que hook de instrução. O hook exigiria
achar o ponto "one-shot" do cálculo de recompensa, que fica mais fundo na
lógica de fim de batalha — trabalho de engenharia reversa bem maior.

---

## 3. Como achar os ponteiros do zero (Cheat Engine)

Todo o procedimento para reconstruir os valores caso um patch do jogo os
invalide. Requisitos: Cheat Engine (rodar como administrador) e o jogo aberto.

### 3.1 Achar o endereço "cru" do CP

1. **File → Open Process** → seleciona `ffxiii2img.exe`.
2. No jogo, abre o menu Crystarium e anota o CP exato do personagem.
3. No CE: **Scan Type = Exact Value**, **Value Type = 4 Bytes**, digita o
   CP → **First Scan**.
4. Muda o CP no jogo (ganha em batalha ou gasta no Crystarium).
5. Digita o novo valor → **Next Scan**. Repete até sobrar 1–2 endereços.

> Resultado típico: 2 endereços. Podem ser (a) dois personagens com o mesmo
> CP, ou (b) valor real + cópia de display. Para distinguir: **gaste** CP com
> um personagem só e veja qual endereço cai (ganhar não separa, porque os
> dois personagens ganham juntos).

### 3.2 Problema: o endereço cru morre a cada restart

O CP vive no heap — realocado a cada execução do jogo. O endereço achado
(ex: `1C31EDA8`) só vale para a sessão atual. A solução é o **pointer scan**:
achar um caminho estável partindo de um endereço fixo do executável.

```
                 FIXO (não muda nunca*)          DINÂMICO (muda a cada boot)
        ┌───────────────────────────────┐      ┌──────────────────────────┐
        │ ffxiii2img.exe + 0x04D5B798   │─────►│ base do bloco de dados   │
        │ (endereço estático no exe)    │ lê   │ (ex: 1C31E100 hoje,      │
        └───────────────────────────────┘ ptr  │  1C493100 amanhã)        │
                                               └────────────┬─────────────┘
                                                            │ + offset
                                                            ▼
                                               ┌──────────────────────────┐
                                               │ CP do personagem         │
                                               └──────────────────────────┘
        * só muda se a Square lançar patch no exe
```

### 3.3 Pointer scan

1. Clica direito no endereço do CP na lista → **Pointer scan for this address**.
2. Na janela de opções: deixa os padrões (`Max level 7`, `Max offsets per
   node 3`, `Maximum offset value 4095`) → OK → salva o arquivo `.PTR`.
3. Resultado: milhares de caminhos. **Prefira os de MENOS offsets** (1 nível
   é o ideal — mais simples e mais estável).

No nosso caso, os melhores candidatos foram:

```
"ffxiii2img.exe"+04D5B798  →  offset CA8  →  CP
"ffxiii2img.exe"+04D5B7A4  →  offset CA8  →  CP   (alternativas, mesmo destino)
"ffxiii2img.exe"+04D5B7B0  →  offset CA8  →  CP
```

### 3.4 Validar a estabilidade do ponteiro

1. Na tabela principal: **Add Address Manually** → marca **Pointer**.
2. Campo de baixo (base): `ffxiii2img.exe+04D5B798`
3. Campo de cima (offset): `CA8`
4. O campo "Address" no topo deve resolver e mostrar o CP atual → OK.
5. **Teste decisivo:** fecha o jogo, reabre, recarrega o save, reatacha o CE
   (Open Process de novo — obrigatório). Se a entrada continuar mostrando o
   CP correto **sem re-scan**, o ponteiro é estável. ✅

### 3.5 Achar o segundo personagem

Com Serah e Noel com CP **diferente** (gasta com um deles), re-scan pelo
valor de cada um. Os personagens ficam no mesmo bloco de memória, com
distância fixa entre si:

```
endereço Serah:  1C493DA8          (base + CA8)
endereço Noel:   1C490DC0          (base + CA8 − 2FE8)
diferença:       0x2FE8  (stride do bloco de personagem)
```

Logo o Noel usa a **mesma base**, offset `CA8 − 2FE8 = −2340`. Valida no CE
com Add Address Manually → Pointer → base igual → offset `-2340`.

---

## 4. Os valores encontrados

| Item | Valor |
|---|---|
| Base estática | `ffxiii2img.exe + 0x04D5B798` (lê ponteiro de 4 bytes) |
| Offset Serah | `+0xCA8` |
| Offset Noel | `+0xCA8 − 0x2FE8` (= `−0x2340`) |
| Stride entre personagens | `0x2FE8` |
| Tipo do valor | inteiro sem sinal, 4 bytes |
| Instrução que escreve CP (animação) | `ffxiii2img.exe+58ECB9: add [ecx+edx+0002BD18],esi` |

> A instrução em `58ECB9` está documentada só como referência de engenharia
> reversa — **não** hookar nela (seção 2).
>
> Para monstros/DLC ou outros slots de personagem, o padrão provável é o
> mesmo bloco com múltiplos do stride `0x2FE8` — não verificado.

---

## 5. O código explicado

[`cp_multiplier.py`](cp_multiplier.py) — Python puro, só `ctypes` (WinAPI),
zero dependências externas.

### Estrutura

```
cp_multiplier.py
├── Configuração
│   ├── PROCESS_NAME    = "ffxiii2img.exe"
│   ├── BASE_OFFSET     = 0x04D5B798
│   ├── CHARACTERS      = {"Serah": 0xCA8, "Noel": 0xCA8 - 0x2FE8}
│   ├── CP_MULTIPLIER   = 2        ← fator desejado, edite aqui
│   ├── POLL_INTERVAL   = 0.05     ← 50ms entre leituras
│   └── STABLE_TICKS    = 12       ← 12×50ms = 0.6s parado = "estabilizou"
│
├── WinAPI (ctypes)
│   ├── get_pid()          → CreateToolhelp32Snapshot + Process32First/Next
│   │                        acha o PID pelo nome do exe
│   ├── get_module_base()  → Module32First/Next
│   │                        acha o endereço-base do exe na memória
│   │                        (necessário p/ resolver "exe+04D5B798")
│   ├── read_u32()         → ReadProcessMemory, 4 bytes
│   └── write_u32()        → WriteProcessMemory, 4 bytes
│
├── class CpTracker        → máquina de estados por personagem (1 instância
│   └── tick()               p/ Serah, 1 p/ Noel; implementa o fluxograma
│                             da seção 1)
│
└── main()
    ├── acha PID, abre handle (OpenProcess), acha base do exe
    └── loop infinito:
        ├── resolve base_ptr = read_u32(exe_base + BASE_OFFSET)
        │   (re-resolve a CADA tick — se o jogo realocar, se adapta sozinho)
        └── tracker.tick(handle, base_ptr) para cada personagem
```

### Estados do `CpTracker`

```
   baseline  = último total "oficial" (pós-multiplicação ou pós-gasto)
   rising    = True se detectou subida desde o último acerto
   stable_count = ticks consecutivos sem mudança

   IDLE ──(CP subiu)──► RISING ──(0.6s sem mudar)──► APLICA ──► IDLE
    │                                                 │
    └──(CP caiu: gasto no Crystarium)◄────────────────┘
        realinha baseline, sem multiplicar
```

### Detalhes que importam

- **`OpenProcess` com direitos mínimos** (`VM_READ | VM_WRITE | VM_OPERATION
  | QUERY_INFORMATION` = `0x0438`): suficiente para ler/escrever memória.
  Ainda assim exige **executar como administrador** (o processo do jogo nega
  acesso a processos não-elevados — erro 5, ACCESS_DENIED).
- **Ponteiro de 4 bytes**: o jogo é 32-bit; ler 8 bytes leria lixo junto.
- **Escrita idempotente**: escreve `atual + ganho×(X−1)` uma vez e atualiza
  o `baseline` para o valor escrito — a própria escrita não re-dispara o
  detector (a subida causada pela escrita chega com `stable_count` zerado e
  vira o novo platô).
- **Gasto não multiplica**: queda de valor só realinha o `baseline`.

---

## 6. Como usar

1. Abre o jogo (Steam), carrega o save.
2. Edita o multiplicador se quiser: linha `CP_MULTIPLIER = 2` do script.
3. PowerShell **como administrador**:
   ```powershell
   python c:\Projetos\Projects\Games\ff13-2\cp_multiplier.py
   ```
4. Saída esperada:
   ```
   Attach OK. PID=4936 base=0x370000
   Multiplicador: 2x | personagens: Serah, Noel
   [Serah] CP inicial: 188
   [Noel] CP inicial: 458
   ```
5. Joga normalmente. A cada batalha:
   ```
   [Serah] ganhou 186 CP -> 2x = 372 (total: 560)
   [Noel] ganhou 186 CP -> 2x = 372 (total: 830)
   ```
6. **Ctrl+C** para encerrar. O script pode ser ligado/desligado a qualquer
   momento sem afetar o jogo.

Teste validado em 2026-07-09: batalha de 186 CP, ambos personagens
receberam 372 (2×), uma única escrita, sem efeitos colaterais.

---

## 7. Troubleshooting

| Sintoma | Causa | Solução |
|---|---|---|
| `Processo ffxiii2img.exe nao encontrado` | Jogo fechado | Abre o jogo antes do script |
| `Falha ao abrir processo` (erro 5) | Terminal sem privilégio admin | PowerShell como administrador |
| CP inicial mostra número gigante/lixo | Ponteiro quebrou (patch do jogo?) | Refaz seção 3 (scan + pointer scan) |
| Ganho não multiplica | Animação mais lenta que 0.6s de pausa? | Aumenta `STABLE_TICKS` (ex: 20) |
| Multiplicou duas vezes numa batalha | Animação pausou >0.6s no meio | Aumenta `STABLE_TICKS` |
| Jogo congelou usando Cheat Engine | Breakpoint em thread com lock | Nunca usar breakpoint; se travar: matar processo, save em disco fica intacto |
| Após reiniciar o jogo, CE mostra `??` | CE não reatachado | File → Open Process de novo |

### Cuidados

- **Não salvar o jogo** se algum valor parecer errado — recarrega o save antes.
- Multiplicadores absurdos (ex: 1000x) podem estourar limites internos do
  jogo (o Crystarium compara contra `0x000F423F` = 999.999 em alguns pontos).
  Fica abaixo disso.
- Uso single-player/offline. Sem componente online no FF13-2, sem risco de ban.
