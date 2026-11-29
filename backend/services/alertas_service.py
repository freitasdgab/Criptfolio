import os
from datetime import datetime
from typing import Dict, Any, List, Optional
import httpx

from backend.database import get_db_cursor
from backend.services.coingecko import buscar_precos_coingecko, normalizar_moeda_id
from backend.services.portfolio import calcular_resumo_carteira

# Histórico em memória dos últimos envios para auditoria e visualização no Front-end /docs
HISTORICO_ENVIOS_ALERTAS: List[Dict[str, Any]] = []


def formatar_moeda_brl(valor: float) -> str:
    sinal = "-" if valor < 0 else ""
    v = abs(valor)
    texto = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sinal}R$ {texto}"


def montar_relatorio_semanal_usuario(usuario_id: int) -> Dict[str, Any]:
    """
    Monta o relatório semanal do usuário contendo:
    - Variação nos últimos 7 dias e preço atual de cada moeda acompanhada
    - Patrimônio atual e lucro/prejuízo (R$ e %) da carteira do usuário
    - Texto formatado pronto para WhatsApp / Telegram
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, email, telefone_whatsapp FROM usuarios WHERE id = %s",
            (usuario_id,),
        )
        usuario = cursor.fetchone()
        if not usuario:
            raise ValueError(f"Usuário {usuario_id} não encontrado.")

        cursor.execute(
            """
            SELECT id, moeda_id, simbolo, notificar_whatsapp
            FROM moedas_acompanhadas
            WHERE usuario_id = %s AND notificar_whatsapp = TRUE
            ORDER BY id ASC
            """,
            (usuario_id,),
        )
        moedas_acomp = cursor.fetchall()

        cursor.execute(
            "SELECT id, tipo FROM carteiras WHERE usuario_id = %s ORDER BY id ASC",
            (usuario_id,),
        )
        carteiras = cursor.fetchall()

    # Calcula resumo consolidado das carteiras reais (ou todas se não houver real)
    carteiras_reais = [c for c in carteiras if c["tipo"] == "real"]
    alvos = carteiras_reais if carteiras_reais else carteiras

    patrimonio_total = 0.0
    total_investido = 0.0
    for c in alvos:
        resumo = calcular_resumo_carteira(c["id"])
        patrimonio_total += float(resumo["resumo_financeiro"]["patrimonio_total_brl"])
        total_investido += float(resumo["resumo_financeiro"]["total_investido_brl"])

    lucro_brl = patrimonio_total - total_investido
    lucro_pct = ((lucro_brl / total_investido) * 100.0) if total_investido > 0 else 0.0

    ids_moedas = [normalizar_moeda_id(m["moeda_id"]) for m in moedas_acomp]
    precos_map = buscar_precos_coingecko(ids_moedas) if ids_moedas else {}

    linhas_moedas = []
    detalhes_moedas = []
    for m in moedas_acomp:
        m_id = normalizar_moeda_id(m["moeda_id"])
        info = precos_map.get(m_id, {})
        simbolo = (m["simbolo"] or info.get("simbolo") or m_id[:3]).upper()
        preco_brl = float(info.get("preco_atual_brl", 0.0))
        var_7d = float(info.get("variacao_7d_pct", 0.0))
        var_24h = float(info.get("variacao_24h_pct", 0.0))
        icone_var = "🟢" if var_7d >= 0 else "🔴"
        sinal_7d = "+" if var_7d >= 0 else ""

        linhas_moedas.append(
            f"{icone_var} *{simbolo}*: {formatar_moeda_brl(preco_brl)} ({sinal_7d}{var_7d:.2f}% em 7d)"
        )
        detalhes_moedas.append(
            {
                "moeda_id": m_id,
                "simbolo": simbolo,
                "preco_atual_brl": round(preco_brl, 2),
                "variacao_24h_pct": round(var_24h, 2),
                "variacao_7d_pct": round(var_7d, 2),
            }
        )

    if not linhas_moedas:
        bloco_moedas = "_Nenhuma moeda acompanhada cadastrada._"
    else:
        bloco_moedas = "\n".join(linhas_moedas)

    icone_lucro = "📈" if lucro_brl >= 0 else "📉"
    sinal_lucro = "+" if lucro_brl >= 0 else ""

    mensagem_texto = (
        f"📊 *Resumo Semanal Criptfolio*\n"
        f"Olá, *{usuario['nome']}*! Aqui está o desempenho da sua semana:\n\n"
        f"💼 *Sua Carteira:*\n"
        f"• Patrimônio Atual: *{formatar_moeda_brl(patrimonio_total)}*\n"
        f"• Total Investido: {formatar_moeda_brl(total_investido)}\n"
        f"• Resultado: {icone_lucro} *{formatar_moeda_brl(lucro_brl)} ({sinal_lucro}{lucro_pct:.2f}%)*\n\n"
        f"🪙 *Moedas Acompanhadas (Últimos 7 dias):*\n"
        f"{bloco_moedas}\n\n"
        f"_Enviado automaticamente pelo seu Criptfolio._"
    )

    return {
        "usuario_id": usuario["id"],
        "nome": usuario["nome"],
        "telefone_whatsapp": usuario["telefone_whatsapp"],
        "gerado_em": datetime.now().isoformat(),
        "resumo_carteira": {
            "patrimonio_total_brl": round(patrimonio_total, 2),
            "total_investido_brl": round(total_investido, 2),
            "lucro_prejuizo_brl": round(lucro_brl, 2),
            "lucro_prejuizo_pct": round(lucro_pct, 2),
        },
        "moedas_acompanhadas": detalhes_moedas,
        "mensagem_formatada": mensagem_texto,
    }


def despachar_mensagem_externa(
    telefone_destino: Optional[str],
    mensagem: str,
    chat_id_telegram: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Tenta enviar a mensagem via:
    1. Twilio WhatsApp Sandbox (se TWILIO_ACCOUNT_SID e TWILIO_AUTH_TOKEN estiverem configurados no .env)
    2. Plano B: Bot do Telegram (se TELEGRAM_BOT_TOKEN estiver configurado no .env)
    3. Modo Simulação Local (Loga a mensagem com sucesso caso as chaves ainda não estejam preenchidas no .env)
    """
    twilio_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    twilio_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    twilio_from = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886").strip()

    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_chat = (chat_id_telegram or os.getenv("TELEGRAM_CHAT_ID", "")).strip()

    # 1. Tentativa via Twilio WhatsApp
    if twilio_sid and twilio_token and telefone_destino:
        try:
            from twilio.rest import Client

            numero_limpo = "".join(ch for ch in telefone_destino if ch.isdigit() or ch == "+")
            if not numero_limpo.startswith("+"):
                numero_limpo = f"+{numero_limpo}"
            destino_wa = f"whatsapp:{numero_limpo}"

            client = Client(twilio_sid, twilio_token)
            msg = client.messages.create(body=mensagem, from_=twilio_from, to=destino_wa)
            registro = {
                "enviado": True,
                "canal": "twilio_whatsapp",
                "destino": destino_wa,
                "sid": msg.sid,
                "horario": datetime.now().isoformat(),
                "mensagem": mensagem,
            }
            HISTORICO_ENVIOS_ALERTAS.append(registro)
            return registro
        except Exception as e:
            # Se o WhatsApp travar ou der erro, cai para o Plano B (Telegram) ou simulação
            erro_twilio = str(e)
    else:
        erro_twilio = None

    # 2. Plano B: Bot do Telegram
    if telegram_token and telegram_chat:
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    f"https://api.telegram.org/bot{telegram_token}/sendMessage",
                    json={"chat_id": telegram_chat, "text": mensagem, "parse_mode": "Markdown"},
                )
                if resp.status_code == 200:
                    registro = {
                        "enviado": True,
                        "canal": "telegram_bot_plano_b",
                        "destino": telegram_chat,
                        "horario": datetime.now().isoformat(),
                        "mensagem": mensagem,
                    }
                    HISTORICO_ENVIOS_ALERTAS.append(registro)
                    return registro
        except Exception:
            pass

    # 3. Modo Sandbox / Simulação Local (permite testar tudo 100% mesmo antes de colocar chaves pagas/Twilio)
    registro = {
        "enviado": True,
        "canal": "simulacao_local_sandbox",
        "destino": telefone_destino or "sem_numero_cadastrado",
        "observacao": (
            "Mensagem gerada e registrada localmente. Para envio real no celular, "
            "preencha TWILIO_ACCOUNT_SID/TWILIO_AUTH_TOKEN (WhatsApp) ou TELEGRAM_BOT_TOKEN no arquivo .env."
        ),
        "erro_twilio_anterior": erro_twilio,
        "horario": datetime.now().isoformat(),
        "mensagem": mensagem,
    }
    HISTORICO_ENVIOS_ALERTAS.append(registro)
    return registro


def executar_disparo_semanal_todos_usuarios() -> List[Dict[str, Any]]:
    """Job executado pelo APScheduler uma vez por semana (ou sob demanda via rota de execução imediata)."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM usuarios ORDER BY id ASC")
        usuarios = cursor.fetchall()

    resultados = []
    for u in usuarios:
        try:
            relatorio = montar_relatorio_semanal_usuario(u["id"])
            envio = despachar_mensagem_externa(
                telefone_destino=relatorio["telefone_whatsapp"],
                mensagem=relatorio["mensagem_formatada"],
            )
            resultados.append(
                {
                    "usuario_id": u["id"],
                    "nome": relatorio["nome"],
                    "resultado_envio": envio,
                }
            )
        except Exception as e:
            resultados.append({"usuario_id": u["id"], "erro": str(e)})
    return resultados
