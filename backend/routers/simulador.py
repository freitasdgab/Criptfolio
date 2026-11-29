from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, HTTPException, Query, status

from backend.schemas import (
    SimuladorAportesRequest,
    SimuladorDcaHistoricoRequest,
    SimuladorMetaRequest,
)
from backend.services.coingecko import (
    MOEDAS_CATALOGO,
    buscar_historico_precos_coingecko,
    normalizar_moeda_id,
)

router = APIRouter(prefix="/simulador", tags=["7. Simulador de Aportes Mensais"])


def _simular_curva_unica(
    valor_inicial: float,
    aporte_mensal: float,
    meses: int,
    taxa_pct: float,
) -> Dict[str, Any]:
    taxa = taxa_pct / 100.0
    saldo = valor_inicial
    aportado = valor_inicial
    serie = [
        {
            "mes": 0,
            "total_aportado_brl": round(aportado, 2),
            "rendimento_acumulado_brl": 0.0,
            "patrimonio_estimado_brl": round(saldo, 2),
        }
    ]
    for mes in range(1, meses + 1):
        rendimento_mes = saldo * taxa
        saldo = saldo + rendimento_mes + aporte_mensal
        aportado += aporte_mensal
        serie.append(
            {
                "mes": mes,
                "total_aportado_brl": round(aportado, 2),
                "rendimento_acumulado_brl": round(saldo - aportado, 2),
                "patrimonio_estimado_brl": round(saldo, 2),
            }
        )
    rendimento_final = saldo - aportado
    ganho_pct = ((rendimento_final / aportado) * 100.0) if aportado > 0 else 0.0
    return {
        "rentabilidade_mensal_pct": round(taxa_pct, 2),
        "total_aportado_brl": round(aportado, 2),
        "total_juros_rendimento_brl": round(rendimento_final, 2),
        "montante_final_brl": round(saldo, 2),
        "ganho_percentual_sobre_aportes": round(ganho_pct, 2),
        "curva": serie,
    }


