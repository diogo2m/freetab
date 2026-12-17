# FreeTab

Gerenciamento automático de guias do navegador com **motor heurístico local baseado em YAML** + **extensão mínima (Manifest V3)**.

## Arquitetura

- **Motor local (Python)**: lê um arquivo YAML de regras, gera um plano (`ActionPlan`) com agrupamentos em **Tab Groups** nativos e arquivamentos em **Markdown** (título + URL + data/categoria), e expõe uma CLI + servidor local (`127.0.0.1:8765`).
- **Extensão mínima (`extension/`)**: conecta ao servidor local via WebSocket, envia o snapshot das guias abertas e aplica os comandos de agrupar (`chrome.tabGroups`) e fechar guias já arquivadas.

## Instalação

### 1. Motor local (Python + uv)

```bash
cp config.example.yaml config.yaml
uv sync
```

### 2. Extensão do navegador (Chrome / Brave / Edge)

1. Abra `chrome://extensions` (ou `brave://extensions`).
2. Ative o **Modo do desenvolvedor** (canto superior direito).
3. Clique em **Carregar sem compactação** (*Load unpacked*) e selecione a pasta `extension/` deste repositório.

## Uso

### 1. Suba o servidor local

```bash
uv run freetab serve --config config.yaml
```

### 2. Preview (dry-run) e Aplicar

Pela CLI (em outro terminal) ou direto pelo **popup da extensão**:

```bash
# Simula e exibe o que será agrupado, arquivado e ignorado (não altera nada)
uv run freetab preview

# Salva os arquivos Markdown em disco e aplica Tab Groups + fechamento no browser
uv run freetab apply

# Desfaz o último apply (desagrupa, reabre guias fechadas e restaura Markdown)
uv run freetab undo

# Refaz o último undo
uv run freetab redo
```

### Utilitários offline

```bash
# Valida a sintaxe do seu YAML
uv run freetab validate --config config.yaml

# Simula regras offline a partir de um arquivo JSON de guias
uv run freetab simulate --config config.yaml --input snapshot.json
```
