from typing import List
from fastapi import APIRouter, HTTPException, status

from backend.database import get_db_cursor
from backend.schemas import MetaCreate, MetaResponse
from backend.services.portfolio import calcular_resumo_carteira

router = APIRouter(prefix="/metas", tags=["6. Metas de Investimento"])


def calcular_patrimonio_usuario(usuario_id: int) -> float:
    """Calcula o patrimônio total das carteiras reais do usuário (ou todas caso só tenha simulada)."""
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
        total += float(resumo["resumo_financeiro"]["patrimonio_total_brl"])
    return round(total, 2)


def montar_meta_response(row: dict, patrimonio_atual: float) -> dict:
    valor_alvo = float(row["valor_alvo"])
    progresso = round((patrimonio_atual / valor_alvo) * 100.0, 2) if valor_alvo > 0 else 0.0
    progresso_barra = min(100.0, max(0.0, progresso))
    faltante = max(0.0, round(valor_alvo - patrimonio_atual, 2))
    return {
        "id": row["id"],
        "usuario_id": row["usuario_id"],
        "titulo": row["titulo"],
        "valor_alvo": round(valor_alvo, 2),
        "patrimonio_atual": patrimonio_atual,
        "percentual_progresso": progresso_barra,
        "valor_faltante": faltante,
        "concluida": patrimonio_atual >= valor_alvo,
        "prazo": row["prazo"],
        "criado_em": row["criado_em"],
    }


@router.post(
    "",
    response_model=MetaResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar nova meta de investimento",
)
def criar_meta(payload: MetaCreate):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT id FROM usuarios WHERE id = %s", (payload.usuario_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário informado não existe.",
            )

        cursor.execute(
            """
            INSERT INTO metas (usuario_id, titulo, valor_alvo, prazo)
            VALUES (%s, %s, %s, %s)
            """,
            (payload.usuario_id, payload.titulo.strip(), payload.valor_alvo, payload.prazo),
        )
        nova_id = cursor.lastrowid
        cursor.execute("SELECT * FROM metas WHERE id = %s", (nova_id,))
        meta_row = cursor.fetchone()

    patrimonio_atual = calcular_patrimonio_usuario(payload.usuario_id)
    return montar_meta_response(meta_row, patrimonio_atual)


@router.get(
    "/usuario/{usuario_id}",
    response_model=List[MetaResponse],
    summary="Listar metas de um usuário com barra de progresso calculada em tempo real",
)
def listar_metas_usuario(usuario_id: int):
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM usuarios WHERE id = %s", (usuario_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário não encontrado.",
            )

        cursor.execute(
            "SELECT * FROM metas WHERE usuario_id = %s ORDER BY prazo ASC, id ASC",
            (usuario_id,),
        )
        rows = cursor.fetchall()

    patrimonio_atual = calcular_patrimonio_usuario(usuario_id)
    return [montar_meta_response(r, patrimonio_atual) for r in rows]


@router.delete(
    "/{meta_id}",
    summary="Remover uma meta de investimento",
)
def deletar_meta(meta_id: int):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT id FROM metas WHERE id = %s", (meta_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Meta não encontrada.",
            )
        cursor.execute("DELETE FROM metas WHERE id = %s", (meta_id,))
        return {"ok": True, "mensagem": f"Meta {meta_id} removida com sucesso."}
