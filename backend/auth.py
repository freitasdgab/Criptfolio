import os
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from passlib.context import CryptContext

from backend.database import get_db_cursor

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security_bearer = HTTPBearer(auto_error=False)

JWT_SECRET_KEY = os.getenv(
    "JWT_SECRET_KEY", "criptfolio_secret_key_jwt_local_dev_2026_segura"
)
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))


def gerar_hash_senha(senha: str) -> str:
    """Gera hash seguro da senha utilizando bcrypt (com salt automático)."""
    return pwd_context.hash(senha)


def verificar_senha(senha_plana: str, senha_hash: str) -> bool:
    """Verifica a senha plana contra o hash bcrypt armazenado no banco."""
    if not senha_plana or not senha_hash:
        return False
    try:
        return pwd_context.verify(senha_plana, senha_hash)
    except Exception:
        return False


def criar_token_acesso(usuario_id: int, email: str) -> str:
    """Gera um token JWT assinado contendo o ID do usuário e expiração."""
    agora = datetime.now(timezone.utc)
    expira = agora + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {
        "sub": str(usuario_id),
        "usuario_id": usuario_id,
        "email": email,
        "iat": int(agora.timestamp()),
        "exp": int(expira.timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decodificar_token_acesso(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão expirada. Faça login novamente.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticação inválido.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def obter_usuario_atual(
    credenciais: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
) -> Dict[str, Any]:
    """Dependência FastAPI que exige um token Bearer JWT válido e retorna o usuário autenticado."""
    if not credenciais or not credenciais.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticação obrigatória. Envie o cabeçalho Authorization: Bearer <token>.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    dados_token = decodificar_token_acesso(credenciais.credentials)
    usuario_id = int(dados_token.get("usuario_id") or dados_token.get("sub") or 0)

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, nome, email, telefone_whatsapp, telegram_chat_id, criado_em FROM usuarios WHERE id = %s",
            (usuario_id,),
        )
        usuario = cursor.fetchone()
        if not usuario:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Usuário do token não encontrado.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return usuario


def garantir_acesso_usuario(usuario_alvo_id: int, usuario_atual: Dict[str, Any]) -> None:
    """Garante que o usuário autenticado só possa acessar seus próprios recursos."""
    if int(usuario_atual["id"]) != int(usuario_alvo_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso negado: você não tem permissão para acessar dados de outro usuário.",
        )


def garantir_propriedade_carteira(carteira_id: int, usuario_atual: Dict[str, Any]) -> Dict[str, Any]:
    """Busca a carteira e verifica se ela pertence ao usuário autenticado."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM carteiras WHERE id = %s", (carteira_id,))
        carteira = cursor.fetchone()
        if not carteira:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Carteira não encontrada.",
            )
        if int(carteira["usuario_id"]) != int(usuario_atual["id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acesso negado: esta carteira pertence a outro usuário.",
            )
        return carteira
