from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth import garantir_propriedade_carteira, obter_usuario_atual
from backend.database import get_db_cursor
from backend.schemas import TransacaoCreate, TransacaoResponse
from backend.services.coingecko import normalizar_moeda_id

router = APIRouter(prefix="/transacoes", tags=["3. Transações"])

ZERO = Decimal("0")
TOLERANCIA_QTD = Decimal("0.00000001")
TOLERANCIA_BRL = Decimal("0.01")


def _d(valor: Any) -> Decimal:
    if valor is None:
        return ZERO
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


def formatar_transacao(row: dict) -> dict:
    qtd = _d(row["quantidade"])
    preco = _d(row["preco_unitario"])
    taxa = _d(row["taxa"] or 0)
    valor_total = (qtd * preco) + taxa if row["tipo"] == "compra" else (qtd * preco) - taxa
    return {
        "id": row["id"],
        "carteira_id": row["carteira_id"],
        "moeda_id": normalizar_moeda_id(row["moeda_id"]),
        "simbolo": row["simbolo"].upper(),
        "tipo": row["tipo"],
        "quantidade": float(qtd),
        "preco_unitario": float(preco),
        "taxa": float(taxa),
        "valor_total": round(float(valor_total), 2),
        "data_transacao": row["data_transacao"],
    }


def _validar_historico_cronologico_moeda(
    transacoes: List[Dict[str, Any]],
    moeda_id_alvo: str,
    simbolo: str,
) -> None:
    """
    Percorre todas as transações da moeda em ordem cronológica (data_transacao ASC, id ASC)
    e garante que em nenhum ponto do tempo o saldo da moeda fique negativo.
    """
    saldo = ZERO
    for t in transacoes:
        if normalizar_moeda_id(t["moeda_id"]) != moeda_id_alvo:
            continue
        qtd = _d(t["quantidade"])
        data_str = str(t["data_transacao"])
        if t["tipo"] == "compra":
            saldo += qtd
        else:
            if qtd > saldo + TOLERANCIA_QTD:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Quantidade insuficiente de {simbolo} na data {data_str}. "
                        f"Saldo disponível naquela data: {saldo:.8f} | Venda solicitada: {qtd:.8f}."
                    ),
                )
            saldo -= qtd


@router.post(
    "",
    response_model=TransacaoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar compra ou venda de criptomoeda (com data retroativa opcional e lock de concorrência)",
)
def registrar_transacao(
    payload: TransacaoCreate,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    moeda_id = normalizar_moeda_id(payload.moeda_id)
    simbolo = payload.simbolo.upper().strip()
    data_tx = (
        payload.data_transacao.replace(tzinfo=None)
        if payload.data_transacao
        else datetime.now().replace(microsecond=0)
    )

    with get_db_cursor(commit=True) as cursor:
        # 1. Bloqueia a linha da carteira com SELECT ... FOR UPDATE para evitar condição de corrida
        cursor.execute(
            "SELECT * FROM carteiras WHERE id = %s FOR UPDATE",
            (payload.carteira_id,),
        )
        carteira = cursor.fetchone()
        if not carteira:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carteira informada não existe.",
            )
        if int(carteira["usuario_id"]) != int(usuario_atual["id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acesso negado: esta carteira pertence a outro usuário.",
            )

        cursor.execute(
            """
            SELECT id, moeda_id, simbolo, tipo, quantidade, preco_unitario, taxa, data_transacao
            FROM transacoes
            WHERE carteira_id = %s
            ORDER BY data_transacao ASC, id ASC
            FOR UPDATE
            """,
            (payload.carteira_id,),
        )
        transacoes_existentes = list(cursor.fetchall())

        nova_tx_virtual = {
            "id": 999999999,
            "moeda_id": moeda_id,
            "simbolo": simbolo,
            "tipo": payload.tipo,
            "quantidade": payload.quantidade,
            "preco_unitario": payload.preco_unitario,
            "taxa": payload.taxa,
            "data_transacao": data_tx,
        }
        todas_tx = transacoes_existentes + [nova_tx_virtual]
        todas_tx.sort(key=lambda r: (r["data_transacao"], r["id"]))

        # 2. Valida cronologicamente o saldo da moeda
        _validar_historico_cronologico_moeda(todas_tx, moeda_id, simbolo)

        # 3. Se for carteira SIMULADA e COMPRA, valida se há saldo em BRL disponível
        if carteira["tipo"] == "simulada" and payload.tipo == "compra":
            caixa = _d(carteira["saldo_inicial"] or 0)
            for t in transacoes_existentes:
                q = _d(t["quantidade"])
                p = _d(t["preco_unitario"])
                tx_taxa = _d(t["taxa"] or 0)
                if t["tipo"] == "compra":
                    caixa -= (q * p) + tx_taxa
                else:
                    caixa += (q * p) - tx_taxa

            custo_compra = (_d(payload.quantidade) * _d(payload.preco_unitario)) + _d(payload.taxa)
            if custo_compra > caixa + TOLERANCIA_BRL:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Saldo fictício insuficiente na carteira simulada. "
                        f"Disponível: R$ {float(caixa):,.2f} | Custo da compra: R$ {float(custo_compra):,.2f}"
                    ),
                )

        # 4. Insere a transação com moeda_id normalizado e data_transacao
        cursor.execute(
            """
            INSERT INTO transacoes (
                carteira_id, moeda_id, simbolo, tipo, quantidade, preco_unitario, taxa, data_transacao
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload.carteira_id,
                moeda_id,
                simbolo,
                payload.tipo,
                payload.quantidade,
                payload.preco_unitario,
                payload.taxa,
                data_tx,
            ),
        )
        nova_id = cursor.lastrowid
        cursor.execute("SELECT * FROM transacoes WHERE id = %s", (nova_id,))
        return formatar_transacao(cursor.fetchone())


@router.get(
    "",
    response_model=List[TransacaoResponse],
    summary="Listar transações das carteiras do usuário autenticado",
)
def listar_transacoes(
    carteira_id: Optional[int] = Query(None, description="Filtrar por ID da carteira"),
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    if carteira_id is not None:
        garantir_propriedade_carteira(carteira_id, usuario_atual)
        with get_db_cursor() as cursor:
            cursor.execute(
                "SELECT * FROM transacoes WHERE carteira_id = %s ORDER BY data_transacao DESC, id DESC",
                (carteira_id,),
            )
            rows = cursor.fetchall()
            return [formatar_transacao(r) for r in rows]

    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT t.*
            FROM transacoes t
            JOIN carteiras c ON t.carteira_id = c.id
            WHERE c.usuario_id = %s
            ORDER BY t.data_transacao DESC, t.id DESC
            """,
            (usuario_atual["id"],),
        )
        rows = cursor.fetchall()
        return [formatar_transacao(r) for r in rows]


