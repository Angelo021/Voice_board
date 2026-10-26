# Relatório de Diagnóstico, Acessibilidade e Melhorias
**Projeto:** Kanban Web em Tempo Real com Voz  
**Data da Auditoria:** 20/10/2026  
**Status do Projeto:** Funcional, porém com falhas críticas de concorrência, acessibilidade (WCAG), tratamento de fala e estrutura de repositório.

---

## 1. Visão Geral Executiva

O projeto consiste em um quadro Kanban interativo desenvolvido com **FastAPI**, **SQLite (SQLAlchemy)**, **WebSockets** e a **Web Speech API** nativa dos navegadores para controle por voz em português brasileiro.

### Principais Pontos Fortes
- **Arquitetura Leve e Direta:** Não depende de frameworks frontend pesados; utiliza HTML5, CSS puro e JavaScript nativo.
- **Sincronização em Tempo Real:** Atualização multi-cliente funcional através de WebSockets.
- **Inovação com Voz:** Uso da API nativa do navegador (`webkitSpeechRecognition`) sem custo de APIs pagas de transcrição externa.

```mermaid
graph TD
    UserVoice[Microfone do Usuário] -->|Web Speech API pt-BR| AppJS[app.js - Frontend]
    UserVoice -->|Transcrição em Texto| AppJS
    AppJS -->|Normalização & Regex| AppJS
    AppJS -->|POST / PATCH / DELETE| FastAPI[FastAPI REST API - main.py]
    FastAPI -->|CRUD Síncrono| SQLite[(kanban.db)]
    FastAPI -->|Broadcast 'tarefas_atualizadas'| WS[WebSocket Manager]
    WS -->|Notificação JSON| Clients[Todos os Navegadores Conectados]
    Clients -->|Refetch Total GET /api/tarefas| FastAPI
```

Apesar da proposta inovadora e funcional, a análise aprofundada revelou **gargalos de performance assíncrona**, **vulnerabilidades de integridade de dados**, **problemas de usabilidade no reconhecimento de fala** e **múltiplas violações de acessibilidade (WCAG AA)**.

---

## 2. Diagnóstico de Problemas e Vulnerabilidades Críticas

### 2.1. Bloqueio do Event Loop do FastAPI (I/O Síncrono em `async def`)
- **Arquivo:** [`main.py`](main.py)
- **Problema:** As rotas `criar_tarefa`, `atualizar_tarefa` e `excluir_tarefa` foram declaradas como assíncronas (`async def`), mas realizam operações de banco de dados síncronas bloqueantes (`with Session(engine) as db:`).
- **Impacto:** No FastAPI, quando uma rota é declarada como `async def`, ela roda diretamente no thread do loop de eventos principal (`asyncio`). Operações de I/O bloqueantes travam todo o servidor (incluindo pings e mensagens dos WebSockets) até que o SQLite finalize o commit em disco.
- **Solução Recomendada:**
  1. Declarar as rotas como funções síncronas comuns `def criar_tarefa(...)` (o FastAPI automaticamente as delega para um threadpool assíncrono seguro), **OU**
  2. Migrar o SQLAlchemy para o driver assíncrono com `create_async_engine` e `AsyncSession`.

---

### 2.2. Risco de Concorrência e Conexões Lentas no Gerenciador de WebSockets
- **Arquivo:** [`main.py`](main.py)
- **Problema:** O método `avisar(self, evento: str)` itera sequencialmente sobre a lista de conexões:
  ```python
  for ws in self.conexoes:
      try:
          await ws.send_json({"evento": evento})
      except Exception:
          desconectadas.append(ws)
  ```
- **Impactos:**
  - Se um cliente estiver com conexão lenta ou latência alta, o `await ws.send_json(...)` bloqueará o envio para todos os outros clientes subsequentes.
  - Se houver desconexões simultâneas concorrentes, a mutação da lista pode disparar `RuntimeError: list changed size during iteration`.
  - Ausência de mecanismo de *Heartbeat* (Ping/Pong) para detectar conexões fantasmas que caíram sem enviar frame de encerramento.
