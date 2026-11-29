from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from pymysql.err import IntegrityError

from backend.auth import (
    criar_token_acesso,
    garantir_acesso_usuario,
    gerar_hash_senha,
    obter_usuario_atual,
    verificar_senha,
)
from backend.database import get_db_cursor
from backend.schemas import AuthResponse, UsuarioCreate, UsuarioLogin, UsuarioResponse

router = APIRouter(prefix="/usuarios", tags=["1. Usuários e Autenticação"])


@router.post(
    "",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar novo usuário e retornar token JWT",
)
def cadastrar_usuario(payload: UsuarioCreate):
    senha_hash = gerar_hash_senha(payload.senha)
    try:
        with get_db_cursor(commit=True) as cursor:
            cursor.execute(
                """
                INSERT INTO usuarios (nome, email, senha_hash, telefone_whatsapp, telegram_chat_id)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    payload.nome.strip(),
                    payload.email.lower().strip(),
                    senha_hash,
                    payload.telefone_whatsapp.strip() if payload.telefone_whatsapp else None,
                    payload.telegram_chat_id.strip() if payload.telegram_chat_id else None,
                ),
            )
            novo_id = cursor.lastrowid

            # Já cria uma Carteira Principal (real) padrão para facilitar o uso inicial
            cursor.execute(
                """
                INSERT INTO carteiras (usuario_id, nome, tipo, saldo_inicial)
                VALUES (%s, 'Carteira Principal', 'real', 0.00)
                """,
                (novo_id,),
            )

            cursor.execute(
                "SELECT id, nome, email, telefone_whatsapp, telegram_chat_id, criado_em FROM usuarios WHERE id = %s",
                (novo_id,),
            )
            usuario = cursor.fetchone()
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe um usuário cadastrado com este e-mail.",
        )

    token = criar_token_acesso(usuario["id"], usuario["email"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": usuario,
    }


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Autenticar usuário com e-mail e senha obrigatória (retorna JWT)",
)
def login_usuario(payload: UsuarioLogin):
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, nome, email, senha_hash, telefone_whatsapp, telegram_chat_id, criado_em
            FROM usuarios
            WHERE email = %s
            """,
            (payload.email.lower().strip(),),
        )
        usuario = cursor.fetchone()
        if not usuario or not verificar_senha(payload.senha, usuario["senha_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="E-mail ou senha incorretos.",
            )

    dados_usuario = {
        "id": usuario["id"],
        "nome": usuario["nome"],
        "email": usuario["email"],
        "telefone_whatsapp": usuario["telefone_whatsapp"],
        "telegram_chat_id": usuario.get("telegram_chat_id"),
        "criado_em": usuario["criado_em"],
    }
    token = criar_token_acesso(usuario["id"], usuario["email"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": dados_usuario,
    }


@router.get(
    "/me",
    response_model=UsuarioResponse,
    summary="Obter dados do usuário autenticado pelo token JWT",
)
def obter_perfil_atual(usuario_atual: dict = Depends(obter_usuario_atual)):
    return usuario_atual


@router.get(
    "",
    response_model=List[UsuarioResponse],
    summary="Listar perfil do usuário autenticado",
)
def listar_usuarios(usuario_atual: dict = Depends(obter_usuario_atual)):
    return [usuario_atual]


@router.get(
    "/{usuario_id}",
    response_model=UsuarioResponse,
    summary="Buscar usuário por ID (apenas o próprio usuário autenticado)",
)
def obter_usuario(usuario_id: int, usuario_atual: dict = Depends(obter_usuario_atual)):
    garantir_acesso_usuario(usuario_id, usuario_atual)
    return usuario_atual
