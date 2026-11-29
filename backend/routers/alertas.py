from typing import List
from fastapi import APIRouter, HTTPException, status
from pymysql.err import IntegrityError

from backend.database import get_db_cursor
from backend.schemas import MoedaAcompanhadaCreate, AtualizarTelefoneRequest
from backend.services.coingecko import buscar_precos_coingecko, normalizar_moeda_id
from backend.services.alertas_service import (
    HISTORICO_ENVIOS_ALERTAS,
    despachar_mensagem_externa,
    executar_disparo_semanal_todos_usuarios,
    montar_relatorio_semanal_usuario,
)

router = APIRouter(prefix="/alertas", tags=["9. Moedas Acompanhadas e Avisos WhatsApp"])


@router.get(
    "/moedas/usuario/{usuario_id}",
    summary="Listar moedas acompanhadas pelo usuário com preço e variação de 7 dias",
)
def listar_moedas_acompanhadas(usuario_id: int):
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, telefone_whatsapp FROM usuarios WHERE id = %s",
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
        lista.append(
            {
                "id": r["id"],
                "usuario_id": r["usuario_id"],
                "moeda_id": m_id,
                "simbolo": (r["simbolo"] or info.get("simbolo") or m_id[:3]).upper(),
                "nome": info.get("nome", m_id.capitalize()),
                "notificar_whatsapp": bool(r["notificar_whatsapp"]),
                "preco_atual_brl": round(float(info.get("preco_atual_brl", 0.0)), 2),
                "variacao_24h_pct": round(float(info.get("variacao_24h_pct", 0.0)), 2),
                "variacao_7d_pct": round(float(info.get("variacao_7d_pct", 0.0)), 2),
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
def adicionar_moeda_acompanhada(payload: MoedaAcompanhadaCreate):
    m_id = normalizar_moeda_id(payload.moeda_id)
    simbolo = payload.simbolo.upper().strip()

    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT id FROM usuarios WHERE id = %s", (payload.usuario_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário não encontrado.",
            )

        try:
            cursor.execute(
                """
                INSERT INTO moedas_acompanhadas (usuario_id, moeda_id, simbolo, notificar_whatsapp)
                VALUES (%s, %s, %s, %s)
                """,
                (payload.usuario_id, m_id, simbolo, payload.notificar_whatsapp),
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
def remover_moeda_acompanhada(acompanhamento_id: int):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT id FROM moedas_acompanhadas WHERE id = %s", (acompanhamento_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Registro de moeda acompanhada não encontrado.",
            )
        cursor.execute("DELETE FROM moedas_acompanhadas WHERE id = %s", (acompanhamento_id,))
        return {"ok": True, "mensagem": "Moeda removida do acompanhamento com sucesso."}


@router.put(
    "/usuario/{usuario_id}/telefone",
    summary="Atualizar número de WhatsApp do usuário para receber relatórios",
)
def atualizar_telefone_whatsapp(usuario_id: int, payload: AtualizarTelefoneRequest):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT id FROM usuarios WHERE id = %s", (usuario_id,))
        if not cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usuário não encontrado.",
            )
        cursor.execute(
            "UPDATE usuarios SET telefone_whatsapp = %s WHERE id = %s",
            (payload.telefone_whatsapp.strip(), usuario_id),
        )
        return {
            "ok": True,
            "usuario_id": usuario_id,
            "telefone_whatsapp": payload.telefone_whatsapp.strip(),
        }


@router.get(
    "/relatorio-semanal/{usuario_id}",
    summary="Visualizar prévia do relatório semanal do usuário (variação 7d + lucro da carteira)",
)
def visualizar_relatorio_semanal(usuario_id: int):
    try:
        return montar_relatorio_semanal_usuario(usuario_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/enviar-teste/{usuario_id}",
    summary="Enviar mensagem de teste imediata para o WhatsApp/Telegram do usuário",
)
def enviar_mensagem_teste(usuario_id: int):
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, telefone_whatsapp FROM usuarios WHERE id = %s",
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
        telefone_destino=usuario["telefone_whatsapp"],
        mensagem=msg_teste,
    )
    return {
        "ok": True,
        "tipo": "mensagem_teste",
        "usuario": usuario,
        "envio": resultado,
    }


@router.post(
    "/disparar-relatorio/{usuario_id}",
    summary="Forçar execução imediata do envio do relatório semanal completo para um usuário",
)
def forcar_envio_relatorio_usuario(usuario_id: int):
    try:
        relatorio = montar_relatorio_semanal_usuario(usuario_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

    envio = despachar_mensagem_externa(
        telefone_destino=relatorio["telefone_whatsapp"],
        mensagem=relatorio["mensagem_formatada"],
    )
    return {
        "ok": True,
        "tipo": "relatorio_semanal_imediato",
        "relatorio": relatorio,
        "envio": envio,
    }


@router.post(
    "/disparar-todos",
    summary="Forçar execução imediata do job semanal do APScheduler para todos os usuários",
)
def forcar_disparo_semanal_todos():
    resultados = executar_disparo_semanal_todos_usuarios()
    return {
        "ok": True,
        "quantidade_usuarios_processados": len(resultados),
        "resultados": resultados,
    }


@router.get(
    "/historico-envios",
    summary="Listar histórico de mensagens e relatórios enviados na sessão atual",
)
def listar_historico_envios():
    return {
        "total_envios": len(HISTORICO_ENVIOS_ALERTAS),
        "envios": list(reversed(HISTORICO_ENVIOS_ALERTAS)),
    }