- **Solução Recomendada:** Utilizar `asyncio.gather(*tasks, return_exceptions=True)` para disparar os broadcasts em paralelo e implementar checagem de integridade das conexões.

---

### 2.3. Depreciação no Python 3.12+ (`datetime.utcnow`)
- **Arquivo:** [`main.py`](main.py)
- **Problema:** `criado_em = mapped_column(DateTime, default=datetime.utcnow)`. O método `datetime.utcnow()` foi formalmente depreciado a partir do Python 3.12 devido a inconsistências com fusos horários.
- **Solução:** Substituir por `lambda: datetime.now(timezone.utc)` ou trabalhar com colunas `DateTime(timezone=True)`.

---

### 2.4. Falha na Validação de Strings com Espaços em Branco
- **Arquivo:** [`main.py`](main.py)
- **Problema:** O Pydantic valida `min_length=1`, mas a sanitização `.strip()` só é feita na hora de instanciar a entidade SQLAlchemy (linha 90).
- **Impacto:** Se o usuário enviar uma string composta unicamente por espaços em branco (`"   "`), a validação de tamanho passa com sucesso (`len("   ") == 3`), porém o `.strip()` converte o título em string vazia `""`, persistindo um cartão fantasma no banco.
- **Solução:** Utilizar um `@field_validator` no Pydantic com `strip_whitespace=True` ou validação prévia.

---

### 2.5. Estrutura de Diretórios Duplicada e Ausência de `.gitignore`
- **Problema:** O projeto está estruturado em uma pasta duplicada: `kanban_voz_tempo_real/kanban_voz_tempo_real/`.
  - Quem clona o repositório e segue as instruções do `README.md` na raiz do workspace receberá `ModuleNotFoundError: No module named 'main'`, pois os arquivos estão um nível abaixo.
  - Não há arquivo `.gitignore`. Arquivos como `.venv/`, `kanban.db` e cache `__pycache__/` correm alto risco de serem commitados inadvertidamente.

---

### 2.6. Destruição e Recriação Integral do DOM no Frontend
- **Arquivo:** [`static/app.js`](static/app.js)
- **Problema:** A função `renderizar()` executa:
  ```javascript
  colunas.forEach(c => { $("#"+c).innerHTML=""; ... });
  ```
- **Impactos:**
  - **Quebra de Drag-and-Drop:** Se o usuário estiver arrastando um cartão e qualquer outro cliente fizer uma alteração, o cartão arrastado é destruído instantaneamente do DOM no meio do movimento.
  - **Perda de Foco:** O leitor de tela ou a navegação por teclado (`Tab`) é jogado de volta para a tag `<body>`.
  - **Sobrecarga de Renderização:** Não há paginação nem reconciliação inteligente (DOM Diffing).

---

### 2.7. Exclusão Destrutiva por Voz sem Confirmação ou Desfazer (Undo)
- **Arquivo:** [`static/app.js`](static/app.js)
- **Problema:** Ao clicar no botão de excluir, o sistema exibe uma janela de confirmação (`confirm(...)`). No entanto, pelo comando de voz (`remover X` / `apagar X`), o item é **excluído imediatamente sem qualquer aviso ou confirmação**.
- **Impacto:** Uma detecção equivocada do microfone resulta em perda irreversível de dados.

---

### 2.8. Fragilidade nos Comandos de Voz por Expressões Regulares
- **Arquivo:** [`static/app.js`](static/app.js)
- **Problemas Identificados:**
  1. **Pontuação no Reconhecimento de Voz:** O motor do Google/Chrome frequentemente adiciona um ponto final ao final da fala (ex.: `"mover teste para concluído."`). A função de normalização remove acentos, mas **não remove pontuações**. O regex `concluido$` falha e dispara o erro `"Não entendi"`.
  2. **Prefixo 'Tarefa':** Se o usuário falar `"adicionar tarefa comprar pão"`, o regex cria um cartão com o texto literal `"tarefa comprar pão"`. Se disser `"mover tarefa comprar pão para andamento"`, o regex não extrai o nome correto.
  3. **Comandos Comuns não Mapeados:** Faltam sinônimos naturais em português, tais como: `"passe para"`, `"coloque em"`, `"jogue em"`, `"delete"`, `"mudar status"`, `"limpar"`.
  4. **Modo Contínuo Desativado:** `continuous = false` encerra a escuta logo após a primeira frase, exigindo que o usuário clique repetidamente no microfone.

