from fastapi import APIRouter, HTTPException, status

from backend.database import get_db_cursor
from backend.services.portfolio import calcular_resumo_carteira

router = APIRouter(prefix="/dashboard", tags=["5. Dashboard e Resumo da Carteira"])


@router.get(
    "/carteira/{carteira_id}",
    summary="Obter resumo completo da carteira (moedas, preço médio, valor atual, lucro e gráfico de pizza)",
)
def resumo_completo_carteira(carteira_id: int):
    """
    Devolve todos os indicadores exigidos nas Fases 3 e 4 para uma carteira:
    - Patrimônio total atual em BRL
    - Lucro/prejuízo total em R$ e %
    - Dados prontos para o gráfico de pizza (distribuição por moeda)
    - Tabela detalhada de cada moeda (quantidade, preço médio, preço atual, valor atual, lucro R$ e %, variação 24h/7d)
    """
    return calcular_resumo_carteira(carteira_id)


@router.get(
    "/usuario/{usuario_id}",
    summary="Obter visão consolidada do Dashboard para um usuário (todas as carteiras)",
)
def dashboard_usuario(usuario_id: int):
    """Retorna o resumo de todas as carteiras (reais e simuladas) de um usuário, além da carteira principal."""
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, email, telefone_whatsapp FROM usuarios WHERE id = %s",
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

    # Consolida patrimônio das carteiras reais
    patrimonio_real_total = sum(
        r["resumo_financeiro"]["patrimonio_total_brl"]
        for r in resumos_carteiras
        if r["carteira"]["tipo"] == "real"
    )
    investido_real_total = sum(
        r["resumo_financeiro"]["total_investido_brl"]
        for r in resumos_carteiras
        if r["carteira"]["tipo"] == "real"
    )
    lucro_real_brl = patrimonio_real_total - investido_real_total
    lucro_real_pct = (
        (lucro_real_brl / investido_real_total * 100.0) if investido_real_total > 0 else 0.0
    )

    return {
        "usuario": usuario,
        "consolidado_carteiras_reais": {
            "patrimonio_total_brl": round(patrimonio_real_total, 2),
            "total_investido_brl": round(investido_real_total, 2),
            "lucro_prejuizo_brl": round(lucro_real_brl, 2),
            "lucro_prejuizo_pct": round(lucro_real_pct, 2),
        },
        "carteiras": resumos_carteiras,
    }
