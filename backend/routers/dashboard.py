from fastapi import APIRouter, Depends, HTTPException, status

from backend.auth import (
    garantir_acesso_usuario,
    garantir_propriedade_carteira,
    obter_usuario_atual,
)
from backend.database import get_db_cursor
from backend.services.portfolio import calcular_resumo_carteira

router = APIRouter(prefix="/dashboard", tags=["5. Dashboard e Resumo da Carteira"])


@router.get(
    "/carteira/{carteira_id}",
    summary="Obter resumo completo da carteira (moedas, preço médio, valor atual, lucro realizado/não realizado e gráfico de pizza)",
)
def resumo_completo_carteira(
    carteira_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_propriedade_carteira(carteira_id, usuario_atual)
    return calcular_resumo_carteira(carteira_id)


@router.get(
    "/usuario/{usuario_id}",
    summary="Obter visão consolidada do Dashboard para o usuário autenticado (todas as carteiras)",
)
def dashboard_usuario(
    usuario_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, email, telefone_whatsapp, telegram_chat_id FROM usuarios WHERE id = %s",
            (usuario_id,),
        )
        usuario = cursor.fetchone()
        if not usuario:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário não encontrado.",
            )

        cursor.execute(
            "SELECT id FROM carteiras WHERE usuario_id = %s ORDER BY id ASC",
            (usuario_id,),
        )
        carteiras_rows = cursor.fetchall()

    resumos_carteiras = [calcular_resumo_carteira(c["id"]) for c in carteiras_rows]

    carteiras_reais = [r for r in resumos_carteiras if r["carteira"]["tipo"] == "real"]
    alvos = carteiras_reais if carteiras_reais else resumos_carteiras

    patrimonio_cripto_total = sum(
        r["resumo_financeiro"]["patrimonio_cripto_brl"] for r in alvos
    )
    investido_total = sum(
        r["resumo_financeiro"]["total_investido_brl"] for r in alvos
    )
    lucro_realizado_total = sum(
        r["resumo_financeiro"].get("lucro_realizado_brl", 0.0) for r in alvos
    )
    lucro_total_brl = sum(
        r["resumo_financeiro"]["lucro_prejuizo_total_brl"] for r in alvos
    )
    lucro_total_pct = (
        (lucro_total_brl / investido_total * 100.0) if investido_total > 0 else 0.0
    )

    return {
        "usuario": usuario,
        "consolidado_carteiras_reais": {
            "patrimonio_cripto_brl": round(patrimonio_cripto_total, 2),
            "patrimonio_total_brl": round(patrimonio_cripto_total, 2),
            "total_investido_brl": round(investido_total, 2),
            "lucro_realizado_brl": round(lucro_realizado_total, 2),
            "lucro_prejuizo_brl": round(lucro_total_brl, 2),
            "lucro_prejuizo_pct": round(lucro_total_pct, 2),
        },
        "carteiras": resumos_carteiras,
    }
