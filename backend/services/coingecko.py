import logging
import os
import time
from typing import Dict, List, Any, Optional
import httpx

logger = logging.getLogger("criptfolio.coingecko")

COINGECKO_BASE_URL = os.getenv("COINGECKO_BASE_URL", "https://api.coingecko.com/api/v3")

# Catálogo das principais moedas (apenas metadados reais: símbolo e nome, sem preços ou variações inventadas)
MOEDAS_CATALOGO: Dict[str, Dict[str, str]] = {
    "bitcoin": {"simbolo": "BTC", "nome": "Bitcoin"},
    "ethereum": {"simbolo": "ETH", "nome": "Ethereum"},
    "solana": {"simbolo": "SOL", "nome": "Solana"},
    "binancecoin": {"simbolo": "BNB", "nome": "BNB"},
    "ripple": {"simbolo": "XRP", "nome": "XRP"},
    "cardano": {"simbolo": "ADA", "nome": "Cardano"},
    "dogecoin": {"simbolo": "DOGE", "nome": "Dogecoin"},
    "polkadot": {"simbolo": "DOT", "nome": "Polkadot"},
    "avalanche-2": {"simbolo": "AVAX", "nome": "Avalanche"},
    "chainlink": {"simbolo": "LINK", "nome": "Chainlink"},
    "matic-network": {"simbolo": "POL", "nome": "Polygon"},
    "tether": {"simbolo": "USDT", "nome": "Tether USDt"},
    "shiba-inu": {"simbolo": "SHIB", "nome": "Shiba Inu"},
    "pepe": {"simbolo": "PEPE", "nome": "Pepe"},
}

# Cache em memória para evitar bloqueio por limite de requisições (HTTP 429) da CoinGecko gratuita
_PRECOS_CACHE: Dict[str, Dict[str, Any]] = {}
_HISTORICO_CACHE: Dict[str, Dict[str, Any]] = {}
_CACHE_TTL_SEGUNDOS = 60


def normalizar_moeda_id(moeda_id: str) -> str:
    """Converte símbolos comuns ou nomes para o ID padrão da CoinGecko."""
    termo = (moeda_id or "").lower().strip()
    mapa_simbolos = {
        "btc": "bitcoin",
        "eth": "ethereum",
        "sol": "solana",
        "bnb": "binancecoin",
        "xrp": "ripple",
        "ada": "cardano",
        "doge": "dogecoin",
        "dot": "polkadot",
        "avax": "avalanche-2",
        "link": "chainlink",
        "matic": "matic-network",
        "pol": "matic-network",
        "usdt": "tether",
        "shib": "shiba-inu",
        "pepe": "pepe",
    }
    return mapa_simbolos.get(termo, termo)


