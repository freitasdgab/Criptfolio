from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query, status

from backend.database import get_db_cursor
from backend.schemas import CarteiraCreate, CarteiraResponse
from backend.services.portfolio import calcular_resumo_carteira

router = APIRouter(prefix="/carteiras", tags=["2. Carteiras"])


def formatar_carteira(row: dict) -> dict:
    return {
        "id": row["id"],
        "usuario_id": row["usuario_id"],
        "nome": row["nome"],
        "tipo": row["tipo"],
        "saldo_inicial": float(row["saldo_inicial"] or 0.0),
        "criado_em": row["criado_em"],
    }


@router.post(
    "",
    response_model=CarteiraResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar carteira (real ou simulada)",
)
def criar_carteira(payload: CarteiraCreate):
    with get_db_cursor(commit=True) as cursor:
        # Verifica se o usuário existe
        cursor.execute("SELECT id FROM usuarios WHERE id = %s", (payload.usuario_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário informado não existe.",
            )

        saldo_inicial = payload.saldo_inicial
        # Se for carteira simulada e o usuário não informou saldo, define R$ 10.000,00 padrão
        if payload.tipo == "simulada" and float(saldo_inicial) == 0.0:
            saldo_inicial = 10000.00

        cursor.execute(
            """
            INSERT INTO carteiras (usuario_id, nome, tipo, saldo_inicial)
            VALUES (%s, %s, %s, %s)
            """,
            (payload.usuario_id, payload.nome.strip(), payload.tipo, saldo_inicial),
        )
        nova_id = cursor.lastrowid
        cursor.execute("SELECT * FROM carteiras WHERE id = %s", (nova_id,))
        return formatar_carteira(cursor.fetchone())


@router.get(
    "",
    response_model=List[CarteiraResponse],
    summary="Listar carteiras (com filtro opcional por usuário)",
)
def listar_carteiras(usuario_id: Optional[int] = Query(None, description="Filtrar por ID do usuário")):
    with get_db_cursor() as cursor:
        if usuario_id is not None:
            cursor.execute(
                "SELECT * FROM carteiras WHERE usuario_id = %s ORDER BY id ASC",
                (usuario_id,),
            )
        else:
            cursor.execute("SELECT * FROM carteiras ORDER BY id ASC")
        rows = cursor.fetchall()
        return [formatar_carteira(r) for r in rows]


@router.get(
    "/usuario/{usuario_id}",
    response_model=List[CarteiraResponse],
    summary="Listar carteiras de um usuário específico",
)
def listar_carteiras_por_usuario(usuario_id: int):
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM usuarios WHERE id = %s", (usuario_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário não encontrado.",
            )

        cursor.execute(
            "SELECT * FROM carteiras WHERE usuario_id = %s ORDER BY id ASC",
            (usuario_id,),
        )
        rows = cursor.fetchall()
        return [formatar_carteira(r) for r in rows]


@router.get(
    "/{carteira_id}",
    response_model=CarteiraResponse,
    summary="Obter detalhes de uma carteira por ID",
)
def obter_carteira(carteira_id: int):
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM carteiras WHERE id = %s", (carteira_id,))
        carteira = cursor.fetchone()
        if not carteira:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carteira não encontrada.",
            )
        return formatar_carteira(carteira)


@router.get(
    "/{carteira_id}/resumo",
    summary="Devolver a carteira completa: moedas, quantidade, preço médio, valor atual e lucro",
)
def obter_resumo_carteira(carteira_id: int):
    return calcular_resumo_carteira(carteira_id)