@router.get(
    "/carteira/{carteira_id}",
    response_model=List[TransacaoResponse],
    summary="Listar histórico de transações de uma carteira do usuário autenticado",
)
def listar_transacoes_por_carteira(
    carteira_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_propriedade_carteira(carteira_id, usuario_atual)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT * FROM transacoes WHERE carteira_id = %s ORDER BY data_transacao DESC, id DESC",
            (carteira_id,),
        )
        rows = cursor.fetchall()
        return [formatar_transacao(r) for r in rows]


@router.delete(
    "/{transacao_id}",
    status_code=status.HTTP_200_OK,
    summary="Remover uma transação por ID (bloqueia exclusão de compra se houver vendas posteriores que dependam dela)",
)
def deletar_transacao(
    transacao_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute(
            """
            SELECT t.*, c.usuario_id, c.tipo AS tipo_carteira, c.saldo_inicial
            FROM transacoes t
            JOIN carteiras c ON t.carteira_id = c.id
            WHERE t.id = %s
            FOR UPDATE
            """,
            (transacao_id,),
        )
        tx_alvo = cursor.fetchone()
        if not tx_alvo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Transação não encontrada.",
            )
        if int(tx_alvo["usuario_id"]) != int(usuario_atual["id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acesso negado: esta transação pertence a outro usuário.",
            )

        carteira_id = tx_alvo["carteira_id"]
        moeda_id_alvo = normalizar_moeda_id(tx_alvo["moeda_id"])
        simbolo = (tx_alvo["simbolo"] or moeda_id_alvo[:3]).upper()

        if tx_alvo["tipo"] == "compra":
            cursor.execute(
                """
                SELECT id, moeda_id, simbolo, tipo, quantidade, preco_unitario, taxa, data_transacao
                FROM transacoes
                WHERE carteira_id = %s AND id != %s
                ORDER BY data_transacao ASC, id ASC
                FOR UPDATE
                """,
                (carteira_id, transacao_id),
            )
            restantes = list(cursor.fetchall())
            try:
                _validar_historico_cronologico_moeda(restantes, moeda_id_alvo, simbolo)
            except HTTPException:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Não é possível excluir esta compra de {simbolo} porque existem vendas posteriores "
                        f"que dependem deste saldo. Exclua as vendas posteriores primeiro."
                    ),
                )

        cursor.execute("DELETE FROM transacoes WHERE id = %s", (transacao_id,))
        return {"ok": True, "mensagem": f"Transação {transacao_id} removida com sucesso."}
