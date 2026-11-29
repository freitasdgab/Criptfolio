import os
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
from backend.routers.evolucao import registrar_snapshots_todas_carteiras
from backend.services.alertas_service import executar_disparo_semanal_todos_usuarios

scheduler = BackgroundScheduler(
    timezone="America/Sao_Paulo",
    job_defaults={
        "coalesce": True,
        "max_instances": 1,
        "misfire_grace_time": 86400,  # 24h de tolerância caso o servidor esteja desligado no horário agendado
    },
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Job diário: salva o snapshot de todas as carteiras em historico_patrimonio
    scheduler.add_job(
        registrar_snapshots_todas_carteiras,
        trigger="cron",
        hour=23,
        minute=55,
        id="snapshot_diario_patrimonio",
        misfire_grace_time=86400,
        coalesce=True,
        replace_existing=True,
    )

    # 2. Job semanal: envia o relatório toda segunda-feira às 09:00 com misfire_grace_time
    scheduler.add_job(
        executar_disparo_semanal_todos_usuarios,
        trigger="cron",
        day_of_week="mon",
        hour=9,
        minute=0,
        id="relatorio_semanal_whatsapp",
        misfire_grace_time=86400,
        coalesce=True,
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
        "carteiras de criptomoedas (reais e simuladas), transações com precisão Decimal, preços ao vivo na CoinGecko, "
        "dashboard com autenticação JWT, metas, simulador com 3 cenários e DCA histórico, evolução patrimonial diária e alertas semanais."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

# Lista explícita de origens permitidas no CORS (compatível com allow_credentials=True nos navegadores)
_origens_env = os.getenv(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:8000,http://127.0.0.1:8000,http://localhost,http://127.0.0.1,http://localhost:5500,http://127.0.0.1:5500",
)
ORIGENS_PERMITIDAS = [o.strip() for o in _origens_env.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENS_PERMITIDAS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registra todos os módulos de rotas do Back-end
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
    """Verifica se a API, o banco MySQL e os jobs do APScheduler (snapshot diário + relatório semanal) estão ativos."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT DATABASE() AS db, VERSION() AS versao_mysql")
            info = cursor.fetchone()

        job_semanal = scheduler.get_job("relatorio_semanal_whatsapp")
        job_diario = scheduler.get_job("snapshot_diario_patrimonio")
        proximo_disparo = (
            str(job_semanal.next_run_time)
            if job_semanal and job_semanal.next_run_time
            else None
        )
        proximo_snapshot = (
            str(job_diario.next_run_time)
            if job_diario and job_diario.next_run_time
            else None
        )

        return {
            "status": "online",
            "projeto": "Criptfolio API",
            "banco_conectado": info["db"],
            "versao_mysql": info["versao_mysql"],
            "agendador_semanal_ativo": scheduler.running,
            "proximo_snapshot_diario": proximo_snapshot,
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


@app.get("/favicon.png", include_in_schema=False)
def servir_favicon():
    return FileResponse(str(ROOT_DIR / "favicon.png"))


@app.get("/logo.png", include_in_schema=False)
def servir_logo():
    return FileResponse(str(ROOT_DIR / "logo.png"))
