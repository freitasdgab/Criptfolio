from fastapi import APIRouter, HTTPException, Query, status

from backend.services.coingecko import (
    MOEDAS_CATALOGO,
    buscar_precos_coingecko,
    normalizar_moeda_id,
)

router = APIRouter(prefix="/precos", tags=["4. Preços (CoinGecko)"])


@router.get(
    "/catalogo",
    summary="Listar catálogo de moedas populares suportadas",
)
def listar_catalogo_moedas():
    """Retorna as moedas mais populares com seus IDs da CoinGecko e símbolos para facilitar selects no Front-end."""
    return [
        {"moeda_id": m_id, "simbolo": info["simbolo"], "nome": info["nome"]}
        for m_id, info in MOEDAS_CATALOGO.items()
    ]


@router.get(
    "",
    summary="Buscar preço atual em BRL de uma ou várias moedas",
)
def obter_precos_moedas(
    moedas: str = Query(
        "bitcoin,ethereum,solana",
        description="IDs ou símbolos das moedas separados por vírgula (ex: bitcoin,ethereum,solana ou btc,eth,sol)",
    )
):
    lista_raw = [m.strip() for m in moedas.split(",") if m.strip()]
    if not lista_raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe pelo menos uma moeda no parâmetro 'moedas'.",
        )

    ids_normalizados = []
    for m in lista_raw:
        norm = normalizar_moeda_id(m)
        if norm and norm not in ids_normalizados:
            ids_normalizados.append(norm)

    dados = buscar_precos_coingecko(ids_normalizados)

    encontradas = []
    indisponiveis = []
    possui_contingencia = False

    for m_id in ids_normalizados:
        item = dados.get(m_id)
        if item:
            encontradas.append(item)
            if item.get("preco_indisponivel"):
                indisponiveis.append(m_id)
            if item.get("contingencia"):
                possui_contingencia = True

    return {
        "moeda_referencia": "BRL",
        "quantidade": len(encontradas),
        "possui_contingencia": possui_contingencia,
        "indisponiveis": indisponiveis,
        "precos": encontradas,
    }


@router.get(
    "/{moeda_id}",
    summary="Buscar preço atual em BRL de uma única moeda",
)
def obter_preco_unico(moeda_id: str):
    m_id = normalizar_moeda_id(moeda_id)
    dados = buscar_precos_coingecko([m_id])
    if m_id not in dados:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Moeda '{moeda_id}' não encontrada na CoinGecko.",
        )
    return dados[m_id]
