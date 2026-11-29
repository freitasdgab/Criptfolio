import logging
from datetime import date
from typing import List, Dict, Any
from fastapi import APIRouter, Depends, status

from backend.auth import garantir_propriedade_carteira, obter_usuario_atual
from backend.database import get_db_cursor
from backend.services.portfolio import calcular_resumo_carteira

logger = logging.getLogger("criptfolio.evolucao")

router = APIRouter(prefix="/evolucao", tags=["8. Evolução do Patrimônio (Gráfico de Linha)"])


def registrar_snapshot_diario_carteira(carteira_id: int) -> dict:
    """
    Calcula o valor atual em cripto da carteira e salva/atualiza o registro do dia em historico_patrimonio.
    Usa patrimonio_cripto_brl para refletir a evolução real dos ativos investidos.
    """
    resumo = calcular_resumo_carteira(carteira_id)
    valor_patrimonio = resumo["resumo_financeiro"]["patrimonio_cripto_brl"]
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


def registrar_snapshots_todas_carteiras() -> List[Dict[str, Any]]:
    """
    Job diário do APScheduler: grava o snapshot de todas as carteiras automaticamente
    para evitar buracos no gráfico de evolução e permitir a comparação semanal de 7 dias atrás.
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM carteiras ORDER BY id ASC")
        carteiras = cursor.fetchall()

    resultados: List[Dict[str, Any]] = []
    for c in carteiras:
        try:
            snap = registrar_snapshot_diario_carteira(c["id"])
            resultados.append(snap)
        except Exception as exc:
            logger.error("Erro ao salvar snapshot diário da carteira %s: %s", c["id"], exc)
            resultados.append({"carteira_id": c["id"], "erro": str(exc)})
    return resultados


@router.post(
    "/carteira/{carteira_id}/registrar",
    status_code=status.HTTP_200_OK,
    summary="Salvar/atualizar o registro diário do valor da carteira",
)
def salvar_registro_diario(
    carteira_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_propriedade_carteira(carteira_id, usuario_atual)
    return registrar_snapshot_diario_carteira(carteira_id)


@router.get(
    "/carteira/{carteira_id}",
    summary="Obter histórico diário de evolução do patrimônio para o gráfico de linha",
)
def obter_evolucao_carteira(
    carteira_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_propriedade_carteira(carteira_id, usuario_atual)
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
            "lucro_acumulado_brl": round(
                float(r["valor_patrimonio"]) - float(r["total_investido"]), 2
            ),
        }
        for r in rows
    ]

    return {
        "carteira_id": carteira_id,
        "quantidade_registros": len(pontos_grafico),
        "ultimo_registro": snapshot_hoje,
        "historico": pontos_grafico,
    }
