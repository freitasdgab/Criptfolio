from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List, Optional
from fastapi import HTTPException, status

from backend.database import get_db_cursor
from backend.services.coingecko import MOEDAS_CATALOGO, buscar_precos_coingecko, normalizar_moeda_id

ZERO = Decimal("0")
CENT = Decimal("0.01")
QTD_PREC = Decimal("0.00000001")
PRECO_PREC = Decimal("0.0000000001")


def _d(valor: Any) -> Decimal:
    if valor is None:
        return ZERO
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


def _q2(valor: Decimal) -> float:
    return float(valor.quantize(CENT, rounding=ROUND_HALF_UP))


def _q_preco(valor: Decimal) -> float:
    """Mantém até 10 casas decimais para moedas baratas (ex: SHIB, PEPE) e 2 casas para valores normais."""
    if abs(valor) > ZERO and abs(valor) < Decimal("1.00"):
        return float(valor.quantize(PRECO_PREC, rounding=ROUND_HALF_UP))
    return _q2(valor)


def calcular_resumo_carteira(carteira_id: int) -> Dict[str, Any]:
    """
    Calcula o resumo completo de uma carteira (real ou simulada) usando Decimal:
    - Cada moeda com quantidade atual, preço médio de compra, custo acumulado,
      lucro realizado nas vendas, lucro não realizado, resultado total,
      preço atual na CoinGecko (BRL) — tratando indisponibilidade sem falsificar dados —,
      e % de participação (para o gráfico de pizza).
    - Totais do Dashboard: patrimônio total em cripto, saldo em caixa (para carteira simulada),
      patrimônio total geral, total investido, lucro não realizado, lucro realizado e resultado total.
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM carteiras WHERE id = %s", (carteira_id,))
        carteira = cursor.fetchone()
        if not carteira:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carteira não encontrada.",
            )

        cursor.execute(
            """
            SELECT * FROM transacoes
            WHERE carteira_id = %s
            ORDER BY data_transacao ASC, id ASC
            """,
            (carteira_id,),
        )
        transacoes = cursor.fetchall()

    posicoes: Dict[str, Dict[str, Any]] = {}
    fluxo_caixa_brl = ZERO

    for t in transacoes:
        m_id = normalizar_moeda_id(t["moeda_id"])
        simbolo = (t["simbolo"] or m_id[:3]).upper()
        qtd = _d(t["quantidade"])
        preco = _d(t["preco_unitario"])
        taxa = _d(t["taxa"] or 0)
        tipo = t["tipo"]

        if m_id not in posicoes:
            posicoes[m_id] = {
                "moeda_id": m_id,
                "simbolo": simbolo,
                "quantidade_atual": ZERO,
                "custo_acumulado": ZERO,
                "preco_medio": ZERO,
                "taxas_pagas": ZERO,
                "lucro_realizado": ZERO,
                "total_comprado_historico": ZERO,
            }

        pos = posicoes[m_id]
        pos["taxas_pagas"] += taxa

        if tipo == "compra":
            custo_nova_compra = (qtd * preco) + taxa
            novo_custo_total = pos["custo_acumulado"] + custo_nova_compra
            nova_qtd_total = pos["quantidade_atual"] + qtd
            pos["quantidade_atual"] = nova_qtd_total
            pos["custo_acumulado"] = novo_custo_total
            pos["preco_medio"] = (
                (novo_custo_total / nova_qtd_total) if nova_qtd_total > ZERO else ZERO
            )
            pos["total_comprado_historico"] += custo_nova_compra
            fluxo_caixa_brl -= custo_nova_compra
        elif tipo == "venda":
            # Acumula o lucro/prejuízo realizado na venda e reduz proporcionalmente o custo acumulado
            receita_liquida = (qtd * preco) - taxa
            custo_vendido = qtd * pos["preco_medio"]
            lucro_venda = receita_liquida - custo_vendido
            pos["lucro_realizado"] += lucro_venda

            qtd_restante = pos["quantidade_atual"] - qtd
            if qtd_restante <= QTD_PREC:
                pos["quantidade_atual"] = ZERO
                pos["custo_acumulado"] = ZERO
            else:
                pos["quantidade_atual"] = qtd_restante
                pos["custo_acumulado"] = qtd_restante * pos["preco_medio"]

            fluxo_caixa_brl += receita_liquida

    # Moedas com saldo ativo em carteira
    moedas_ativas_ids = [
        m_id for m_id, p in posicoes.items() if p["quantidade_atual"] > QTD_PREC
    ]

    # Busca preços atuais na CoinGecko em BRL
    precos_atuais = buscar_precos_coingecko(moedas_ativas_ids)

    ativos_detalhados: List[Dict[str, Any]] = []
    posicoes_encerradas: List[Dict[str, Any]] = []
    patrimonio_cripto_atual = ZERO
    total_investido_ativo = ZERO
    lucro_nao_realizado_total = ZERO
    lucro_realizado_total = sum((p["lucro_realizado"] for p in posicoes.values()), ZERO)
    total_comprado_historico_geral = sum(
        (p["total_comprado_historico"] for p in posicoes.values()), ZERO
    )
    possui_preco_indisponivel = False
    possui_dados_contingencia = False
    avisos_precos: List[str] = []

    for m_id, pos in posicoes.items():
        qtd = pos["quantidade_atual"]
        preco_medio = pos["preco_medio"]
        custo_total = pos["custo_acumulado"]
        lucro_realizado_pos = pos["lucro_realizado"]

        if qtd <= QTD_PREC:
            cat = MOEDAS_CATALOGO.get(m_id, {})
            posicoes_encerradas.append(
                {
                    "moeda_id": m_id,
                    "nome": cat.get("nome", m_id.capitalize()),
                    "simbolo": pos["simbolo"],
                    "lucro_realizado_brl": _q2(lucro_realizado_pos),
                    "taxas_pagas_brl": _q2(pos["taxas_pagas"]),
                }
            )
            continue

        info_preco = precos_atuais.get(m_id, {})
        preco_raw = info_preco.get("preco_atual_brl")
        preco_indisponivel = bool(info_preco.get("preco_indisponivel")) or (preco_raw is None)
        contingencia = bool(info_preco.get("contingencia"))
        fonte_preco = info_preco.get("fonte", "indisponivel")
        nome_moeda = info_preco.get("nome", m_id.capitalize())
        aviso_moeda = info_preco.get("aviso")

        if aviso_moeda:
            avisos_precos.append(f"{pos['simbolo']}: {aviso_moeda}")

        total_investido_ativo += custo_total

        if preco_indisponivel:
            possui_preco_indisponivel = True
            preco_atual_out: Optional[float] = None
            valor_atual_dec = ZERO
            lucro_nao_realizado_dec: Optional[Decimal] = None
            lucro_total_ativo_dec = lucro_realizado_pos
            lucro_pct_out: Optional[float] = None
        else:
            if contingencia:
                possui_dados_contingencia = True
            preco_atual_dec = _d(preco_raw)
            preco_atual_out = _q_preco(preco_atual_dec)
            valor_atual_dec = qtd * preco_atual_dec
            lucro_nao_realizado_dec = valor_atual_dec - custo_total
            lucro_total_ativo_dec = lucro_nao_realizado_dec + lucro_realizado_pos
            patrimonio_cripto_atual += valor_atual_dec
            lucro_nao_realizado_total += lucro_nao_realizado_dec

            base_pct = custo_total if custo_total > ZERO else pos["total_comprado_historico"]
            if base_pct > ZERO:
                lucro_pct_out = _q2((lucro_total_ativo_dec / base_pct) * Decimal("100"))
            else:
                lucro_pct_out = 0.0

        var_24h_raw = info_preco.get("variacao_24h_pct")
        var_7d_raw = info_preco.get("variacao_7d_pct")

        ativos_detalhados.append(
            {
                "moeda_id": m_id,
                "nome": nome_moeda,
                "simbolo": pos["simbolo"],
                "quantidade": float(qtd.quantize(QTD_PREC, rounding=ROUND_HALF_UP)),
                "preco_medio_brl": _q_preco(preco_medio),
                "preco_atual_brl": preco_atual_out,
                "preco_indisponivel": preco_indisponivel,
                "contingencia": contingencia,
                "aviso_preco": aviso_moeda,
                "total_investido_brl": _q2(custo_total),
                "valor_atual_brl": _q2(valor_atual_dec) if not preco_indisponivel else None,
                "lucro_nao_realizado_brl": (
                    _q2(lucro_nao_realizado_dec)
                    if lucro_nao_realizado_dec is not None
                    else None
                ),
                "lucro_realizado_brl": _q2(lucro_realizado_pos),
                "lucro_prejuizo_brl": _q2(lucro_total_ativo_dec),
                "lucro_prejuizo_pct": lucro_pct_out,
                "variacao_24h_pct": float(var_24h_raw) if var_24h_raw is not None else None,
                "variacao_7d_pct": float(var_7d_raw) if var_7d_raw is not None else None,
                "percentual_carteira": 0.0,
                "fonte_preco": fonte_preco,
                "_valor_ordenacao": valor_atual_dec,
            }
        )

    # Calcula a distribuição percentual de cada moeda (para o gráfico de pizza do Dashboard)
    distribuicao_pizza: List[Dict[str, Any]] = []
    for ativo in ativos_detalhados:
        val_dec = ativo.pop("_valor_ordenacao")
        if patrimonio_cripto_atual > ZERO and not ativo["preco_indisponivel"]:
            pct = _q2((val_dec / patrimonio_cripto_atual) * Decimal("100"))
        else:
            pct = 0.0
        ativo["percentual_carteira"] = pct
        if not ativo["preco_indisponivel"]:
            distribuicao_pizza.append(
                {
                    "moeda_id": ativo["moeda_id"],
                    "simbolo": ativo["simbolo"],
                    "nome": ativo["nome"],
                    "valor_atual_brl": ativo["valor_atual_brl"],
                    "percentual": pct,
                }
            )

    ativos_detalhados.sort(
        key=lambda x: x["valor_atual_brl"] if x["valor_atual_brl"] is not None else -1.0,
        reverse=True,
    )
    distribuicao_pizza.sort(key=lambda x: x["valor_atual_brl"] or 0.0, reverse=True)

    # O resultado total soma o lucro não realizado das posições abertas com o lucro realizado das vendas
    lucro_total_brl = lucro_nao_realizado_total + lucro_realizado_total
    base_investida_pct = (
        total_investido_ativo
        if total_investido_ativo > ZERO
        else total_comprado_historico_geral
    )
    lucro_total_pct = (
        _q2((lucro_total_brl / base_investida_pct) * Decimal("100"))
        if base_investida_pct > ZERO
        else 0.0
    )

    saldo_inicial = _d(carteira["saldo_inicial"] or 0)
    if carteira["tipo"] == "simulada":
        caixa_dec = saldo_inicial + fluxo_caixa_brl
        saldo_caixa_simulado = _q2(caixa_dec if caixa_dec > ZERO else ZERO)
        patrimonio_total_geral = patrimonio_cripto_atual + (
            caixa_dec if caixa_dec > ZERO else ZERO
        )
    else:
        saldo_caixa_simulado = 0.0
        patrimonio_total_geral = patrimonio_cripto_atual

    return {
        "carteira": {
            "id": carteira["id"],
            "usuario_id": carteira["usuario_id"],
            "nome": carteira["nome"],
            "tipo": carteira["tipo"],
            "saldo_inicial_brl": _q2(saldo_inicial),
            "saldo_caixa_disponivel_brl": saldo_caixa_simulado,
        },
        "resumo_financeiro": {
            "patrimonio_cripto_brl": _q2(patrimonio_cripto_atual),
            "patrimonio_total_brl": _q2(patrimonio_total_geral),
            "total_investido_brl": _q2(total_investido_ativo),
            "lucro_nao_realizado_brl": _q2(lucro_nao_realizado_total),
            "lucro_realizado_brl": _q2(lucro_realizado_total),
            "lucro_prejuizo_total_brl": _q2(lucro_total_brl),
            "lucro_prejuizo_total_pct": lucro_total_pct,
            "quantidade_ativos": len(ativos_detalhados),
            "total_transacoes": len(transacoes),
            "possui_preco_indisponivel": possui_preco_indisponivel,
            "possui_dados_contingencia": possui_dados_contingencia,
            "avisos_precos": avisos_precos,
        },
        "grafico_pizza_distribuicao": distribuicao_pizza,
        "ativos": ativos_detalhados,
        "posicoes_encerradas": posicoes_encerradas,
    }