def buscar_precos_coingecko(moedas_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """
    Busca o preço atual em BRL, variação 24h e variação 7d na CoinGecko para uma ou várias moedas.
    - Não inventa preços fixos se a API cair: utiliza cache de contingência (marcando explicitamente)
      ou retorna preco_indisponivel=True e preco_atual_brl=None.
    """
    if not moedas_ids:
        return {}

    ids_normalizados: List[str] = []
    for m in moedas_ids:
        norm = normalizar_moeda_id(m)
        if norm and norm not in ids_normalizados:
            ids_normalizados.append(norm)

    agora = time.time()
    resultado: Dict[str, Dict[str, Any]] = {}
    ids_para_buscar: List[str] = []

    for m_id in ids_normalizados:
        cache_item = _PRECOS_CACHE.get(m_id)
        if cache_item and (agora - cache_item["timestamp"] < _CACHE_TTL_SEGUNDOS):
            resultado[m_id] = dict(cache_item["dados"])
        else:
            ids_para_buscar.append(m_id)

    if not ids_para_buscar:
        return resultado

    ids_param = ",".join(ids_para_buscar)
    erro_api: Optional[str] = None

    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(
                f"{COINGECKO_BASE_URL}/coins/markets",
                params={
                    "vs_currency": "brl",
                    "ids": ids_param,
                    "price_change_percentage": "24h,7d",
                },
                headers={"Accept": "application/json", "User-Agent": "CriptfolioApp/1.0"},
            )
            if resp.status_code == 200:
                lista_dados = resp.json()
                for item in lista_dados:
                    m_id = item.get("id")
                    if not m_id or item.get("current_price") is None:
                        continue
                    var_24h = item.get("price_change_percentage_24h")
                    var_7d = item.get("price_change_percentage_7d_in_currency")
                    dados_moeda = {
                        "moeda_id": m_id,
                        "simbolo": (item.get("symbol") or m_id[:3]).upper(),
                        "nome": item.get("name") or m_id.capitalize(),
                        "preco_atual_brl": float(item["current_price"]),
                        "variacao_24h_pct": round(float(var_24h), 2) if var_24h is not None else None,
                        "variacao_7d_pct": round(float(var_7d), 2) if var_7d is not None else None,
                        "imagem": item.get("image"),
                        "fonte": "coingecko_ao_vivo",
                        "preco_indisponivel": False,
                        "contingencia": False,
                        "aviso": None,
                    }
                    _PRECOS_CACHE[m_id] = {"timestamp": agora, "dados": dados_moeda}
                    resultado[m_id] = dados_moeda
            else:
                erro_api = f"HTTP {resp.status_code} em /coins/markets"
                logger.warning("Falha na CoinGecko (/coins/markets): %s", erro_api)
                resp_simple = client.get(
                    f"{COINGECKO_BASE_URL}/simple/price",
                    params={
                        "ids": ids_param,
                        "vs_currencies": "brl",
                        "include_24hr_change": "true",
                    },
                    headers={"Accept": "application/json", "User-Agent": "CriptfolioApp/1.0"},
                )
                if resp_simple.status_code == 200:
                    mapa_simple = resp_simple.json()
                    for m_id, info in mapa_simple.items():
                        if isinstance(info, dict) and info.get("brl") is not None:
                            cat = MOEDAS_CATALOGO.get(m_id, {})
                            var_24h = info.get("brl_24h_change")
                            dados_moeda = {
                                "moeda_id": m_id,
                                "simbolo": cat.get("simbolo", m_id[:3].upper()),
                                "nome": cat.get("nome", m_id.capitalize()),
                                "preco_atual_brl": float(info["brl"]),
                                "variacao_24h_pct": round(float(var_24h), 2) if var_24h is not None else None,
                                "variacao_7d_pct": None,
                                "imagem": None,
                                "fonte": "coingecko_simple",
                                "preco_indisponivel": False,
                                "contingencia": False,
                                "aviso": None,
                            }
                            _PRECOS_CACHE[m_id] = {"timestamp": agora, "dados": dados_moeda}
                            resultado[m_id] = dados_moeda
                else:
                    erro_api = f"HTTP {resp_simple.status_code} em /simple/price"
                    logger.warning("Falha na CoinGecko (/simple/price): %s", erro_api)
    except Exception as exc:
        erro_api = str(exc)
        logger.error("Erro ao consultar CoinGecko: %s", erro_api)

    # Trata moedas que não retornaram da API
    for m_id in ids_para_buscar:
        if m_id not in resultado:
            if m_id in _PRECOS_CACHE:
                dados_antigos = dict(_PRECOS_CACHE[m_id]["dados"])
                idade_min = max(1, int((agora - _PRECOS_CACHE[m_id]["timestamp"]) // 60))
                dados_antigos["fonte"] = "cache_contingencia"
                dados_antigos["contingencia"] = True
                dados_antigos["preco_indisponivel"] = False
                dados_antigos["aviso"] = (
                    f"Cotação de contingência (último preço real em cache há {idade_min} min)."
                )
                resultado[m_id] = dados_antigos
            else:
                cat = MOEDAS_CATALOGO.get(m_id, {})
                resultado[m_id] = {
                    "moeda_id": m_id,
                    "simbolo": cat.get("simbolo", m_id[:3].upper()),
                    "nome": cat.get("nome", m_id.capitalize()),
                    "preco_atual_brl": None,
                    "variacao_24h_pct": None,
                    "variacao_7d_pct": None,
                    "imagem": None,
                    "fonte": "indisponivel",
                    "preco_indisponivel": True,
                    "contingencia": True,
                    "aviso": (
                        f"Preço indisponível na CoinGecko ({erro_api or 'moeda não localizada'})."
                    ),
                }

    return resultado


def buscar_historico_precos_coingecko(moeda_id: str, dias: int = 365) -> List[Dict[str, Any]]:
    """
    Busca a série histórica de preços diários em BRL na CoinGecko (/coins/{id}/market_chart)
    para simulação de DCA com dados reais dos últimos meses.
    """
    m_id = normalizar_moeda_id(moeda_id)
    dias_busca = max(30, min(365, int(dias)))
    chave_cache = f"{m_id}:{dias_busca}"
    agora = time.time()

    cache_item = _HISTORICO_CACHE.get(chave_cache)
    if cache_item and (agora - cache_item["timestamp"] < 600):
        return cache_item["dados"]

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                f"{COINGECKO_BASE_URL}/coins/{m_id}/market_chart",
                params={
                    "vs_currency": "brl",
                    "days": str(dias_busca),
                    "interval": "daily",
                },
                headers={"Accept": "application/json", "User-Agent": "CriptfolioApp/1.0"},
            )
            if resp.status_code == 200:
                payload = resp.json()
                precos_raw = payload.get("prices") or []
                pontos = [
                    {"timestamp_ms": int(p[0]), "preco_brl": float(p[1])}
                    for p in precos_raw
                    if isinstance(p, (list, tuple)) and len(p) >= 2 and p[1] is not None
                ]
                if pontos:
                    _HISTORICO_CACHE[chave_cache] = {"timestamp": agora, "dados": pontos}
                    return pontos
            else:
                logger.warning(
                    "Falha ao buscar histórico CoinGecko para %s: HTTP %s",
                    m_id,
                    resp.status_code,
                )
    except Exception as exc:
        logger.error("Erro ao consultar histórico CoinGecko para %s: %s", m_id, exc)

    if cache_item:
        return cache_item["dados"]
    return []