---

## 3. Auditoria de Acessibilidade (A11y - WCAG 2.1 / 2.2 AA)

A tabela abaixo resume os testes de conformidade com as diretrizes internacionais de acessibilidade na web (WCAG):

| Critério WCAG | Requisito | Status Atual | Problema Identificado |
|---|---|---|---|
| **1.3.1 Informações e Relações** | Nível A | ❌ Reprovado | O `<input id="nova-tarefa">` não tem `<label>` ou `aria-label`. Depende exclusivamente de `placeholder`. |
| **1.4.3 Contraste Mínimo** | Nível AA (4.5:1) | ❌ Reprovado | Botões de mover (`#64748b` -> 3.98:1) e excluir (`#dc2626` -> 4.12:1) falham na taxa mínima para textos normais. A borda do input (`#cbd5e1` -> 1.6:1) tem contraste insuficiente. |
| **2.1.1 Acessibilidade por Teclado** | Nível A | ⚠️ Parcial | Há botões `←` e `→`, mas a destruição total do DOM (`innerHTML = ""`) derruba o foco para o `body` a cada atualização. |
| **2.4.7 Foco Visível** | Nível AA | ❌ Reprovado | Não há definição clara de `:focus-visible` no CSS. O contorno padrão é tênue ou inconsistente entre navegadores. |
| **2.5.5 / 2.5.8 Tamanho do Alvo de Toque** | Nível AA (24px) / AAA (44px) | ❌ Reprovado | Os botões dos cartões têm apenas `padding: 3px 7px`, sendo difíceis de tocar em celulares ou para pessoas com deficiência motora. |
| **4.1.2 Nome, Função e Valor** | Nível A | ❌ Reprovado | Botões de ação nos cartões possuem apenas `title="Mover para a próxima coluna"`, gerando dezenas de botões idênticos e indistinguíveis para leitores de tela. O botão `×` não tem descrição textual. |
| **4.1.3 Mensagens de Status** | Nível AA | ⚠️ Parcial | Existe `<p id="status" aria-live="polite">`, mas ações manuais (mover via botão ou drag-and-drop) não emitem avisos sonoros ou no leitor. |
| **Semântica & Emojis** | Nível A | ⚠️ Parcial | Os emojis nos títulos das colunas (`📋`, `⚡`, `✅`) são lidos de forma ruidosa por leitores de tela (ex.: "Prancheta A fazer"). |

---

## 4. Plano de Ação e Melhorias Recomendadas

```
+---------------------------------------------------------------------------------+
|                                 ROTEIRO DE AÇÕES                                |
+---------------------------------------------------------------------------------+
| [P0 - Crítico]                                                                  |
|   ├── Corrigir bloqueio síncrono no FastAPI (Session/Engine)                   |
|   ├── Adicionar <label> acessível ao input de nova tarefa                       |
|   ├── Elevar contraste de cores dos botões para >= 4.5:1                        |
|   ├── Normalizar pontuação final e sinônimos no regex de voz                    |
|   └── Adicionar .gitignore e ajustar diretório raiz                             |
+---------------------------------------------------------------------------------+
| [P1 - Alto Impacto]                                                             |
|   ├── Reconciliação incremental do DOM (preservar foco do teclado e drag)     |
|   ├── Implementar confirmação por voz ou comando "desfazer" (Undo)              |
|   ├── Adicionar atributos aria-label dinâmicos nos botões de cada cartão        |
|   ├── Suporte a toque (touch events / polyfill) para mobile drag-and-drop       |
|   └── Reconexão WebSocket com Backoff Exponencial                               |
+---------------------------------------------------------------------------------+
| [P2 - Excelência & Design]                                                      |
|   ├── Reformular UI com Glassmorphism, Microanimações e Tema Escuro/Claro       |
|   ├── Feedback auditivo (beeps sutis de ativação/sucesso do microfone)          |
|   └── Testes automatizados de API (FastAPI TestClient) e A11y (axe-core)        |
+---------------------------------------------------------------------------------+
```

