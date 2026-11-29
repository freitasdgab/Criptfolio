from fastapi import APIRouter, Query
from backend.schemas import SimuladorAportesRequest

router = APIRouter(prefix="/simulador", tags=["7. Simulador de Aportes Mensais"])


def calcular_projecao_aportes(
    valor_inicial: float,
    aporte_mensal: float,
    meses: int,
    rentabilidade_mensal_pct: float,
) -> dict:
    taxa = rentabilidade_mensal_pct / 100.0
    saldo_acumulado = valor_inicial
    total_aportado = valor_inicial
    evolucao_mensal = [
        {
            "mes": 0,
            "total_aportado_brl": round(total_aportado, 2),
            "rendimento_acumulado_brl": 0.0,
            "patrimonio_estimado_brl": round(saldo_acumulado, 2),
        }
    ]

    for mes in range(1, meses + 1):
        # Juros compostos sobre o saldo do mês + novo aporte mensal
        rendimento_mes = saldo_acumulado * taxa
        saldo_acumulado = saldo_acumulado + rendimento_mes + aporte_mensal
        total_aportado += aporte_mensal
        rendimento_acumulado = saldo_acumulado - total_aportado

        evolucao_mensal.append(
            {
                "mes": mes,
                "total_aportado_brl": round(total_aportado, 2),
                "rendimento_acumulado_brl": round(rendimento_acumulado, 2),
                "patrimonio_estimado_brl": round(saldo_acumulado, 2),
            }
        )

    rendimento_final = saldo_acumulado - total_aportado
    percentual_ganho = ((rendimento_final / total_aportado) * 100.0) if total_aportado > 0 else 0.0

    return {
        "parametros": {
            "valor_inicial_brl": round(valor_inicial, 2),
            "aporte_mensal_brl": round(aporte_mensal, 2),
            "meses": meses,
            "rentabilidade_mensal_pct": round(rentabilidade_mensal_pct, 2),
        },
        "resultado_final": {
            "total_aportado_brl": round(total_aportado, 2),
            "total_juros_rendimento_brl": round(rendimento_final, 2),
            "montante_final_brl": round(saldo_acumulado, 2),
            "ganho_percentual_sobre_aportes": round(percentual_ganho, 2),
        },
        "grafico_evolucao": evolucao_mensal,
    }


@router.post(
    "/aportes",
    summary="Simular aportes mensais e gerar curva de evolução (POST)",
)
def simular_aportes_post(payload: SimuladorAportesRequest):
    return calcular_projecao_aportes(
        valor_inicial=float(payload.valor_inicial),
        aporte_mensal=float(payload.aporte_mensal),
        meses=payload.meses,
        rentabilidade_mensal_pct=float(payload.rentabilidade_mensal_pct),
    )


@router.get(
    "/aportes",
    summary="Simular aportes mensais via parâmetros na URL (GET)",
)
def simular_aportes_get(
    aporte_mensal: float = Query(500.0, gt=0, description="Valor aportado todo mês em BRL"),
    meses: int = Query(24, ge=1, le=600, description="Quantidade de meses"),
    rentabilidade_mensal_pct: float = Query(1.5, gt=-100, le=100, description="Rentabilidade estimada ao mês (%)"),
    valor_inicial: float = Query(0.0, ge=0, description="Valor inicial já investido em BRL"),
):
    return calcular_projecao_aportes(
        valor_inicial=valor_inicial,
        aporte_mensal=aporte_mensal,
        meses=meses,
        rentabilidade_mensal_pct=rentabilidade_mensal_pct,
    )
