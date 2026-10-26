# Kanban web em tempo real com voz

Aplicação completa com FastAPI, SQLite, WebSocket e reconhecimento de fala no navegador em português do Brasil.

## Requisitos

- Python 3.10 ou superior
- Navegador recente com `SpeechRecognition`/`webkitSpeechRecognition` (em geral Chrome ou Edge)
- Permissão de microfone

## Executar

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Acesse `http://127.0.0.1:8000`. Abra a aplicação em duas abas para testar a sincronização em tempo real.

O arquivo `kanban.db` é criado automaticamente no primeiro início e mantém as tarefas após reiniciar o servidor.

## Comandos de voz

- `adicionar preparar apresentação`
- `criar tarefa revisar contrato`
- `mover preparar apresentação para andamento`
- `mover preparar apresentação para concluído`
- `concluir preparar apresentação`
- `remover revisar contrato`

O reconhecimento de voz é feito no navegador; portanto, o usuário precisa autorizar o uso do microfone. O backend só recebe e persiste as operações já interpretadas pelo frontend.

## Arquitetura

- `main.py`: API REST, WebSocket e persistência SQLite via SQLAlchemy.
- `static/index.html`: estrutura da interface.
- `static/app.js`: Kanban, comandos de voz, chamadas à API e atualização em tempo real.
- `static/style.css`: responsividade e estilo.