def calcular_projecao_aportes(
    valor_inicial: float,
    aporte_mensal: float,
    meses: int,
    rentabilidade_mensal_pct: float,
    taxa_pessimista_pct: Optional[float] = None,
    taxa_otimista_pct: Optional[float] = None,
) -> dict:
    """
    Gera a projeção com 3 cenários para criptoativos:
    - Pessimista (ex: mercado lateral/baixa)
    - Moderado (taxa base escolhida)
    - Otimista (ciclo de alta)
    """
    taxa_mod = float(rentabilidade_mensal_pct)
    taxa_pess = (
        float(taxa_pessimista_pct)
        if taxa_pessimista_pct is not None
        else round(max(-15.0, taxa_mod - 1.5), 2)
    )
    taxa_otim = (
        float(taxa_otimista_pct)
        if taxa_otimista_pct is not None
        else round(min(50.0, taxa_mod + 2.0), 2)
    )

    cenario_pessimista = _simular_curva_unica(valor_inicial, aporte_mensal, meses, taxa_pess)
    cenario_moderado = _simular_curva_unica(valor_inicial, aporte_mensal, meses, taxa_mod)
    cenario_otimista = _simular_curva_unica(valor_inicial, aporte_mensal, meses, taxa_otim)

    grafico_combinado = []
    for idx in range(meses + 1):
        p_mod = cenario_moderado["curva"][idx]
        p_pess = cenario_pessimista["curva"][idx]
        p_otim = cenario_otimista["curva"][idx]
        grafico_combinado.append(
            {
                "mes": idx,
                "total_aportado_brl": p_mod["total_aportado_brl"],
                "rendimento_acumulado_brl": p_mod["rendimento_acumulado_brl"],
                "patrimonio_estimado_brl": p_mod["patrimonio_estimado_brl"],
                "patrimonio_pessimista_brl": p_pess["patrimonio_estimado_brl"],
                "patrimonio_moderado_brl": p_mod["patrimonio_estimado_brl"],
                "patrimonio_otimista_brl": p_otim["patrimonio_estimado_brl"],
            }
        )

    return {
        "parametros": {
            "valor_inicial_brl": round(valor_inicial, 2),
            "aporte_mensal_brl": round(aporte_mensal, 2),
            "meses": meses,
            "rentabilidade_mensal_pct": round(taxa_mod, 2),
            "taxa_pessimista_pct": round(taxa_pess, 2),
            "taxa_otimista_pct": round(taxa_otim, 2),
        },
        "resultado_final": {
            "total_aportado_brl": cenario_moderado["total_aportado_brl"],
            "total_juros_rendimento_brl": cenario_moderado["total_juros_rendimento_brl"],
            "montante_final_brl": cenario_moderado["montante_final_brl"],
            "ganho_percentual_sobre_aportes": cenario_moderado["ganho_percentual_sobre_aportes"],
        },
        "cenarios": {
            "pessimista": {
                "rotulo": "Pessimista / Conservador",
                "rentabilidade_mensal_pct": cenario_pessimista["rentabilidade_mensal_pct"],
                "montante_final_brl": cenario_pessimista["montante_final_brl"],
                "total_juros_rendimento_brl": cenario_pessimista["total_juros_rendimento_brl"],
                "ganho_percentual_sobre_aportes": cenario_pessimista["ganho_percentual_sobre_aportes"],
            },
            "moderado": {
                "rotulo": "Moderado (Base)",
                "rentabilidade_mensal_pct": cenario_moderado["rentabilidade_mensal_pct"],
                "montante_final_brl": cenario_moderado["montante_final_brl"],
                "total_juros_rendimento_brl": cenario_moderado["total_juros_rendimento_brl"],
                "ganho_percentual_sobre_aportes": cenario_moderado["ganho_percentual_sobre_aportes"],
            },
            "otimista": {
                "rotulo": "Otimista (Ciclo de Alta)",
                "rentabilidade_mensal_pct": cenario_otimista["rentabilidade_mensal_pct"],
                "montante_final_brl": cenario_otimista["montante_final_brl"],
                "total_juros_rendimento_brl": cenario_otimista["total_juros_rendimento_brl"],
                "ganho_percentual_sobre_aportes": cenario_otimista["ganho_percentual_sobre_aportes"],
            },
        },
        "grafico_evolucao": grafico_combinado,
    }


def calcular_aporte_para_meta(
    valor_alvo: float,
    patrimonio_atual: float,
    meses: int,
    rentabilidade_mensal_pct: float,
) -> Dict[str, Any]:
    """
    Responde à pergunta: "Quanto preciso aportar por mês para chegar na minha meta?"
    Calcula o aporte mensal necessário sem juros (linear) e nos 3 cenários (pessimista, moderado e otimista).
    """
    faltante_linear = max(0.0, valor_alvo - patrimonio_atual)
    aporte_sem_juros = round(faltante_linear / meses, 2) if meses > 0 else faltante_linear

    def _aporte_com_taxa(taxa_pct: float) -> float:
        r = taxa_pct / 100.0
        if abs(r) < 1e-9:
            return aporte_sem_juros
        fator = (1.0 + r) ** meses
        fv_inicial = patrimonio_atual * fator
        restante_fv = valor_alvo - fv_inicial
        if restante_fv <= 0:
            return 0.0
        pmt = restante_fv * r / (fator - 1.0)
        return round(max(0.0, pmt), 2)

    taxa_mod = float(rentabilidade_mensal_pct)
    taxa_pess = round(max(-15.0, taxa_mod - 1.5), 2)
    taxa_otim = round(min(50.0, taxa_mod + 2.0), 2)

    return {
        "valor_alvo_brl": round(valor_alvo, 2),
        "patrimonio_atual_brl": round(patrimonio_atual, 2),
        "valor_faltante_brl": round(faltante_linear, 2),
        "meses": meses,
        "aporte_mensal_sem_rendimento_brl": aporte_sem_juros,
        "cenarios_aporte_necessario": {
            "pessimista": {
                "rentabilidade_mensal_pct": taxa_pess,
                "aporte_mensal_necessario_brl": _aporte_com_taxa(taxa_pess),
            },
            "moderado": {
                "rentabilidade_mensal_pct": taxa_mod,
                "aporte_mensal_necessario_brl": _aporte_com_taxa(taxa_mod),
            },
            "otimista": {
                "rentabilidade_mensal_pct": taxa_otim,
                "aporte_mensal_necessario_brl": _aporte_com_taxa(taxa_otim),
            },
        },
    }


