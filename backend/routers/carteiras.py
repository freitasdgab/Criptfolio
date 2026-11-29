from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth import (
    garantir_acesso_usuario,
    garantir_propriedade_carteira,
    obter_usuario_atual,
)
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
    summary="Criar carteira (real ou simulada) para o usuário autenticado",
)
def criar_carteira(
    payload: CarteiraCreate,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    usuario_id = payload.usuario_id or usuario_atual["id"]
    garantir_acesso_usuario(usuario_id, usuario_atual)

    with get_db_cursor(commit=True) as cursor:
        saldo_inicial = payload.saldo_inicial
        if payload.tipo == "simulada" and float(saldo_inicial) == 0.0:
            saldo_inicial = 10000.00

        cursor.execute(
            """
            INSERT INTO carteiras (usuario_id, nome, tipo, saldo_inicial)
            VALUES (%s, %s, %s, %s)
            """,
            (usuario_id, payload.nome.strip(), payload.tipo, saldo_inicial),
        )
        nova_id = cursor.lastrowid
        cursor.execute("SELECT * FROM carteiras WHERE id = %s", (nova_id,))
        return formatar_carteira(cursor.fetchone())


@router.get(
    "",
    response_model=List[CarteiraResponse],
    summary="Listar carteiras do usuário autenticado",
)
def listar_carteiras(
    usuario_id: Optional[int] = Query(None, description="Filtrar por ID do usuário"),
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    alvo_id = usuario_id if usuario_id is not None else usuario_atual["id"]
    garantir_acesso_usuario(alvo_id, usuario_atual)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT * FROM carteiras WHERE usuario_id = %s ORDER BY id ASC",
            (alvo_id,),
        )
        rows = cursor.fetchall()
        return [formatar_carteira(r) for r in rows]


@router.get(
    "/usuario/{usuario_id}",
    response_model=List[CarteiraResponse],
    summary="Listar carteiras de um usuário específico (requer ser o próprio usuário)",
)
def listar_carteiras_por_usuario(
    usuario_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT * FROM carteiras WHERE usuario_id = %s ORDER BY id ASC",
            (usuario_id,),
        )
        rows = cursor.fetchall()
        return [formatar_carteira(r) for r in rows]


@router.get(
    "/{carteira_id}",
    response_model=CarteiraResponse,
    summary="Obter detalhes de uma carteira por ID (verifica propriedade)",
)
def obter_carteira(
    carteira_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    carteira = garantir_propriedade_carteira(carteira_id, usuario_atual)
    return formatar_carteira(carteira)


@router.get(
    "/{carteira_id}/resumo",
    summary="Devolver a carteira completa: moedas, quantidade, preço médio, valor atual e lucro",
)
def obter_resumo_carteira(
    carteira_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_propriedade_carteira(carteira_id, usuario_atual)
    return calcular_resumo_carteira(carteira_id)
