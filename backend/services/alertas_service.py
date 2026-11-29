import logging
import os
from datetime import date, datetime, timedelta
from typing import Dict, Any, List, Optional
import httpx

from backend.database import get_db_cursor
from backend.services.coingecko import buscar_precos_coingecko, normalizar_moeda_id
from backend.services.portfolio import calcular_resumo_carteira

logger = logging.getLogger("criptfolio.alertas")


def formatar_moeda_brl(valor: float) -> str:
    sinal = "-" if valor < 0 else ""
    v = abs(valor)
    texto = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sinal}R$ {texto}"


def _registrar_historico_envio_banco(
    usuario_id: int,
    canal: str,
    destino: Optional[str],
    enviado: bool,
    mensagem: str,
    sid: Optional[str] = None,
    erro: Optional[str] = None,
    observacao: Optional[str] = None,
) -> Dict[str, Any]:
    """Persiste o histórico de envios de alertas na tabela historico_envios_alertas."""
    agora_iso = datetime.now().isoformat()
    registro_id = None
    try:
        with get_db_cursor(commit=True) as cursor:
            cursor.execute(
                """
                INSERT INTO historico_envios_alertas (
                    usuario_id, canal, destino, enviado, sid, erro, observacao, mensagem
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    usuario_id,
                    canal,
                    destino,
                    enviado,
                    sid,
                    erro,
                    observacao,
                    mensagem,
                ),
            )
            registro_id = cursor.lastrowid
    except Exception as exc:
        logger.error("Erro ao gravar histórico de envio no banco: %s", exc)

    return {
        "id": registro_id,
        "usuario_id": usuario_id,
        "enviado": enviado,
        "canal": canal,
        "destino": destino or "sem_destino_configurado",
        "sid": sid,
        "erro": erro,
        "observacao": observacao,
        "horario": agora_iso,
        "mensagem": mensagem,
    }


def listar_historico_envios_usuario(usuario_id: Optional[int] = None, limite: int = 50) -> List[Dict[str, Any]]:
    """Consulta o histórico de envios persistido no banco de dados."""
    with get_db_cursor() as cursor:
        if usuario_id is not None:
            cursor.execute(
                """
                SELECT id, usuario_id, canal, destino, enviado, sid, erro, observacao, mensagem, criado_em
                FROM historico_envios_alertas
                WHERE usuario_id = %s
                ORDER BY id DESC
                LIMIT %s
                """,
                (usuario_id, limite),
            )
        else:
            cursor.execute(
                """
                SELECT id, usuario_id, canal, destino, enviado, sid, erro, observacao, mensagem, criado_em
                FROM historico_envios_alertas
                ORDER BY id DESC
                LIMIT %s
                """,
                (limite,),
            )
        rows = cursor.fetchall()

    return [
        {
            "id": r["id"],
            "usuario_id": r["usuario_id"],
            "canal": r["canal"],
            "destino": r["destino"],
            "enviado": bool(r["enviado"]),
            "sid": r["sid"],
            "erro": r["erro"],
            "observacao": r["observacao"],
            "horario": r["criado_em"].isoformat() if hasattr(r["criado_em"], "isoformat") else str(r["criado_em"]),
            "mensagem": r["mensagem"],
        }
        for r in rows
    ]


def _buscar_patrimonio_7_dias_atras(carteiras_ids: List[int]) -> Optional[Dict[str, Any]]:
    """
    Busca em historico_patrimonio o snapshot de 7 dias atrás (ou o registro anterior mais próximo)
    para comparar o patrimônio de hoje com o da semana anterior.
    """
    if not carteiras_ids:
        return None

    data_alvo = date.today() - timedelta(days=7)
    patrimonio_7d = 0.0
    encontrou_algum = False
    data_referencia: Optional[str] = None

    with get_db_cursor() as cursor:
        for cid in carteiras_ids:
            # Tenta o snapshot mais recente em ou antes de (hoje - 7 dias)
            cursor.execute(
                """
                SELECT data_registro, valor_patrimonio
                FROM historico_patrimonio
                WHERE carteira_id = %s AND data_registro <= %s
                ORDER BY data_registro DESC
                LIMIT 1
                """,
                (cid, data_alvo),
            )
            row = cursor.fetchone()
            if not row:
                # Se a carteira foi criada há menos de 7 dias, busca o snapshot mais antigo anterior a hoje
                cursor.execute(
                    """
                    SELECT data_registro, valor_patrimonio
                    FROM historico_patrimonio
                    WHERE carteira_id = %s AND data_registro < %s
                    ORDER BY data_registro ASC
                    LIMIT 1
                    """,
                    (cid, date.today()),
                )
                row = cursor.fetchone()

            if row:
                encontrou_algum = True
                patrimonio_7d += float(row["valor_patrimonio"])
                if not data_referencia:
                    data_referencia = str(row["data_registro"])

    if not encontrou_algum:
        return None

    return {
        "data_referencia": data_referencia,
        "patrimonio_7d_atras_brl": round(patrimonio_7d, 2),
    }


def montar_relatorio_semanal_usuario(usuario_id: int) -> Dict[str, Any]:
    """
    Monta o relatório semanal do usuário contendo:
    - Patrimônio atual em cripto (usando patrimonio_cripto_brl para não inflar com caixa simulado)
    - Desempenho da semana: variação do patrimônio hoje vs snapshot de 7 dias atrás em historico_patrimonio
    - Resultado acumulado desde o início (lucro não realizado + lucro realizado)
    - Variação nos últimos 7 dias e preço atual de cada moeda acompanhada (tratando indisponibilidade)
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, email, telefone_whatsapp, telegram_chat_id FROM usuarios WHERE id = %s",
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

    carteiras_reais = [c for c in carteiras if c["tipo"] == "real"]
    alvos = carteiras_reais if carteiras_reais else carteiras
    alvos_ids = [c["id"] for c in alvos]

    patrimonio_cripto = 0.0
    total_investido = 0.0
    lucro_total_brl = 0.0
    possui_contingencia = False

    for c in alvos:
        resumo = calcular_resumo_carteira(c["id"])
        fin = resumo["resumo_financeiro"]
        patrimonio_cripto += float(fin["patrimonio_cripto_brl"])
        total_investido += float(fin["total_investido_brl"])
        lucro_total_brl += float(fin["lucro_prejuizo_total_brl"])
        if fin.get("possui_dados_contingencia") or fin.get("possui_preco_indisponivel"):
            possui_contingencia = True

    lucro_total_pct = (
        ((lucro_total_brl / total_investido) * 100.0) if total_investido > 0 else 0.0
    )

    # Compara o patrimônio de hoje com o snapshot de 7 dias atrás em historico_patrimonio
    snap_7d = _buscar_patrimonio_7_dias_atras(alvos_ids)
    if snap_7d is not None:
        pat_7d = snap_7d["patrimonio_7d_atras_brl"]
        variacao_semana_brl = round(patrimonio_cripto - pat_7d, 2)
        variacao_semana_pct = (
            round(((patrimonio_cripto - pat_7d) / pat_7d) * 100.0, 2)
            if pat_7d > 0
            else 0.0
        )
        icone_sem = "📈" if variacao_semana_brl >= 0 else "📉"
        sinal_sem = "+" if variacao_semana_brl >= 0 else ""
        linha_semana = (
            f"• Desempenho na Semana (vs {snap_7d['data_referencia']}): "
            f"{icone_sem} *{formatar_moeda_brl(variacao_semana_brl)} ({sinal_sem}{variacao_semana_pct:.2f}%)*"
        )
    else:
        variacao_semana_brl = None
        variacao_semana_pct = None
        linha_semana = (
            "• Desempenho na Semana: _Sem snapshot de 7 dias atrás para comparação ainda_"
        )

    ids_moedas = [normalizar_moeda_id(m["moeda_id"]) for m in moedas_acomp]
    precos_map = buscar_precos_coingecko(ids_moedas) if ids_moedas else {}

    linhas_moedas = []
    detalhes_moedas = []
    for m in moedas_acomp:
        m_id = normalizar_moeda_id(m["moeda_id"])
        info = precos_map.get(m_id, {})
        simbolo = (m["simbolo"] or info.get("simbolo") or m_id[:3]).upper()
        preco_indisp = bool(info.get("preco_indisponivel")) or (info.get("preco_atual_brl") is None)
        contingencia_moeda = bool(info.get("contingencia"))

        if preco_indisp:
            possui_contingencia = True
            linhas_moedas.append(f"⚠️ *{simbolo}*: Preço indisponível no momento")
            detalhes_moedas.append(
                {
                    "moeda_id": m_id,
                    "simbolo": simbolo,
                    "preco_atual_brl": None,
                    "variacao_24h_pct": None,
                    "variacao_7d_pct": None,
                    "preco_indisponivel": True,
                    "contingencia": True,
                }
            )
        else:
            preco_brl = float(info["preco_atual_brl"])
            var_7d = info.get("variacao_7d_pct")
            var_24h = info.get("variacao_24h_pct")
            tag_cont = " [contingência]" if contingencia_moeda else ""
            if var_7d is not None:
                v7 = float(var_7d)
                icone_var = "🟢" if v7 >= 0 else "🔴"
                sinal_7d = "+" if v7 >= 0 else ""
                trecho_7d = f"({sinal_7d}{v7:.2f}% em 7d)"
            else:
                icone_var = "⚪"
                trecho_7d = "(var. 7d indisponível)"

            linhas_moedas.append(
                f"{icone_var} *{simbolo}*: {formatar_moeda_brl(preco_brl)} {trecho_7d}{tag_cont}"
            )
            detalhes_moedas.append(
                {
                    "moeda_id": m_id,
                    "simbolo": simbolo,
                    "preco_atual_brl": round(preco_brl, 2),
                    "variacao_24h_pct": round(float(var_24h), 2) if var_24h is not None else None,
                    "variacao_7d_pct": round(float(var_7d), 2) if var_7d is not None else None,
                    "preco_indisponivel": False,
                    "contingencia": contingencia_moeda,
                }
            )

    bloco_moedas = (
        "\n".join(linhas_moedas)
        if linhas_moedas
        else "_Nenhuma moeda acompanhada cadastrada._"
    )

    icone_lucro = "📈" if lucro_total_brl >= 0 else "📉"
    sinal_lucro = "+" if lucro_total_brl >= 0 else ""
    aviso_contingencia = (
        "\n⚠️ _Aviso: Alguns preços estão temporariamente indisponíveis ou em cache de contingência._\n"
        if possui_contingencia
        else ""
    )

    mensagem_texto = (
        f"📊 *Resumo Semanal Criptfolio*\n"
        f"Olá, *{usuario['nome']}*! Aqui está o desempenho da sua semana:\n\n"
        f"💼 *Sua Carteira (Cripto):*\n"
        f"• Patrimônio em Cripto Hoje: *{formatar_moeda_brl(patrimonio_cripto)}*\n"
        f"{linha_semana}\n"
        f"• Total Investido Ativo: {formatar_moeda_brl(total_investido)}\n"
        f"• Resultado Acumulado Total: {icone_lucro} *{formatar_moeda_brl(lucro_total_brl)} ({sinal_lucro}{lucro_total_pct:.2f}%)*\n"
        f"{aviso_contingencia}\n"
        f"🪙 *Moedas Acompanhadas (Últimos 7 dias):*\n"
        f"{bloco_moedas}\n\n"
        f"_Enviado automaticamente pelo seu Criptfolio._"
    )

    return {
        "usuario_id": usuario["id"],
        "nome": usuario["nome"],
        "telefone_whatsapp": usuario["telefone_whatsapp"],
        "telegram_chat_id": usuario.get("telegram_chat_id"),
        "gerado_em": datetime.now().isoformat(),
        "resumo_carteira": {
            "patrimonio_cripto_brl": round(patrimonio_cripto, 2),
            "patrimonio_total_brl": round(patrimonio_cripto, 2),
            "total_investido_brl": round(total_investido, 2),
            "lucro_prejuizo_brl": round(lucro_total_brl, 2),
            "lucro_prejuizo_pct": round(lucro_total_pct, 2),
            "patrimonio_7d_atras_brl": snap_7d["patrimonio_7d_atras_brl"] if snap_7d else None,
            "data_referencia_7d": snap_7d["data_referencia"] if snap_7d else None,
            "variacao_semanal_brl": variacao_semana_brl,
            "variacao_semanal_pct": variacao_semana_pct,
        },
        "moedas_acompanhadas": detalhes_moedas,
        "mensagem_formatada": mensagem_texto,
    }


def despachar_mensagem_externa(
    usuario_id: int,
    telefone_destino: Optional[str],
    mensagem: str,
    chat_id_telegram: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Tenta enviar a mensagem via:
    1. Twilio WhatsApp Sandbox (se TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN e telefone_destino estiverem preenchidos)
    2. Plano B: Bot do Telegram (somente se o próprio usuário tiver telegram_chat_id cadastrado,
       nunca usando um chat_id global compartilhado entre usuários diferentes)
    3. Caso não haja credenciais/telefone ou o envio externo falhe, retorna enviado=False e registra no banco.
    """
    twilio_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    twilio_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    twilio_from = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886").strip()

    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_chat_usuario = (chat_id_telegram or "").strip()

    erro_twilio: Optional[str] = None
    erro_telegram: Optional[str] = None

    # 1. Tentativa via Twilio WhatsApp
    if twilio_sid and twilio_token and telefone_destino:
        try:
            from twilio.rest import Client

            numero_limpo = "".join(
                ch for ch in telefone_destino if ch.isdigit() or ch == "+"
            )
            if not numero_limpo.startswith("+"):
                numero_limpo = f"+{numero_limpo}"
            destino_wa = f"whatsapp:{numero_limpo}"

            client = Client(twilio_sid, twilio_token)
            msg = client.messages.create(body=mensagem, from_=twilio_from, to=destino_wa)
            return _registrar_historico_envio_banco(
                usuario_id=usuario_id,
                canal="twilio_whatsapp",
                destino=destino_wa,
                enviado=True,
                sid=msg.sid,
                mensagem=mensagem,
            )
        except Exception as exc:
            erro_twilio = str(exc)
            logger.error("Falha ao enviar WhatsApp via Twilio para usuário %s: %s", usuario_id, erro_twilio)

    # 2. Plano B: Bot do Telegram (apenas para o chat_id individual do usuário)
    if telegram_token and telegram_chat_usuario:
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    f"https://api.telegram.org/bot{telegram_token}/sendMessage",
                    json={
                        "chat_id": telegram_chat_usuario,
                        "text": mensagem,
                        "parse_mode": "Markdown",
                    },
                )
                if resp.status_code == 200:
                    return _registrar_historico_envio_banco(
                        usuario_id=usuario_id,
                        canal="telegram_bot",
                        destino=telegram_chat_usuario,
                        enviado=True,
                        mensagem=mensagem,
                    )
                erro_telegram = f"HTTP {resp.status_code}: {resp.text}"
        except Exception as exc:
            erro_telegram = str(exc)
            logger.error("Falha ao enviar Telegram para usuário %s: %s", usuario_id, erro_telegram)

    # 3. Não enviado (sem telefone/chat_id do usuário, sem credenciais ou falha nas APIs externas)
    motivos = []
    if not telefone_destino and not telegram_chat_usuario:
        motivos.append("Usuário não possui telefone WhatsApp nem telegram_chat_id cadastrado.")
    else:
        if telefone_destino and not (twilio_sid and twilio_token):
            motivos.append("Credenciais do Twilio (TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN) não configuradas no .env.")
        if erro_twilio:
            motivos.append(f"Erro Twilio: {erro_twilio}")
        if telegram_chat_usuario and not telegram_token:
            motivos.append("TELEGRAM_BOT_TOKEN não configurado no .env.")
        if erro_telegram:
            motivos.append(f"Erro Telegram: {erro_telegram}")

    observacao = " | ".join(motivos) if motivos else "Envio externo não realizado."
    return _registrar_historico_envio_banco(
        usuario_id=usuario_id,
        canal="nao_enviado",
        destino=telefone_destino or telegram_chat_usuario or "sem_numero_cadastrado",
        enviado=False,
        erro=erro_twilio or erro_telegram,
        observacao=observacao,
        mensagem=mensagem,
    )


def executar_disparo_semanal_todos_usuarios() -> List[Dict[str, Any]]:
    """Job executado pelo APScheduler uma vez por semana (ou sob demanda)."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM usuarios ORDER BY id ASC")
        usuarios = cursor.fetchall()

    resultados = []
    for u in usuarios:
        try:
            relatorio = montar_relatorio_semanal_usuario(u["id"])
            envio = despachar_mensagem_externa(
                usuario_id=u["id"],
                telefone_destino=relatorio["telefone_whatsapp"],
                mensagem=relatorio["mensagem_formatada"],
                chat_id_telegram=relatorio.get("telegram_chat_id"),
            )
            resultados.append(
                {
                    "usuario_id": u["id"],
                    "nome": relatorio["nome"],
                    "resultado_envio": envio,
                }
            )
        except Exception as exc:
            logger.error("Erro no disparo semanal do usuário %s: %s", u["id"], exc)
            resultados.append({"usuario_id": u["id"], "erro": str(exc)})
    return resultados
