from datetime import datetime, date
from decimal import Decimal
from typing import Optional, Literal
from pydantic import BaseModel, EmailStr, Field, model_validator


# ==========================================
# 1. SCHEMAS DE USUÁRIOS E AUTENTICAÇÃO
# ==========================================
class UsuarioCreate(BaseModel):
    nome: str = Field(..., min_length=2, max_length=100, examples=["Gabriel Silva"])
    email: EmailStr = Field(..., examples=["gabriel@criptfolio.com"])
    senha: str = Field(..., min_length=4, max_length=100, examples=["123456"])
    telefone_whatsapp: Optional[str] = Field(None, max_length=20, examples=["5511999999999"])
    telegram_chat_id: Optional[str] = Field(None, max_length=64, examples=["123456789"])


class UsuarioLogin(BaseModel):
    email: EmailStr = Field(..., examples=["gabriel@criptfolio.com"])
    senha: str = Field(..., min_length=1, max_length=100, examples=["123456"])


class UsuarioResponse(BaseModel):
    id: int
    nome: str
    email: str
    telefone_whatsapp: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    criado_em: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioResponse


# ==========================================
# 2. SCHEMAS DE CARTEIRAS
# ==========================================
class CarteiraCreate(BaseModel):
    usuario_id: Optional[int] = Field(None, gt=0, examples=[1])
    nome: str = Field(..., min_length=2, max_length=100, examples=["Carteira Hodl"])
    tipo: Literal["real", "simulada"] = Field("real", examples=["real"])
    saldo_inicial: Decimal = Field(Decimal("0.00"), ge=0, examples=[0.00])


class CarteiraResponse(BaseModel):
    id: int
    usuario_id: int
    nome: str
    tipo: Literal["real", "simulada"]
    saldo_inicial: float
    criado_em: datetime


# ==========================================
# 3. SCHEMAS DE TRANSAÇÕES
# ==========================================
class TransacaoCreate(BaseModel):
    carteira_id: int = Field(..., gt=0, examples=[1])
    moeda_id: str = Field(..., min_length=2, max_length=50, examples=["bitcoin"])
    simbolo: str = Field(..., min_length=1, max_length=10, examples=["BTC"])
    tipo: Literal["compra", "venda"] = Field(..., examples=["compra"])
    quantidade: Optional[Decimal] = Field(
        None,
        gt=0,
        description="Quantidade de criptomoeda negociada. Opcional se 'valor_investido_brl' for informado.",
        examples=[0.01],
    )
    valor_investido_brl: Optional[Decimal] = Field(
        None,
        gt=0,
        description="Valor financeiro em R$ (sem contar a taxa) usado na compra/venda. Se informado sem 'quantidade', a quantidade é calculada automaticamente pela cotação/preço unitário.",
        examples=[3600.00],
    )
    preco_unitario: Optional[Decimal] = Field(
        None,
        gt=0,
        description="Preço unitário da moeda em R$. Se omitido, o sistema busca a cotação atual da moeda ou calcula a partir de valor_investido_brl / quantidade.",
        examples=[360000.00],
    )
    taxa: Decimal = Field(Decimal("0.00"), ge=0, examples=[10.00])
    data_transacao: Optional[datetime] = Field(
        None,
        description="Data/hora da transação (opcional; se omitida, usa a data/hora atual). Permite registrar compras e vendas passadas.",
        examples=["2026-10-15T14:30:00"],
    )

    @model_validator(mode="after")
    def validar_quantidade_ou_valor(self) -> "TransacaoCreate":
        if self.quantidade is None and self.valor_investido_brl is None:
            raise ValueError(
                "Informe a 'quantidade' da criptomoeda ou o 'valor_investido_brl' (valor em R$)."
            )
        return self


class TransacaoResponse(BaseModel):
    id: int
    carteira_id: int
    moeda_id: str
    simbolo: str
    tipo: Literal["compra", "venda"]
    quantidade: float
    preco_unitario: float
    taxa: float
    valor_total: float
    data_transacao: datetime


# ==========================================
# 4. SCHEMAS DE METAS DE INVESTIMENTO
# ==========================================
class MetaCreate(BaseModel):
    usuario_id: Optional[int] = Field(None, gt=0, examples=[1])
    titulo: str = Field(..., min_length=2, max_length=100, examples=["Rumo aos R$ 100k"])
    valor_alvo: Decimal = Field(..., gt=0, examples=[100000.00])
    prazo: Optional[date] = Field(None, examples=["2027-12-31"])


class MetaResponse(BaseModel):
    id: int
    usuario_id: int
    titulo: str
    valor_alvo: float
    patrimonio_atual: float
    percentual_progresso: float
    valor_faltante: float
    meses_restantes: Optional[int] = None
    aporte_mensal_necessario: Optional[float] = None
    concluida: bool
    prazo: Optional[date] = None
    criado_em: datetime


# ==========================================
# 5. SCHEMAS DO SIMULADOR DE APORTES MENSAIS
# ==========================================
class SimuladorAportesRequest(BaseModel):
    valor_inicial: Decimal = Field(Decimal("0.00"), ge=0, examples=[1000.00])
    aporte_mensal: Decimal = Field(..., gt=0, examples=[500.00])
    meses: int = Field(..., ge=1, le=600, examples=[24])
    rentabilidade_mensal_pct: Decimal = Field(Decimal("1.5"), gt=-100, le=100, examples=[1.5])
    taxa_pessimista_pct: Optional[Decimal] = Field(None, gt=-100, le=100, examples=[0.5])
    taxa_otimista_pct: Optional[Decimal] = Field(None, gt=-100, le=100, examples=[3.5])


class SimuladorMetaRequest(BaseModel):
    valor_alvo: Decimal = Field(..., gt=0, examples=[100000.00])
    patrimonio_atual: Decimal = Field(Decimal("0.00"), ge=0, examples=[15000.00])
    meses: int = Field(..., ge=1, le=600, examples=[24])
    rentabilidade_mensal_pct: Decimal = Field(Decimal("1.5"), gt=-100, le=100, examples=[1.5])


class SimuladorDcaHistoricoRequest(BaseModel):
    moeda_id: str = Field("bitcoin", min_length=2, max_length=50, examples=["bitcoin"])
    aporte_mensal: Decimal = Field(Decimal("100.00"), gt=0, examples=[100.00])
    meses: int = Field(12, ge=1, le=12, examples=[12])


# ==========================================
# 6. SCHEMAS DE MOEDAS ACOMPANHADAS E ALERTAS WHATSAPP
# ==========================================
class MoedaAcompanhadaCreate(BaseModel):
    usuario_id: Optional[int] = Field(None, gt=0, examples=[1])
    moeda_id: str = Field(..., min_length=2, max_length=50, examples=["bitcoin"])
    simbolo: str = Field(..., min_length=1, max_length=10, examples=["BTC"])
    notificar_whatsapp: bool = Field(True, examples=[True])


class AtualizarTelefoneRequest(BaseModel):
    telefone_whatsapp: Optional[str] = Field(None, max_length=20, examples=["5511999999999"])
    telegram_chat_id: Optional[str] = Field(None, max_length=64, examples=["123456789"])
