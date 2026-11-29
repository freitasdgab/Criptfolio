from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query, status

from backend.database import get_db_cursor
from backend.schemas import TransacaoCreate, TransacaoResponse

router = APIRouter(prefix="/transacoes", tags=["3. Transações"])


def formatar_transacao(row: dict) -> dict:
    qtd = float(row["quantidade"])
    preco = float(row["preco_unitario"])
    taxa = float(row["taxa"] or 0.0)
    valor_total = (qtd * preco) + taxa if row["tipo"] == "compra" else (qtd * preco) - taxa
    return {
        "id": row["id"],
        "carteira_id": row["carteira_id"],
        "moeda_id": row["moeda_id"],
        "simbolo": row["simbolo"].upper(),
        "tipo": row["tipo"],
        "quantidade": qtd,
        "preco_unitario": preco,
        "taxa": taxa,
        "valor_total": round(valor_total, 2),
        "data_transacao": row["data_transacao"],
    }


@router.post(
    "",
    response_model=TransacaoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar compra ou venda de criptomoeda",
)
def registrar_transacao(payload: TransacaoCreate):
    moeda_id = payload.moeda_id.lower().strip()
    simbolo = payload.simbolo.upper().strip()

    with get_db_cursor(commit=True) as cursor:
        # 1. Verifica se a carteira existe
        cursor.execute("SELECT * FROM carteiras WHERE id = %s", (payload.carteira_id,))
        carteira = cursor.fetchone()
        if not carteira:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carteira informada não existe.",
            )

        # 2. Se for VENDA, valida se a carteira possui saldo suficiente daquela moeda
        if payload.tipo == "venda":
            cursor.execute(
                """
                SELECT 
                    COALESCE(SUM(CASE WHEN tipo = 'compra' THEN quantidade ELSE -quantidade END), 0) AS saldo_moeda
                FROM transacoes
                WHERE carteira_id = %s AND moeda_id = %s
                """,
                (payload.carteira_id, moeda_id),
            )
            saldo_row = cursor.fetchone()
            saldo_moeda = float(saldo_row["saldo_moeda"] or 0.0)
            if float(payload.quantidade) > saldo_moeda + 1e-9:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Quantidade insuficiente de {simbolo} para venda. Saldo disponível: {saldo_moeda:.8f}",
                )

        # 3. Se for carteira SIMULADA e COMPRA, valida se há saldo em BRL disponível
        if carteira["tipo"] == "simulada" and payload.tipo == "compra":
            cursor.execute(
                """
                SELECT
                    COALESCE(SUM(CASE 
                        WHEN tipo = 'compra' THEN -((quantidade * preco_unitario) + taxa)
                        ELSE ((quantidade * preco_unitario) - taxa)
                    END), 0) AS fluxo_caixa
                FROM transacoes
                WHERE carteira_id = %s
                """,
                (payload.carteira_id,),
            )
            fluxo = float(cursor.fetchone()["fluxo_caixa"] or 0.0)
            saldo_caixa_disponivel = float(carteira["saldo_inicial"] or 0.0) + fluxo
            custo_compra = (float(payload.quantidade) * float(payload.preco_unitario)) + float(payload.taxa)

            if custo_compra > saldo_caixa_disponivel + 0.01:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Saldo fictício insuficiente na carteira simulada. "
                        f"Disponível: R$ {saldo_caixa_disponivel:,.2f} | Custo da compra: R$ {custo_compra:,.2f}"
                    ),
                )

        # 4. Insere a transação
        cursor.execute(
            """
            INSERT INTO transacoes (carteira_id, moeda_id, simbolo, tipo, quantidade, preco_unitario, taxa)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload.carteira_id,
                moeda_id,
                simbolo,
                payload.tipo,
                payload.quantidade,
                payload.preco_unitario,
                payload.taxa,
            ),
        )
        nova_id = cursor.lastrowid
        cursor.execute("SELECT * FROM transacoes WHERE id = %s", (nova_id,))
        return formatar_transacao(cursor.fetchone())


@router.get(
    "",
    response_model=List[TransacaoResponse],
    summary="Listar transações (com filtro opcional por carteira)",
)
def listar_transacoes(carteira_id: Optional[int] = Query(None, description="Filtrar por ID da carteira")):
    with get_db_cursor() as cursor:
        if carteira_id is not None:
            cursor.execute(
                "SELECT * FROM transacoes WHERE carteira_id = %s ORDER BY data_transacao DESC, id DESC",
                (carteira_id,),
            )
        else:
            cursor.execute("SELECT * FROM transacoes ORDER BY data_transacao DESC, id DESC")
        rows = cursor.fetchall()
        return [formatar_transacao(r) for r in rows]


@router.get(
    "/carteira/{carteira_id}",
    response_model=List[TransacaoResponse],
    summary="Listar histórico de transações de uma carteira",
)
def listar_transacoes_por_carteira(carteira_id: int):
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM carteiras WHERE id = %s", (carteira_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carteira não encontrada.",
            )

        cursor.execute(
            "SELECT * FROM transacoes WHERE carteira_id = %s ORDER BY data_transacao DESC, id DESC",
            (carteira_id,),
        )
        rows = cursor.fetchall()
        return [formatar_transacao(r) for r in rows]


@router.delete(
    "/{transacao_id}",
    status_code=status.HTTP_200_OK,
    summary="Remover uma transação por ID",
)
def deletar_transacao(transacao_id: int):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT id FROM transacoes WHERE id = %s", (transacao_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Transação não encontrada.",
            )
        cursor.execute("DELETE FROM transacoes WHERE id = %s", (transacao_id,))
        return {"ok": True, "mensagem": f"Transação {transacao_id} removida com sucesso."}
