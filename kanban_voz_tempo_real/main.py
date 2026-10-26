import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import DateTime, Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

BASE_DIR = Path(__file__).resolve().parent

# Carregar variáveis do arquivo .env
load_dotenv(BASE_DIR / ".env")

engine = create_engine(f"sqlite:///{BASE_DIR / 'kanban.db'}", connect_args={"check_same_thread": False})

class Base(DeclarativeBase):
    pass

class Tarefa(Base):
    __tablename__ = "tarefas"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    titulo: Mapped[str] = mapped_column(String(160), nullable=False)
    coluna: Mapped[str] = mapped_column(String(30), nullable=False, default="a_fazer")
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

COLUNAS = {"a_fazer", "andamento", "concluido"}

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

class TarefaAtualizacao(BaseModel):
    titulo: str | None = Field(default=None, min_length=1, max_length=160)
    coluna: Literal["a_fazer", "andamento", "concluido"] | None = None

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        limpo = valor.strip()
        if not limpo:
            raise ValueError("O título não pode ser composto apenas por espaços.")
        return limpo

class ComandoIAEntrada(BaseModel):
    texto: str = Field(min_length=1, max_length=500)

class AcaoIA(BaseModel):
    tipo: Literal["criar", "mover", "concluir", "excluir", "nenhuma"]
    titulo: str | None = None
    id_tarefa: int | None = None
    coluna: Literal["a_fazer", "andamento", "concluido"] | None = None

class RespostaIA(BaseModel):
    acoes: list[AcaoIA] = Field(default_factory=list)
    mensagem: str = Field(description="Mensagem falada ou exibida para o usuário confirmando o que foi feito ou respondendo.")

class GerenciadorConexoes:
    def __init__(self):
        self.conexoes: list[WebSocket] = []

    async def conectar(self, websocket: WebSocket):
        await websocket.accept()
        self.conexoes.append(websocket)

    def desconectar(self, websocket: WebSocket):
        if websocket in self.conexoes:
            self.conexoes.remove(websocket)

    async def avisar(self, evento: str):
        if not self.conexoes:
            return

        async def _enviar(ws: WebSocket):
            try:
                await ws.send_json({"evento": evento})
                return None
            except Exception:
                return ws

        desconectadas = await asyncio.gather(*[_enviar(ws) for ws in list(self.conexoes)])
        for ws in desconectadas:
            if ws:
                self.desconectar(ws)

conexoes = GerenciadorConexoes()

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield

app = FastAPI(title="Kanban por Voz com Gemini AI", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

def serializar(t: Tarefa):
    return {"id": t.id, "titulo": t.titulo, "coluna": t.coluna, "criado_em": t.criado_em.isoformat()}

def buscar_tarefa(id: int, db: Session):
    tarefa = db.get(Tarefa, id)
    if not tarefa:
        raise HTTPException(404, "Tarefa não encontrada")
    return tarefa

def obter_chave_gemini() -> str:
    # Recarrega o .env para capturar eventuais alterações sem reiniciar o processo
    load_dotenv(BASE_DIR / ".env", override=True)
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if chave and chave != "sua_chave_gemini_aqui":
        return chave
    return ""

@app.get("/")
def inicio():
    return FileResponse(BASE_DIR / "static" / "index.html")

@app.get("/api/tarefas")
def listar_tarefas():
    with Session(engine) as db:
        tarefas = db.scalars(select(Tarefa).order_by(Tarefa.criado_em.desc())).all()
        return [serializar(t) for t in tarefas]

@app.post("/api/tarefas", status_code=201)
async def criar_tarefa(entrada: TarefaEntrada):
    with Session(engine) as db:
        tarefa = Tarefa(titulo=entrada.titulo, coluna=entrada.coluna)
        db.add(tarefa)
        db.commit()
        db.refresh(tarefa)
        resultado = serializar(tarefa)
    await conexoes.avisar("tarefas_atualizadas")
    return resultado

@app.patch("/api/tarefas/{id}")
async def atualizar_tarefa(id: int, entrada: TarefaAtualizacao):
    with Session(engine) as db:
        tarefa = buscar_tarefa(id, db)
        if entrada.titulo is not None:
            tarefa.titulo = entrada.titulo
        if entrada.coluna is not None:
            tarefa.coluna = entrada.coluna
        db.commit()
        db.refresh(tarefa)
        resultado = serializar(tarefa)
    await conexoes.avisar("tarefas_atualizadas")
    return resultado

@app.delete("/api/tarefas/{id}", status_code=204)
async def excluir_tarefa(id: int):
    with Session(engine) as db:
        tarefa = buscar_tarefa(id, db)
        db.delete(tarefa)
        db.commit()
    await conexoes.avisar("tarefas_atualizadas")

@app.get("/api/ia/status")
def status_ia():
    chave = obter_chave_gemini()
    modelo = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    return {
        "ativo": bool(chave),
        "modelo": modelo if chave else None,
        "mensagem": "Gemini AI pronto para processamento semântico" if chave else "Chave GEMINI_API_KEY ausente ou não configurada no .env"
    }

@app.post("/api/ia/interpretar")
async def interpretar_ia(entrada: ComandoIAEntrada):
    chave = obter_chave_gemini()
    if not chave:
        raise HTTPException(
            status_code=400,
            detail="A chave GEMINI_API_KEY não está configurada no arquivo .env."
        )

    # Obter lista de tarefas atuais para contextualizar o Gemini
    with Session(engine) as db:
        tarefas = db.scalars(select(Tarefa)).all()
        tarefas_atuais = [
            {"id": t.id, "titulo": t.titulo, "coluna": t.coluna}
            for t in tarefas
        ]

    prompt_sistema = f"""
Você é o assistente inteligente de um quadro Kanban.
O usuário enviará comandos falados por voz em português (podem conter hesitações, variações de frases ou gírias).
Seu objetivo é interpretar o texto falado e identificar as ações que devem ser executadas no quadro.

As colunas válidas no Kanban são:
- "a_fazer" (A Fazer / Pendente)
- "andamento" (Em Andamento / Fazendo)
- "concluido" (Concluído / Feito / Finalizado)

Tarefas atualmente presentes no quadro:
{json.dumps(tarefas_atuais, ensure_ascii=False, indent=2)}

Regras de ação:
1. 'criar': quando o usuário quiser adicionar uma nova tarefa. Extraia o título da tarefa limpo e objetivo, com a primeira letra maiúscula, sem palavras como "criar tarefa", "anote aí", etc. A coluna padrão é "a_fazer", a menos que ele especifique outra.
2. 'mover': quando o usuário quiser mudar a coluna de uma tarefa existente. Localize a tarefa correspondente pelo 'id_tarefa' comparando com a lista atual. Defina a 'coluna' destino.
3. 'concluir': equivalente a mover para a coluna "concluido". Informe o 'id_tarefa'.
4. 'excluir': quando o usuário quiser remover/apagar uma tarefa. Informe o 'id_tarefa' correspondente.
5. 'nenhuma': se for apenas uma pergunta, saudação ou algo que não altere tarefas.

No campo 'mensagem', forneça uma resposta amigável, curta e natural em português para ser lida ao usuário confirmando a operação.
"""

    modelo_nome = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=chave)

        conteudo = f"{prompt_sistema}\n\nComando do usuário: \"{entrada.texto}\""

        # Chamada assíncrona executada em threadpool para não bloquear o event loop
        def _chamar_gemini():
            return client.models.generate_content(
                model=modelo_nome,
                contents=conteudo,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=RespostaIA,
                    temperature=0.2,
                )
            )

        resposta_gemini = await asyncio.to_thread(_chamar_gemini)
        dados: RespostaIA = RespostaIA.model_validate_json(resposta_gemini.text)

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao processar comando com Gemini AI: {str(e)}"
        )

    # Executar ações retornadas pela IA no banco de dados
    houve_alteracao = False
    with Session(engine) as db:
        for acao in dados.acoes:
            if acao.tipo == "criar" and acao.titulo:
                coluna = acao.coluna if acao.coluna in COLUNAS else "a_fazer"
                nova = Tarefa(titulo=acao.titulo.strip(), coluna=coluna)
                db.add(nova)
                houve_alteracao = True
            elif acao.tipo in ("mover", "concluir") and acao.id_tarefa:
                destino = "concluido" if acao.tipo == "concluir" else (acao.coluna or "concluido")
                t = db.get(Tarefa, acao.id_tarefa)
                if t and destino in COLUNAS:
                    t.coluna = destino
                    houve_alteracao = True
            elif acao.tipo == "excluir" and acao.id_tarefa:
                t = db.get(Tarefa, acao.id_tarefa)
                if t:
                    db.delete(t)
                    houve_alteracao = True
        if houve_alteracao:
            db.commit()

    if houve_alteracao:
        await conexoes.avisar("tarefas_atualizadas")

    return {
        "sucesso": True,
        "modelo": modelo_nome,
        "mensagem": dados.mensagem,
        "acoes": [a.model_dump() for a in dados.acoes]
    }

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await conexoes.conectar(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        conexoes.desconectar(websocket)
