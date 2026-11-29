from fastapi import APIRouter, Depends, HTTPException, status
from pymysql.err import IntegrityError

from backend.auth import garantir_acesso_usuario, obter_usuario_atual
from backend.database import get_db_cursor
from backend.schemas import MoedaAcompanhadaCreate, AtualizarTelefoneRequest
from backend.services.coingecko import buscar_precos_coingecko, normalizar_moeda_id
from backend.services.alertas_service import (
    despachar_mensagem_externa,
    executar_disparo_semanal_todos_usuarios,
    listar_historico_envios_usuario,
    montar_relatorio_semanal_usuario,
)

router = APIRouter(prefix="/alertas", tags=["9. Moedas Acompanhadas e Avisos WhatsApp"])


@router.get(
    "/moedas/usuario/{usuario_id}",
    summary="Listar moedas acompanhadas pelo usuário com preço e variação de 7 dias",
)
def listar_moedas_acompanhadas(
    usuario_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, telefone_whatsapp, telegram_chat_id FROM usuarios WHERE id = %s",
            (usuario_id,),
        )
        usuario = cursor.fetchone()
        if not usuario:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário não encontrado.",
            )

        cursor.execute(
            """
            SELECT id, usuario_id, moeda_id, simbolo, notificar_whatsapp, criado_em
            FROM moedas_acompanhadas
            WHERE usuario_id = %s
            ORDER BY id ASC
            """,
            (usuario_id,),
        )
        rows = cursor.fetchall()

    ids_moedas = [normalizar_moeda_id(r["moeda_id"]) for r in rows]
    precos = buscar_precos_coingecko(ids_moedas) if ids_moedas else {}

    lista = []
    for r in rows:
        m_id = normalizar_moeda_id(r["moeda_id"])
        info = precos.get(m_id, {})
        preco_raw = info.get("preco_atual_brl")
        var_24h = info.get("variacao_24h_pct")
        var_7d = info.get("variacao_7d_pct")
        lista.append(
            {
                "id": r["id"],
                "usuario_id": r["usuario_id"],
                "moeda_id": m_id,
                "simbolo": (r["simbolo"] or info.get("simbolo") or m_id[:3]).upper(),
                "nome": info.get("nome", m_id.capitalize()),
                "notificar_whatsapp": bool(r["notificar_whatsapp"]),
                "preco_atual_brl": round(float(preco_raw), 2) if preco_raw is not None else None,
                "variacao_24h_pct": round(float(var_24h), 2) if var_24h is not None else None,
                "variacao_7d_pct": round(float(var_7d), 2) if var_7d is not None else None,
                "preco_indisponivel": bool(info.get("preco_indisponivel")) or (preco_raw is None),
                "contingencia": bool(info.get("contingencia")),
                "aviso": info.get("aviso"),
                "criado_em": r["criado_em"],
            }
        )

    return {
        "usuario": usuario,
        "quantidade": len(lista),
        "moedas_acompanhadas": lista,
    }


@router.post(
    "/moedas",
    status_code=status.HTTP_201_CREATED,
    summary="Adicionar moeda para acompanhamento semanal no WhatsApp",
)
def adicionar_moeda_acompanhada(
    payload: MoedaAcompanhadaCreate,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    usuario_id = payload.usuario_id or usuario_atual["id"]
    garantir_acesso_usuario(usuario_id, usuario_atual)

    m_id = normalizar_moeda_id(payload.moeda_id)
    simbolo = payload.simbolo.upper().strip()

    with get_db_cursor(commit=True) as cursor:
        try:
            cursor.execute(
                """
                INSERT INTO moedas_acompanhadas (usuario_id, moeda_id, simbolo, notificar_whatsapp)
                VALUES (%s, %s, %s, %s)
                """,
                (usuario_id, m_id, simbolo, payload.notificar_whatsapp),
            )
            novo_id = cursor.lastrowid
        except IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A moeda '{simbolo}' ({m_id}) já está na lista de acompanhamento deste usuário.",
            )

        cursor.execute("SELECT * FROM moedas_acompanhadas WHERE id = %s", (novo_id,))
        row = cursor.fetchone()
        row["notificar_whatsapp"] = bool(row["notificar_whatsapp"])
        return row


@router.delete(
    "/moedas/{acompanhamento_id}",
    summary="Remover moeda da lista de acompanhamento",
)
def remover_moeda_acompanhada(
    acompanhamento_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute(
            "SELECT id, usuario_id FROM moedas_acompanhadas WHERE id = %s",
            (acompanhamento_id,),
        )
        registro = cursor.fetchone()
        if not registro:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Registro de moeda acompanhada não encontrado.",
            )
        garantir_acesso_usuario(registro["usuario_id"], usuario_atual)

        cursor.execute("DELETE FROM moedas_acompanhadas WHERE id = %s", (acompanhamento_id,))
        return {"ok": True, "mensagem": "Moeda removida do acompanhamento com sucesso."}