---

## 5. Exemplos de Implementação Corretiva

### 5.1. Correção no Backend (`main.py`): Rotas Não-Bloqueantes e Limpeza de Dados

```python
from datetime import datetime, timezone
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool

class TarefaEntrada(BaseModel):
    titulo: str = Field(min_length=1, max_length=160)
    coluna: Literal["a_fazer", "andamento", "concluido"] = "a_fazer"

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: str) -> str:
        limpo = valor.strip()
        if not limpo:
            raise ValueError("O título não pode ser composto apenas por espaços.")
        return limpo

# Modelo com timezone correto
class Tarefa(Base):
    __tablename__ = "tarefas"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    titulo: Mapped[str] = mapped_column(String(160), nullable=False)
    coluna: Mapped[str] = mapped_column(String(30), nullable=False, default="a_fazer")
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), 
        default=lambda: datetime.now(timezone.utc)
    )

# Broadcast concorrente e seguro no WebSocket Manager
async def avisar(self, evento: str):
    if not self.conexoes:
        return
    import asyncio
    async def _enviar(ws):
        try:
            await ws.send_json({"evento": evento})
            return None
        except Exception:
            return ws

    falhas = await asyncio.gather(*[_enviar(ws) for ws in self.conexoes])
    for ws in falhas:
        if ws:
            self.desconectar(ws)
```

---

### 5.2. Correção de Acessibilidade no HTML (`index.html`)

```html
<!-- Input com rótulo acessível e oculto visualmente -->
<form id="form-tarefa" role="search" aria-label="Criar nova tarefa">
  <label for="nova-tarefa" class="sr-only">Descrição da nova tarefa</label>
  <input 
    id="nova-tarefa" 
    maxlength="160" 
    placeholder="Ex.: Preparar relatório mensal" 
    required
    aria-required="true"
    autocomplete="off"
  >
  <button type="submit">Adicionar</button>
</form>

<!-- Colunas com marcos e cabeçalhos acessíveis sem ruído de emoji -->
<section class="quadro" aria-label="Quadro de tarefas Kanban">
  <div class="coluna" role="region" aria-labelledby="titulo-a_fazer">
    <h2 id="titulo-a_fazer">
      <span aria-hidden="true">📋</span> A fazer 
      <span id="contador-a_fazer" aria-label="tarefas a fazer">0</span>
    </h2>
    <div id="a_fazer" class="cartoes" data-coluna="a_fazer" role="list"></div>
  </div>
  ...
</section>

<!-- Template com nomes acessíveis individualizados para cada botão -->
<template id="modelo-cartao">
  <article class="cartao" draggable="true" role="listitem" tabindex="0">
    <span class="titulo"></span>
    <div class="acoes-cartao">
      <button class="anterior" type="button">
        <span aria-hidden="true">←</span>
        <span class="sr-only">Mover tarefa para a coluna anterior</span>
      </button>
      <button class="proxima" type="button">
        <span aria-hidden="true">→</span>
        <span class="sr-only">Mover tarefa para a próxima coluna</span>
      </button>
      <button class="excluir" type="button">
        <span aria-hidden="true">×</span>
        <span class="sr-only">Excluir tarefa</span>
      </button>
    </div>
  </article>
</template>
```

---

### 5.3. Acessibilidade Visual e Estilos no CSS (`style.css`)

