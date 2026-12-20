# Macro Mouse

<p align="center">
  <img src="assets/icon.png" alt="Ícone do Macro Mouse" width="96">
</p>

**Gravador e reprodutor de macros de mouse para Windows.** Grave movimentos, cliques e rolagens, ajuste velocidade e repetições e reproduza a sequência com um atalho — com fail-safe para interromper a qualquer momento.

![Windows](https://img.shields.io/badge/Windows-10%2F11%20x64-0078D4?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)
![Versão](https://img.shields.io/badge/vers%C3%A3o-1.0.0-7869FF?style=flat-square)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-3DA639?style=flat-square)

## Recursos

- **Gravação global:** `F8` inicia a gravação mesmo com a janela em segundo plano.
- **Movimentos, cliques e rolagem:** botões esquerdo, direito e do meio, roda vertical e horizontal.
- **Reprodução ajustável:** velocidade de **0,25x a 3x**, repetições de **0 a 9999** (`0` = infinito) e pausa entre ciclos.
- **Fail-safe:** mover o cursor ao canto superior esquerdo do monitor principal cancela a reprodução.
- **Presets em JSON:** salvos em `%APPDATA%\MacroMouse\presets` e compartilháveis entre máquinas.
- **Multi-monitor com DPI:** coordenadas físicas e `DPI Per-Monitor V2`, funcionando em monitores com escalas diferentes.
- **Interface escura em Tkinter**, com pré-visualização do caminho e da lista de eventos.
- **CLI opcional:** `python macro_mouse.py --cli`.

## Download

| Arquivo | Tamanho | Descrição |
|---|---|---|
| [MacroMouse_Setup_1.0.0.exe](EXE/MacroMouse_Setup_1.0.0.exe) | 16,2 MB | Instalador com atalhos, desinstalador e registro no Windows |
| [MacroMouse.exe](EXE/MacroMouse.exe) | 14,3 MB | Versão portátil (arquivo único, não precisa instalar) |

> **SmartScreen:** o executável não é assinado digitalmente. Se o Windows exibir "O Windows protegeu o PC", clique em **Mais informações → Executar assim mesmo**.

## Como usar

1. Abra o **Macro Mouse** (instalador ou versão portátil).
2. Pressione **`F8`** ou clique em **Gravar macro**.
3. Use o mouse normalmente: movimentos, cliques e rolagens serão registrados.
4. Pressione **`F9`** para encerrar a gravação.
5. Ajuste **velocidade**, **repetições** e **pausa entre ciclos**.
6. Clique em **Reproduzir**. Use **`F9`** ou o fail-safe para interromper.
7. Para guardar a sequência, use **`Ctrl+S`** e dê um nome ao preset.

## Atalhos

| Atalho | Ação |
|---|---|
| `F8` | Iniciar a gravação (global) |
| `F9` | Interromper gravação ou reprodução |
| `F5` | Atualizar a lista de presets |
| `Ctrl+S` | Salvar a macro atual como preset |
| `Ctrl+L` | Carregar o preset selecionado |

## Presets

Os presets ficam em:

```text
%APPDATA%\MacroMouse\presets
```

Cada preset é um arquivo `.json` com os eventos e as coordenadas. O atalho **Presets do Macro Mouse** (criado pelo instalador) abre essa pasta. Como as coordenadas são absolutas, macros gravadas em um monitor podem precisar ser regravadas em um layout diferente.

## Rodando a partir do código

Requisitos: **Windows 10/11 x64** e **Python 3.10+** com Tkinter.

```bat
python -m pip install -r requirements.txt
python macro_mouse.py
```

Ou use os atalhos do projeto:

- `instalar.bat` — instala as dependências.
- `iniciar.bat` — abre a interface gráfica.
- `python macro_mouse.py --cli` — modo de linha de comando.

## Build

Dependências de build (PyInstaller e Pillow):

```bat
python -m pip install -r requirements-build.txt
```

Gerar o executável (onefile, sem console):

```bat
python -m PyInstaller --noconfirm --clean --distpath "build\dist" --workpath "build\work" macro_mouse.spec
```

Saída: `build\dist\MacroMouse.exe`.

Gerar o instalador (requer [Inno Setup 6 ou 7](https://jrsoftware.org/isinfo.php)):

```bat
build_instalador.bat
```

Saída: `EXE\MacroMouse_Setup_1.0.0.exe`.

> `build_exe.bat` faz o build e também instala o executável em `C:\MacroMouse`, cria atalhos e atualiza a cópia portátil. Para apenas compilar, use o comando do PyInstaller acima.

## Estrutura

```text
Macro_v1/
├── macro_mouse.py          # gravação, reprodução, presets e CLI
├── gui.py                  # interface Tkinter
├── macro_mouse.spec        # configuração do PyInstaller
├── version_info.txt        # metadados de versão do EXE
├── installer.iss           # instalador Inno Setup
├── requirements.txt        # dependências de execução
├── requirements-build.txt  # dependências de build
├── LICENSE                 # licença MIT
├── assets/                 # ícones do aplicativo
├── tools/                  # geração de ícone e scripts de instalação
├── EXE/                    # executável portátil e instalador
├── docs/                   # página de apresentação + simulador
└── build_*.bat             # scripts de build
```

## Página de apresentação

A página em [`docs/index.html`](docs/index.html) apresenta o projeto e inclui um **simulador interativo** (gravar, reproduzir, presets, velocidade, repetições e fail-safe) que roda inteiramente no navegador.

Para publicar no **GitHub Pages**:

1. Abra **Settings → Pages** no repositório.
2. Em **Source**, escolha **Deploy from a branch**.
3. Selecione a branch **main** e a pasta **/docs**.
4. Salve e aguarde a URL `https://SEU-USUARIO.github.io/SEU-REPOSITORIO/`.

Os botões de download da página usam `../EXE/...`, então mantenha a pasta `EXE` na raiz do repositório (ou troque os links por URLs de Releases).

## Limitações e avisos

- Funciona apenas no **Windows** (usa `SetCursorPos` e `SendInput` via Win32).
- Grava **mouse**; teclado não faz parte das macros.
- Alguns programas protegidos ou executados como administrador podem ignorar entradas sintéticas.
- O fail-safe considera o canto superior esquerdo do monitor principal (`0, 0`).
- O executável **não é assinado digitalmente**; por isso o SmartScreen pode exibir aviso na primeira execução.

## Licença

Distribuído sob a **licença MIT**. Veja [LICENSE](LICENSE) para o texto completo.

Copyright (c) 2026 Hanthony Reis.