@router.put(
    "/usuario/{usuario_id}/telefone",
    summary="Atualizar número de WhatsApp e/ou Telegram Chat ID do usuário para receber relatórios",
)
def atualizar_telefone_whatsapp(
    usuario_id: int,
    payload: AtualizarTelefoneRequest,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)

    telefone = payload.telefone_whatsapp.strip() if payload.telefone_whatsapp else None
    telegram_id = payload.telegram_chat_id.strip() if payload.telegram_chat_id else None

    with get_db_cursor(commit=True) as cursor:
        if payload.telegram_chat_id is not None:
            cursor.execute(
                "UPDATE usuarios SET telefone_whatsapp = %s, telegram_chat_id = %s WHERE id = %s",
                (telefone, telegram_id, usuario_id),
            )
        else:
            cursor.execute(
                "UPDATE usuarios SET telefone_whatsapp = %s WHERE id = %s",
                (telefone, usuario_id),
            )
        return {
            "ok": True,
            "usuario_id": usuario_id,
            "telefone_whatsapp": telefone,
            "telegram_chat_id": telegram_id,
        }


@router.get(
    "/relatorio-semanal/{usuario_id}",
    summary="Visualizar prévia do relatório semanal do usuário (variação 7d + desempenho semanal da carteira)",
)
def visualizar_relatorio_semanal(
    usuario_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)
    try:
        return montar_relatorio_semanal_usuario(usuario_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/enviar-teste/{usuario_id}",
    summary="Enviar mensagem de teste imediata para o WhatsApp/Telegram do usuário",
)
def enviar_mensagem_teste(
    usuario_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, telefone_whatsapp, telegram_chat_id FROM usuarios WHERE id = %s",
            (usuario_id,),
        )
        usuario = cursor.fetchone()
        if not usuario:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário não encontrado.",
            )

    msg_teste = (
        f"✅ *Teste de Conexão Criptfolio*\n"
        f"Olá, *{usuario['nome']}*! Seus alertas semanais de criptomoedas estão configurados e ativos."
    )
    resultado = despachar_mensagem_externa(
        usuario_id=usuario["id"],
        telefone_destino=usuario["telefone_whatsapp"],
        mensagem=msg_teste,
        chat_id_telegram=usuario.get("telegram_chat_id"),
    )
    return {
        "ok": resultado["enviado"],
        "tipo": "mensagem_teste",
        "usuario": usuario,
        "envio": resultado,
    }


@router.post(
    "/disparar-relatorio/{usuario_id}",
    summary="Forçar execução imediata do envio do relatório semanal completo para o usuário autenticado",
)
def forcar_envio_relatorio_usuario(
    usuario_id: int,
    usuario_atual: dict = Depends(obter_usuario_atual),
):
    garantir_acesso_usuario(usuario_id, usuario_atual)
    try:
        relatorio = montar_relatorio_semanal_usuario(usuario_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

    envio = despachar_mensagem_externa(
        usuario_id=usuario_id,
        telefone_destino=relatorio["telefone_whatsapp"],
        mensagem=relatorio["mensagem_formatada"],
        chat_id_telegram=relatorio.get("telegram_chat_id"),
    )
    return {
        "ok": envio["enviado"],
        "tipo": "relatorio_semanal_imediato",
        "relatorio": relatorio,
        "envio": envio,
    }


@router.post(
    "/disparar-todos",
    summary="Forçar execução imediata do job semanal para o usuário autenticado",
)
def forcar_disparo_semanal_todos(usuario_atual: dict = Depends(obter_usuario_atual)):
    relatorio = montar_relatorio_semanal_usuario(usuario_atual["id"])
    envio = despachar_mensagem_externa(
        usuario_id=usuario_atual["id"],
        telefone_destino=relatorio["telefone_whatsapp"],
        mensagem=relatorio["mensagem_formatada"],
        chat_id_telegram=relatorio.get("telegram_chat_id"),
    )
    return {
        "ok": envio["enviado"],
        "quantidade_usuarios_processados": 1,
        "resultados": [
            {
                "usuario_id": usuario_atual["id"],
                "nome": relatorio["nome"],
                "resultado_envio": envio,
            }
        ],
    }


@router.get(
    "/historico-envios",
    summary="Listar histórico de mensagens e relatórios enviados do usuário autenticado (persistido no banco)",
)
def listar_historico_envios(usuario_atual: dict = Depends(obter_usuario_atual)):
    envios = listar_historico_envios_usuario(usuario_id=usuario_atual["id"])
    return {
        "total_envios": len(envios),
        "envios": envios,
    }
