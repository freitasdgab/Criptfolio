from datetime import date
from fastapi import APIRouter, status

from backend.database import get_db_cursor
from backend.services.portfolio import calcular_resumo_carteira

router = APIRouter(prefix="/evolucao", tags=["8. Evolução do Patrimônio (Gráfico de Linha)"])


def registrar_snapshot_diario_carteira(carteira_id: int) -> dict:
    """Calcula o valor atual da carteira e salva/atualiza o registro do dia em historico_patrimonio."""
    resumo = calcular_resumo_carteira(carteira_id)
    valor_patrimonio = resumo["resumo_financeiro"]["patrimonio_total_brl"]
    total_investido = resumo["resumo_financeiro"]["total_investido_brl"]
    hoje = date.today()

    with get_db_cursor(commit=True) as cursor:
        cursor.execute(
            """
            INSERT INTO historico_patrimonio (carteira_id, data_registro, valor_patrimonio, total_investido)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                valor_patrimonio = VALUES(valor_patrimonio),
                total_investido = VALUES(total_investido)
            """,
            (carteira_id, hoje, valor_patrimonio, total_investido),
        )

    return {
        "carteira_id": carteira_id,
        "data_registro": str(hoje),
        "valor_patrimonio_brl": valor_patrimonio,
        "total_investido_brl": total_investido,
    }


@router.post(
    "/carteira/{carteira_id}/registrar",
    status_code=status.HTTP_200_OK,
    summary="Salvar/atualizar o registro diário do valor da carteira",
)
def salvar_registro_diario(carteira_id: int):
    return registrar_snapshot_diario_carteira(carteira_id)


@router.get(
    "/carteira/{carteira_id}",
    summary="Obter histórico diário de evolução do patrimônio para o gráfico de linha",
)
def obter_evolucao_carteira(carteira_id: int):
    # Garante que o snapshot de hoje já esteja atualizado ao consultar o gráfico
    snapshot_hoje = registrar_snapshot_diario_carteira(carteira_id)

    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT data_registro, valor_patrimonio, total_investido
            FROM historico_patrimonio
            WHERE carteira_id = %s
            ORDER BY data_registro ASC
            """,
            (carteira_id,),
        )
        rows = cursor.fetchall()

    pontos_grafico = [
        {
            "data": str(r["data_registro"]),
            "valor_patrimonio_brl": float(r["valor_patrimonio"]),
            "total_investido_brl": float(r["total_investido"]),
            "lucro_acumulado_brl": round(float(r["valor_patrimonio"]) - float(r["total_investido"]), 2),
        }
        for r in rows
    ]

    return {
        "carteira_id": carteira_id,
        "quantidade_registros": len(pontos_grafico),
        "ultimo_registro": snapshot_hoje,
        "historico": pontos_grafico,
    }