def simular_dca_historico_real(
    moeda_id: str,
    aporte_mensal: float,
    meses: int = 12,
) -> Dict[str, Any]:
    """
    Simula: "E se eu tivesse aportado R$ X por mês em BTC (ou outra cripto) nos últimos N meses?"
    Usa o histórico real de preços em BRL retornado pela CoinGecko.
    """
    m_id = normalizar_moeda_id(moeda_id)
    cat = MOEDAS_CATALOGO.get(m_id, {})
    simbolo = cat.get("simbolo", m_id[:3].upper())
    nome = cat.get("nome", m_id.capitalize())

    dias_totais = min(365, max(30, meses * 30))
    pontos = buscar_historico_precos_coingecko(m_id, dias=dias_totais)
    if not pontos or len(pontos) < 2:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Histórico real da CoinGecko indisponível no momento para '{nome} ({simbolo})'. "
                f"Tente novamente em alguns instantes."
            ),
        )

    total_pontos = len(pontos)
    passo = max(1, (total_pontos - 1) // meses)
    indices_aportes = [max(0, (total_pontos - 1) - (i * passo)) for i in range(meses, 0, -1)]

    preco_atual_real = float(pontos[-1]["preco_brl"])
    qtd_acumulada = 0.0
    total_aportado = 0.0
    historico_aportes: List[Dict[str, Any]] = []

    for num_mes, idx in enumerate(indices_aportes, start=1):
        ponto = pontos[idx]
        preco_na_data = float(ponto["preco_brl"])
        if preco_na_data <= 0:
            continue
        qtd_comprada = aporte_mensal / preco_na_data
        qtd_acumulada += qtd_comprada
        total_aportado += aporte_mensal
        data_iso = datetime.fromtimestamp(
            ponto["timestamp_ms"] / 1000.0, tz=timezone.utc
        ).strftime("%Y-%m-%d")
        patrimonio_na_data = qtd_acumulada * preco_na_data

        historico_aportes.append(
            {
                "mes": num_mes,
                "data": data_iso,
                "preco_moeda_brl": round(preco_na_data, 2),
                "aporte_brl": round(aporte_mensal, 2),
                "quantidade_comprada": round(qtd_comprada, 8),
                "quantidade_acumulada": round(qtd_acumulada, 8),
                "total_aportado_brl": round(total_aportado, 2),
                "patrimonio_na_data_brl": round(patrimonio_na_data, 2),
                "patrimonio_a_preco_hoje_brl": round(qtd_acumulada * preco_atual_real, 2),
            }
        )

    patrimonio_hoje = qtd_acumulada * preco_atual_real
    lucro_brl = patrimonio_hoje - total_aportado
    lucro_pct = ((lucro_brl / total_aportado) * 100.0) if total_aportado > 0 else 0.0
    preco_medio_dca = (total_aportado / qtd_acumulada) if qtd_acumulada > 0 else 0.0

    return {
        "moeda_id": m_id,
        "simbolo": simbolo,
        "nome": nome,
        "meses": meses,
        "aporte_mensal_brl": round(aporte_mensal, 2),
        "preco_atual_brl": round(preco_atual_real, 2),
        "preco_medio_compra_brl": round(preco_medio_dca, 2),
        "quantidade_total_acumulada": round(qtd_acumulada, 8),
        "total_aportado_brl": round(total_aportado, 2),
        "patrimonio_final_real_brl": round(patrimonio_hoje, 2),
        "lucro_prejuizo_brl": round(lucro_brl, 2),
        "lucro_prejuizo_pct": round(lucro_pct, 2),
        "aportes_mensais": historico_aportes,
    }


@router.post(
    "/aportes",
    summary="Simular aportes mensais em 3 cenários (pessimista, moderado e otimista)",
)
def simular_aportes_post(payload: SimuladorAportesRequest):
    return calcular_projecao_aportes(
        valor_inicial=float(payload.valor_inicial),
        aporte_mensal=float(payload.aporte_mensal),
        meses=payload.meses,
        rentabilidade_mensal_pct=float(payload.rentabilidade_mensal_pct),
        taxa_pessimista_pct=(
            float(payload.taxa_pessimista_pct)
            if payload.taxa_pessimista_pct is not None
            else None
        ),
        taxa_otimista_pct=(
            float(payload.taxa_otimista_pct)
            if payload.taxa_otimista_pct is not None
            else None
        ),
    )


@router.get(
    "/aportes",
    summary="Simular aportes mensais em 3 cenários via parâmetros na URL (GET)",
)
def simular_aportes_get(
    aporte_mensal: float = Query(500.0, gt=0, description="Valor aportado todo mês em BRL"),
    meses: int = Query(24, ge=1, le=600, description="Quantidade de meses"),
    rentabilidade_mensal_pct: float = Query(1.5, gt=-100, le=100, description="Rentabilidade moderada ao mês (%)"),
    valor_inicial: float = Query(0.0, ge=0, description="Valor inicial já investido em BRL"),
    taxa_pessimista_pct: Optional[float] = Query(None, gt=-100, le=100),
    taxa_otimista_pct: Optional[float] = Query(None, gt=-100, le=100),
):
    return calcular_projecao_aportes(
        valor_inicial=valor_inicial,
        aporte_mensal=aporte_mensal,
        meses=meses,
        rentabilidade_mensal_pct=rentabilidade_mensal_pct,
        taxa_pessimista_pct=taxa_pessimista_pct,
        taxa_otimista_pct=taxa_otimista_pct,
    )


@router.post(
    "/meta-aporte",
    summary="Calcular quanto aportar por mês para atingir uma meta de patrimônio",
)
def calcular_aporte_meta_post(payload: SimuladorMetaRequest):
    return calcular_aporte_para_meta(
        valor_alvo=float(payload.valor_alvo),
        patrimonio_atual=float(payload.patrimonio_atual),
        meses=payload.meses,
        rentabilidade_mensal_pct=float(payload.rentabilidade_mensal_pct),
    )


@router.post(
    "/dca-historico",
    summary="Simular 'E se eu tivesse aportado R$ X por mês nos últimos 12 meses?' com histórico real da CoinGecko",
)
def simular_dca_historico_post(payload: SimuladorDcaHistoricoRequest):
    return simular_dca_historico_real(
        moeda_id=payload.moeda_id,
        aporte_mensal=float(payload.aporte_mensal),
        meses=payload.meses,
    )


@router.get(
    "/dca-historico",
    summary="Simular DCA histórico real da CoinGecko via GET",
)
def simular_dca_historico_get(
    moeda_id: str = Query("bitcoin", description="ID ou símbolo da criptomoeda (ex: bitcoin, ethereum, solana)"),
    aporte_mensal: float = Query(100.0, gt=0, description="Valor aportado por mês em BRL"),
    meses: int = Query(12, ge=1, le=12, description="Quantidade de meses passados (1 a 12)"),
):
    return simular_dca_historico_real(
        moeda_id=moeda_id,
        aporte_mensal=aporte_mensal,
        meses=meses,
    )
