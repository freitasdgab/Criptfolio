-- ========================================================
-- Script de Criação do Banco de Dados: Criptfolio
-- Sistema Gerenciador: MySQL / MariaDB (XAMPP)
-- ========================================================

-- 1. Criação do Banco de Dados
CREATE DATABASE IF NOT EXISTS criptfolio
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;

USE criptfolio;

-- 2. Tabela: usuarios
CREATE TABLE IF NOT EXISTS usuarios (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    senha_hash VARCHAR(255) NOT NULL,
    telefone_whatsapp VARCHAR(20),
    telegram_chat_id VARCHAR(64),
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Tabela: carteiras
-- tipo: 'real' ou 'simulada'
CREATE TABLE IF NOT EXISTS carteiras (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NOT NULL,
    nome VARCHAR(100) NOT NULL,
    tipo ENUM('real', 'simulada') DEFAULT 'real',
    saldo_inicial DECIMAL(18, 2) DEFAULT 0.00,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_carteiras_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);

-- 4. Tabela: transacoes
-- tipo: 'compra' ou 'venda'
-- preco_unitario: DECIMAL(24, 10) para suportar moedas de baixo valor unitário (SHIB, PEPE, BONK, etc.)
CREATE TABLE IF NOT EXISTS transacoes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    carteira_id INT NOT NULL,
    moeda_id VARCHAR(50) NOT NULL,          -- ex: 'bitcoin', 'ethereum', 'solana' (id normalizado da CoinGecko)
    simbolo VARCHAR(10) NOT NULL,           -- ex: 'BTC', 'ETH', 'SOL'
    tipo ENUM('compra', 'venda') NOT NULL,
    quantidade DECIMAL(18, 8) NOT NULL,
    preco_unitario DECIMAL(24, 10) NOT NULL, -- em BRL (suporta até 10 casas decimais)
    taxa DECIMAL(18, 2) DEFAULT 0.00,
    data_transacao DATETIME DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_transacoes_carteira FOREIGN KEY (carteira_id) REFERENCES carteiras(id) ON DELETE CASCADE
);

-- Migração caso a tabela já exista com DECIMAL(18,2)
ALTER TABLE transacoes MODIFY preco_unitario DECIMAL(24,10) NOT NULL;

-- 5. Tabela: moedas_acompanhadas (para alertas de WhatsApp / monitoramento)
CREATE TABLE IF NOT EXISTS moedas_acompanhadas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NOT NULL,
    moeda_id VARCHAR(50) NOT NULL,       -- ex: 'bitcoin'
    simbolo VARCHAR(10) NOT NULL,        -- ex: 'BTC'
    notificar_whatsapp BOOLEAN DEFAULT TRUE,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_moedas_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
    UNIQUE KEY uk_usuario_moeda (usuario_id, moeda_id)
);

-- 6. Tabela: metas (metas de investimento)
CREATE TABLE IF NOT EXISTS metas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NOT NULL,
    titulo VARCHAR(100) NOT NULL,
    valor_alvo DECIMAL(18, 2) NOT NULL,
    prazo DATE,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_metas_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);

-- 7. Tabela: historico_patrimonio (registro diário do valor da carteira para gráfico de linha e comparativo semanal)
CREATE TABLE IF NOT EXISTS historico_patrimonio (
    id INT AUTO_INCREMENT PRIMARY KEY,
    carteira_id INT NOT NULL,
    data_registro DATE NOT NULL,
    valor_patrimonio DECIMAL(18, 2) NOT NULL,
    total_investido DECIMAL(18, 2) NOT NULL DEFAULT 0.00,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_historico_carteira FOREIGN KEY (carteira_id) REFERENCES carteiras(id) ON DELETE CASCADE,
    UNIQUE KEY uk_carteira_data (carteira_id, data_registro)
);

-- 8. Tabela: historico_envios_alertas (persistência no banco dos envios de alertas semanais e testes)
CREATE TABLE IF NOT EXISTS historico_envios_alertas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NOT NULL,
    canal VARCHAR(50) NOT NULL,
    destino VARCHAR(100),
    enviado BOOLEAN NOT NULL DEFAULT FALSE,
    sid VARCHAR(100),
    erro TEXT,
    observacao TEXT,
    mensagem TEXT NOT NULL,
    criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_historico_envios_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);

-- ========================================================
-- EXEMPLOS DE CONSULTAS (SELECT, JOIN e GROUP BY)
-- ========================================================

-- Consulta com JOIN e GROUP BY: Total acumulado e preço médio ponderado por moeda
SELECT 
    t.moeda_id,
    t.simbolo,
    SUM(CASE WHEN t.tipo = 'compra' THEN t.quantidade ELSE -t.quantidade END) AS quantidade_total,
    SUM(CASE WHEN t.tipo = 'compra' THEN t.quantidade * t.preco_unitario ELSE 0 END) / 
    NULLIF(SUM(CASE WHEN t.tipo = 'compra' THEN t.quantidade ELSE 0 END), 0) AS preco_medio_compra,
    SUM(CASE WHEN t.tipo = 'compra' THEN (t.quantidade * t.preco_unitario) + t.taxa ELSE 0 END) AS total_investido_com_taxas
FROM transacoes t
JOIN carteiras c ON t.carteira_id = c.id
GROUP BY t.moeda_id, t.simbolo;