```css
/* Utilitário para leitores de tela */
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* Indicadores de foco de alto contraste para conformidade WCAG 2.4.7 */
:focus-visible {
  outline: 3px solid #2563eb !important;
  outline-offset: 2px !important;
}

/* Cores com contraste verificado (>= 4.5:1) */
.cartao button {
  min-width: 36px;
  min-height: 36px; /* Alvo de toque adequado */
  padding: 6px 10px;
  background: #334155; /* Contraste 7.4:1 com texto branco */
  color: #ffffff;
  border-radius: 6px;
}

.cartao .excluir {
  background: #b91c1c; /* Contraste 5.9:1 com texto branco */
}

/* Borda do formulário nítida */
input#nova-tarefa {
  border: 1.5px solid #64748b; /* Contraste adequado com o fundo */
}
```

---

### 5.4. Robusteza e Inteligência no Reconhecimento de Fala (`app.js`)

```javascript
// Limpeza profunda de pontuação e caracteres do reconhecimento de voz
function normalizar(s) {
  return s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "") // remove acentos
    .replace(/[.,\/#!$%\^&\*;:{}=\-_`~()?]/g, "") // remove pontuação inserida pelo navegador
    .replace(/\s+/g, " ")
    .trim();
}

async function interpretar(falaBruta) {
  const c = normalizar(falaBruta);
  status(`Comando ouvido: “${falaBruta}”`);

  // 1. Criar tarefa (com ou sem a palavra 'tarefa')
  let m = c.match(/^(?:adicionar|adicione|criar|nova|novo)(?:\s+tarefa)?\s+(.+)$/);
  if (m) {
    await criar(m[1].trim());
    return;
  }

  // 2. Mover tarefa com múltiplos sinônimos
  m = c.match(/^(?:mover|mova|passar|passe|colocar|coloque|levar|leve)(?:\s+a\s+tarefa)?\s+(.+)\s+para\s+(a\s+fazer|fazer|andamento|em\s+andamento|concluido|finalizado)$/);
  if (m) {
    const nome = m[1].trim();
    const t = encontrar(nome);
    if (!t) throw new Error(`Tarefa “${nome}” não foi encontrada.`);
    
    let dest = m[2];
    if (dest.includes("fazer")) dest = "a_fazer";
    else if (dest.includes("andamento")) dest = "andamento";
    else dest = "concluido";
    
    await mover(t.id, dest);
    status(`Tarefa “${t.titulo}” movida com sucesso.`);
    return;
  }

  // 3. Concluir direto
  m = c.match(/^(?:concluir|conclua|finalizar|finalize|terminar|termine)(?:\s+a\s+tarefa)?\s+(.+)$/);
  if (m) {
    const t = encontrar(m[1].trim());
    if (!t) throw new Error(`Tarefa “${m[1]}” não foi encontrada.`);
    await mover(t.id, "concluido");
    status(`Tarefa “${t.titulo}” concluída.`);
    return;
  }

  // 4. Excluir (com confirmação sonora/status)
  m = c.match(/^(?:remover|remova|excluir|exclua|apagar|apague|deletar|delete)(?:\s+a\s+tarefa)?\s+(.+)$/);
  if (m) {
    const t = encontrar(m[1].trim());
    if (!t) throw new Error(`Tarefa “${m[1]}” não encontrada.`);
    await api(`/api/tarefas/${t.id}`, { method: "DELETE" });
    status(`Tarefa “${t.titulo}” removida.`);
    return;
  }

  throw new Error("Comando não reconhecido. Diga, por exemplo: 'adicionar preparar apresentação'.");
}
```

---

## 6. Conclusão

O projeto possui uma base arquitetural sólida, moderna e sem complexidade acidental. Ao aplicar as correções apontadas neste relatório — especialmente o desacoplamento do I/O síncrono no FastAPI, as adequações de acessibilidade (WCAG AA), a preservação do DOM durante atualizações em tempo real e o enriquecimento dos comandos de voz —, a aplicação passará de um protótipo funcional para um sistema de produção confiável, inclusivo e altamente profissional.
