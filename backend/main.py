from pathlib import Path
from contextlib import asynccontextmanager
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.database import get_db_cursor
from backend.routers import (
    usuarios,
    carteiras,
    transacoes,
    precos,
    dashboard,
    metas,
    simulador,
    evolucao,
    alertas,
)
from backend.services.alertas_service import executar_disparo_semanal_todos_usuarios

scheduler = BackgroundScheduler(timezone="America/Sao_Paulo")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Configura o APScheduler para rodar o envio do relatório semanal toda segunda-feira às 09:00
    scheduler.add_job(
        executar_disparo_semanal_todos_usuarios,
        trigger="cron",
        day_of_week="mon",
        hour=9,
        minute=0,
        id="relatorio_semanal_whatsapp",
        replace_existing=True,
    )
    scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="Criptfolio API",
    description=(
        "API Back-end completa do projeto **Criptfolio** (FastAPI + MySQL XAMPP) para gerenciamento de "
        "carteiras de criptomoedas (reais e simuladas), transações, preços ao vivo na CoinGecko, "
        "dashboard, metas, simulador de aportes, evolução patrimonial e alertas semanais no WhatsApp/Telegram."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# Habilita CORS para que o Front-end possa consumir a API usando fetch()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registra todos os módulos de rotas do Back-end (Fases 2, 3, 5, 6 e 7)
app.include_router(usuarios.router)
app.include_router(carteiras.router)
app.include_router(transacoes.router)
app.include_router(precos.router)
app.include_router(dashboard.router)
app.include_router(metas.router)
app.include_router(simulador.router)
app.include_router(evolucao.router)
app.include_router(alertas.router)


@app.get("/", tags=["0. Status"])
def root():
    """Verifica se a API, o banco MySQL e o agendador semanal (APScheduler) estão ativos."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT DATABASE() AS db, VERSION() AS versao_mysql")
            info = cursor.fetchone()

        job = scheduler.get_job("relatorio_semanal_whatsapp")
        proximo_disparo = str(job.next_run_time) if job and job.next_run_time else None

        return {
            "status": "online",
            "projeto": "Criptfolio API",
            "banco_conectado": info["db"],
            "versao_mysql": info["versao_mysql"],
            "agendador_semanal_ativo": scheduler.running,
            "proximo_envio_semanal": proximo_disparo,
            "documentacao_interativa": "/docs",
        }
    except Exception as e:
        return {
            "status": "erro_banco",
            "detalhe": str(e),
        }


# Serve os arquivos estáticos do Front-end (/css, /js e /app) diretamente pelo FastAPI também
ROOT_DIR = Path(__file__).resolve().parent.parent
if (ROOT_DIR / "css").exists():
    app.mount("/css", StaticFiles(directory=str(ROOT_DIR / "css")), name="css")
if (ROOT_DIR / "js").exists():
    app.mount("/js", StaticFiles(directory=str(ROOT_DIR / "js")), name="js")


@app.get("/app", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def servir_frontend():
    return FileResponse(str(ROOT_DIR / "index.html"))

