from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth import garantir_acesso_usuario, obter_usuario_atual
from backend.database import get_db_cursor
from backend.schemas import MetaCreate, MetaResponse
from backend.services.portfolio import calcular_resumo_carteira

router = APIRouter(prefix="/metas", tags=["6. Metas de Investimento"])


def calcular_patrimonio_usuario(usuario_id: int) -> float:
    """
    Calcula o patrimônio em cripto das carteiras reais do usuário (ou todas caso só tenha simulada),
    usando patrimonio_cripto_brl para não inflar metas com saldo de caixa fictício de carteira simulada.
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, tipo FROM carteiras WHERE usuario_id = %s ORDER BY id ASC",
            (usuario_id,),
        )
        carteiras = cursor.fetchall()

    if not carteiras:
        return 0.0

    carteiras_reais = [c for c in carteiras if c["tipo"] == "real"]
    alvos = carteiras_reais if carteiras_reais else carteiras

    total = 0.0
    for c in alvos:
        resumo = calcular_resumo_carteira(c["id"])
        total += float(resumo["resumo_financeiro"]["patrimonio_cripto_brl"])
    return round(total, 2)


def _calcular_meses_restantes(prazo: Optional[date]) -> Optional[int]:
    if not prazo:
        return None
    hoje = date.today()
    if prazo <= hoje:
        return 1
    meses = (prazo.year - hoje.year) * 12 + (prazo.month - hoje.month)
    if prazo.day > hoje.day:
        meses += 1
    return max(1, meses)


def montar_meta_response(row: dict, patrimonio_atual: float) -> dict:
    valor_alvo = float(row["valor_alvo"])
    progresso = round((patrimonio_atual / valor_alvo) * 100.0, 2) if valor_alvo > 0 else 0.0
    progresso_barra = min(100.0, max(0.0, progresso))
    faltante = max(0.0, round(valor_alvo - patrimonio_atual, 2))
    concluida = patrimonio_atual >= valor_alvo

    prazo = row["prazo"]
    meses_restantes = _calcular_meses_restantes(prazo)
    if concluida:
        aporte_mensal_necessario = 0.0 if meses_restantes is not None else None
    elif meses_restantes is not None and meses_restantes > 0:
        aporte_mensal_necessario = round(faltante / meses_restantes, 2)
    else:
        aporte_mensal_necessario = None

    return {
        "id": row["id"],
        "usuario_id": row["usuario_id"],
        "titulo": row["titulo"],
        "valor_alvo": round(valor_alvo, 2),
        "patrimonio_atual": patrimonio_atual,
        "percentual_progresso": progresso_barra,
        "valor_faltante": faltante,
        "meses_restantes": meses_restantes,
        "aporte_mensal_necessario": aporte_mensal_necessario,
        "concluida": concluida,
        "prazo": prazo,
        "criado_em": row["criado_em"],
    }


@router.post(
    "",
    response_model=MetaResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar nova meta de investimento para o usuário autenticado",
)
def criar_meta(
    payload: MetaCreate,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    usuario_id = payload.usuario_id or usuario_atual["id"]
    garantir_acesso_usuario(usuario_id, usuario_atual)

    with get_db_cursor(commit=True) as cursor:
        cursor.execute(
            """
            INSERT INTO metas (usuario_id, titulo, valor_alvo, prazo)
            VALUES (%s, %s, %s, %s)
            """,
            (usuario_id, payload.titulo.strip(), payload.valor_alvo, payload.prazo),
        )
        nova_id = cursor.lastrowid
        cursor.execute("SELECT * FROM metas WHERE id = %s", (nova_id,))
        meta_row = cursor.fetchone()

    patrimonio_atual = calcular_patrimonio_usuario(usuario_id)
    return montar_meta_response(meta_row, patrimonio_atual)


@router.get(
    "/usuario/{usuario_id}",
    response_model=List[MetaResponse],
    summary="Listar metas do usuário com barra de progresso e aporte mensal necessário até o prazo",
)
def listar_metas_usuario(
    usuario_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT * FROM metas WHERE usuario_id = %s ORDER BY prazo ASC, id ASC",
            (usuario_id,),
        )
        rows = cursor.fetchall()

    patrimonio_atual = calcular_patrimonio_usuario(usuario_id)
    return [montar_meta_response(r, patrimonio_atual) for r in rows]


@router.delete(
    "/{meta_id}",
    summary="Remover uma meta de investimento do usuário autenticado",
)
def deletar_meta(
    meta_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT id, usuario_id FROM metas WHERE id = %s", (meta_id,))
        meta = cursor.fetchone()
        if not meta:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Meta não encontrada.",
            )
        garantir_acesso_usuario(meta["usuario_id"], usuario_atual)

        cursor.execute("DELETE FROM metas WHERE id = %s", (meta_id,))
        return {"ok": True, "mensagem": f"Meta {meta_id} removida com sucesso."}
