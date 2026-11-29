-- ============================================
-- Schema PostgreSQL para Supabase
-- Migração de SQLite → PostgreSQL
-- Inclui tabela `anos` + FKs ON DELETE CASCADE
-- ============================================

-- Ativar extensões necessárias
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================
-- Tabela: config
-- Armazena configurações chave-valor (ex: schema_version)
-- ============================================
CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

-- Inserir versão inicial do schema
INSERT INTO config (chave, valor) 
VALUES ('schema_version', '1')
ON CONFLICT (chave) DO NOTHING;

-- Inserir dia de início do mês fiscal (padrão: 25)
INSERT INTO config (chave, valor) 
VALUES ('dia_inicio_mes_fiscal', '25')
ON CONFLICT (chave) DO NOTHING;

-- ============================================
-- Tabela: anos (fonte da verdade para listagem de anos)
-- ============================================
CREATE TABLE IF NOT EXISTS anos (
    ano INTEGER PRIMARY KEY
);

-- ============================================
-- Tabela: categorias
-- Categorias de despesas por ano
-- ============================================
CREATE TABLE IF NOT EXISTS categorias (
    id SERIAL PRIMARY KEY,
    nome TEXT NOT NULL,
    ordem INTEGER DEFAULT 0,
    inclui_fixas INTEGER DEFAULT 0,
    conta_vinculada_id INTEGER DEFAULT NULL,
    tooltip TEXT,
    ano INTEGER NOT NULL,
    is_cartao INTEGER DEFAULT 0,
    permite_multiplos INTEGER DEFAULT 0,
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_categorias_ano ON categorias(ano);
CREATE INDEX IF NOT EXISTS idx_categorias_ordem ON categorias(ordem);

-- ============================================
-- Tabela: despesas
-- Lançamentos de despesas
-- ============================================
CREATE TABLE IF NOT EXISTS despesas (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    categoria TEXT NOT NULL,
    valor NUMERIC(10,2) NOT NULL,
    nota TEXT DEFAULT '',
    data_alteracao TIMESTAMP DEFAULT NOW(),
    ignorar_total BOOLEAN DEFAULT FALSE,
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_despesas_ano_mes ON despesas(ano, mes);
CREATE INDEX IF NOT EXISTS idx_despesas_categoria ON despesas(categoria);

-- ============================================
-- Tabela: receitas
-- Lançamentos de receitas
-- ============================================
CREATE TABLE IF NOT EXISTS receitas (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    descricao TEXT NOT NULL,
    valor NUMERIC(10,2) NOT NULL,
    nota TEXT DEFAULT '',
    data_alteracao TIMESTAMP DEFAULT NOW(),
    status INTEGER DEFAULT 0,
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_receitas_ano_mes ON receitas(ano, mes);

-- ============================================
-- Tabela: despesas_fixas_cartao
-- Despesas fixas recorrentes
-- ============================================
CREATE TABLE IF NOT EXISTS despesas_fixas_cartao (
    id SERIAL PRIMARY KEY,
    descricao TEXT NOT NULL,
    valor NUMERIC(10,2) NOT NULL,
    dia INTEGER DEFAULT 1,
    ativa INTEGER DEFAULT 1,
    cat_id INTEGER,
    ano INTEGER NOT NULL,
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_fixas_ano ON despesas_fixas_cartao(ano);
CREATE INDEX IF NOT EXISTS idx_fixas_cat_id ON despesas_fixas_cartao(cat_id);

-- ============================================
-- Tabela: fixas_excecoes
-- Exceções de fixas por mês (não deletar fixa, apenas ocultar)
-- ============================================
CREATE TABLE IF NOT EXISTS fixas_excecoes (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    cat_id INTEGER NOT NULL,
    UNIQUE(ano, mes, cat_id),
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_fixas_excecoes_ano_mes ON fixas_excecoes(ano, mes);

-- ============================================
-- Tabela: fixas_aplicadas_manual
-- Fixas marcadas como aplicadas manualmente (antes do dia esperado)
-- ============================================
CREATE TABLE IF NOT EXISTS fixas_aplicadas_manual (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    fixa_id INTEGER NOT NULL,
    data_aplicacao TIMESTAMP DEFAULT NOW(),
    UNIQUE(ano, mes, fixa_id),
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_fixas_aplicadas_ano_mes ON fixas_aplicadas_manual(ano, mes);
CREATE INDEX IF NOT EXISTS idx_fixas_aplicadas_fixa_id ON fixas_aplicadas_manual(fixa_id);

-- ============================================
-- Tabela: pagamento_status
-- Status de pagamento por célula (ano × mes × categoria)
-- ============================================
CREATE TABLE IF NOT EXISTS pagamento_status (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    categoria TEXT NOT NULL,
    status INTEGER DEFAULT 0,
    UNIQUE(ano, mes, categoria),
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_pagamento_status_ano_mes ON pagamento_status(ano, mes);

-- ============================================
-- Tabela: rendimentos_realizados
-- Status mensal realizado da visão de rendimentos
-- ============================================
CREATE TABLE IF NOT EXISTS rendimentos_realizados (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    status INTEGER DEFAULT 0,
    data_alteracao TIMESTAMP DEFAULT NOW(),
    UNIQUE(ano, mes),
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_rendimentos_realizados_ano_mes ON rendimentos_realizados(ano, mes);

-- ============================================
-- Tabela: metas
-- Metas financeiras
-- ano_meta/ano_criacao sao INFORMATIVOS (sem FK para `anos`): a meta
-- existe por si propria e aparece nos anos criados entre ano_criacao
-- e ano_meta (e em todos os anos a partir de ano_criacao quando
-- ano_meta e nulo).
-- ============================================
CREATE TABLE IF NOT EXISTS metas (
    id SERIAL PRIMARY KEY,
    descricao TEXT NOT NULL,
    valor NUMERIC(10,2) NOT NULL,
    ano_meta INTEGER,
    concluida INTEGER DEFAULT 0,
    ano_criacao INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_metas_ano_meta ON metas(ano_meta);

-- ============================================
-- Tabela: contas_correntes
-- Contas bancárias
-- ============================================
CREATE TABLE IF NOT EXISTS contas_correntes (
    id SERIAL PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE,
    ordem INTEGER DEFAULT 0,
    saldo_inicial NUMERIC(10,2) DEFAULT 0
);

-- ============================================
-- Tabela: depositos_conta
-- Depósitos e saques em contas correntes
-- ============================================
CREATE TABLE IF NOT EXISTS depositos_conta (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    conta_id INTEGER NOT NULL,
    valor NUMERIC(10,2) NOT NULL DEFAULT 0,
    nota TEXT DEFAULT '',
    despesa_id INTEGER DEFAULT NULL,
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE,
    FOREIGN KEY (conta_id) REFERENCES contas_correntes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_depositos_ano_mes ON depositos_conta(ano, mes);
CREATE INDEX IF NOT EXISTS idx_depositos_conta_id ON depositos_conta(conta_id);

-- ============================================
-- Tabela: movimentacoes_mensais
-- Movimentações mensais consolidadas
-- ============================================
CREATE TABLE IF NOT EXISTS movimentacoes_mensais (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    conta_id INTEGER NOT NULL,
    valor NUMERIC(10,2) NOT NULL DEFAULT 0,
    nota TEXT DEFAULT '',
    tipo TEXT DEFAULT '',
    rendimento_lancamento_id INTEGER DEFAULT NULL,
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE,
    FOREIGN KEY (conta_id) REFERENCES contas_correntes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_movimentacoes_ano_mes_conta ON movimentacoes_mensais(ano, mes, conta_id);

-- ============================================
-- Tabela: rendimentos_locais
-- Locais de investimento/rendimento por ano
-- ============================================
CREATE TABLE IF NOT EXISTS rendimentos_locais (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    nome TEXT NOT NULL,
    ordem INTEGER DEFAULT 0,
    projecao_taxa NUMERIC(5,2) DEFAULT NULL,
    conta_vinculada_id INTEGER DEFAULT NULL,
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE,
    FOREIGN KEY (conta_vinculada_id) REFERENCES contas_correntes(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_rendimentos_locais_ano ON rendimentos_locais(ano);

-- ============================================
-- Tabela: rendimentos_lancamentos
-- Aportes, rendimentos e saques por local
-- ============================================
CREATE TABLE IF NOT EXISTS rendimentos_lancamentos (
    id SERIAL PRIMARY KEY,
    ano INTEGER NOT NULL,
    mes INTEGER NOT NULL,
    local_id INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    valor NUMERIC(10,2) NOT NULL DEFAULT 0,
    nota TEXT DEFAULT '',
    ignorar_reflexo BOOLEAN DEFAULT FALSE,
    data_alteracao TIMESTAMP DEFAULT NOW(),
    FOREIGN KEY (ano) REFERENCES anos(ano) ON DELETE CASCADE,
    FOREIGN KEY (local_id) REFERENCES rendimentos_locais(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_rendimentos_lancamentos_ano_mes ON rendimentos_lancamentos(ano, mes);
CREATE INDEX IF NOT EXISTS idx_rendimentos_lancamentos_local_id ON rendimentos_lancamentos(local_id);

-- ============================================
-- Tabela: audit_logs
-- Trilha completa de auditoria (SEM FK para `anos` para preservar histórico)
-- ============================================
CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    criado_em TIMESTAMP DEFAULT NOW(),
    origem TEXT NOT NULL DEFAULT 'http',
    operacao TEXT NOT NULL,
    tabela TEXT NOT NULL DEFAULT '',
    registro_id TEXT DEFAULT NULL,
    ano INTEGER DEFAULT NULL,
    mes INTEGER DEFAULT NULL,
    acao TEXT NOT NULL DEFAULT '',
    metodo_http TEXT DEFAULT NULL,
    rota TEXT DEFAULT NULL,
    status_http INTEGER DEFAULT NULL,
    correlation_id TEXT DEFAULT NULL,
    resumo TEXT DEFAULT '',
    dados_antes TEXT DEFAULT NULL,
    dados_depois TEXT DEFAULT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_criado_em ON audit_logs(criado_em DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_tabela_op ON audit_logs(tabela, operacao);
CREATE INDEX IF NOT EXISTS idx_audit_logs_ano_mes ON audit_logs(ano, mes);
CREATE INDEX IF NOT EXISTS idx_audit_logs_correlation ON audit_logs(correlation_id);

-- ============================================
-- Políticas RLS (Row Level Security)
-- Desabilitadas por padrão (app usa service_role key)
-- ============================================
-- ALTER TABLE categorias ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE despesas ENABLE ROW LEVEL SECURITY;
-- ... (adicionar conforme necessidade futura)

-- ============================================
-- Comentários nas tabelas (documentação)
-- ============================================
COMMENT ON TABLE anos IS 'Fonte da verdade para anos — DELETE CASCADE para todas as tabelas filhas';
COMMENT ON TABLE categorias IS 'Categorias de despesas por ano';
COMMENT ON TABLE despesas IS 'Lançamentos de despesas';
COMMENT ON TABLE receitas IS 'Lançamentos de receitas';
COMMENT ON TABLE despesas_fixas_cartao IS 'Despesas fixas recorrentes';
COMMENT ON TABLE fixas_excecoes IS 'Exceções de fixas por mês (ocultar sem deletar)';
COMMENT ON TABLE pagamento_status IS 'Status de pagamento por célula (ano × mes × categoria)';
COMMENT ON TABLE rendimentos_realizados IS 'Status mensal de realizado da visão de rendimentos, baseado no calendário real';
COMMENT ON TABLE metas IS 'Metas financeiras';
COMMENT ON TABLE contas_correntes IS 'Contas bancárias';
COMMENT ON TABLE depositos_conta IS 'Depósitos e saques em contas correntes';
COMMENT ON TABLE movimentacoes_mensais IS 'Movimentações mensais consolidadas';
COMMENT ON TABLE rendimentos_locais IS 'Locais de investimento/rendimento por ano';
COMMENT ON TABLE rendimentos_lancamentos IS 'Aportes, rendimentos e saques por local';

-- ============================================
-- Funções auxiliares (opcional)
-- ============================================

-- Função para obter próximo ano disponível
CREATE OR REPLACE FUNCTION proximo_ano_disponivel()
RETURNS INTEGER AS $$
BEGIN
    RETURN COALESCE((SELECT MAX(ano) FROM anos), EXTRACT(YEAR FROM NOW())::INTEGER);
END;
$$ LANGUAGE plpgsql;

-- ============================================
-- Triggers (opcional - para auditoria futura)
-- ============================================

-- Trigger para atualizar data_alteracao automaticamente
CREATE OR REPLACE FUNCTION atualizar_data_alteracao()
RETURNS TRIGGER AS $$
BEGIN
    NEW.data_alteracao = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Aplicar trigger em despesas
CREATE TRIGGER trigger_despesas_data_alteracao
BEFORE UPDATE ON despesas
FOR EACH ROW
EXECUTE FUNCTION atualizar_data_alteracao();

-- Aplicar trigger em receitas
CREATE TRIGGER trigger_receitas_data_alteracao
BEFORE UPDATE ON receitas
FOR EACH ROW
EXECUTE FUNCTION atualizar_data_alteracao();

-- Aplicar trigger em rendimentos_lancamentos
CREATE TRIGGER trigger_rendimentos_data_alteracao
BEFORE UPDATE ON rendimentos_lancamentos
FOR EACH ROW
EXECUTE FUNCTION atualizar_data_alteracao();

-- ============================================
-- Auditoria Automática (1 função genérica DRY para todas as tabelas)
-- ============================================
COMMENT ON TABLE audit_logs IS 'Trilha completa de auditoria (triggers SQL antes/depois + eventos HTTP/leituras)';

ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "audit_logs_select_policy" ON audit_logs;
CREATE POLICY "audit_logs_select_policy"
    ON audit_logs
    FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS "audit_logs_insert_policy" ON audit_logs;
CREATE POLICY "audit_logs_insert_policy"
    ON audit_logs
    FOR INSERT
    TO anon, authenticated
    WITH CHECK (true);

CREATE OR REPLACE FUNCTION fn_audit_log()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_op TEXT := TG_OP;
    v_old JSONB := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) ELSE NULL END;
    v_new JSONB := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) ELSE NULL END;
    v_ref JSONB := COALESCE(v_new, v_old);
    v_pk_col TEXT := TG_ARGV[0];
    v_ano_col TEXT := NULLIF(TG_ARGV[1], '');
    v_mes_col TEXT := NULLIF(TG_ARGV[2], '');
    v_reg_id TEXT := v_ref ->> v_pk_col;
    v_ano INTEGER := CASE WHEN v_ano_col IS NOT NULL THEN NULLIF(v_ref ->> v_ano_col, '')::INTEGER ELSE NULL END;
    v_mes INTEGER := CASE WHEN v_mes_col IS NOT NULL THEN NULLIF(v_ref ->> v_mes_col, '')::INTEGER ELSE NULL END;
    v_corr TEXT := NULLIF(current_setting('app.audit_correlation_id', true), '');
    v_acao TEXT := COALESCE(
        NULLIF(current_setting('app.audit_acao', true), ''),
        'trigger.' || TG_TABLE_NAME || '.' || TG_OP
    );
BEGIN
    IF TG_TABLE_NAME = 'config' AND v_reg_id IN ('schema_version', 'audit_triggers_version') THEN
        RETURN COALESCE(NEW, OLD);
    END IF;
    IF TG_OP = 'UPDATE' AND (v_old - 'data_alteracao') = (v_new - 'data_alteracao') THEN
        RETURN NEW;
    END IF;

    INSERT INTO audit_logs (
        origem, operacao, tabela, registro_id, ano, mes, acao,
        correlation_id, resumo, dados_antes, dados_depois
    ) VALUES (
        'trigger', v_op, TG_TABLE_NAME, v_reg_id, v_ano, v_mes, v_acao,
        v_corr,
        TG_OP || ' em ' || TG_TABLE_NAME || COALESCE(' #' || v_reg_id, ''),
        CASE WHEN v_old IS NOT NULL THEN v_old::TEXT ELSE NULL END,
        CASE WHEN v_new IS NOT NULL THEN v_new::TEXT ELSE NULL END
    );

    RETURN COALESCE(NEW, OLD);
END;
$$;

DO $$
DECLARE
    tbl RECORD;
    trg_name TEXT;
BEGIN
    FOR tbl IN
        SELECT * FROM (VALUES
            ('anos', 'ano', 'ano', ''),
            ('config', 'chave', '', ''),
            ('contas_correntes', 'id', '', ''),
            ('categorias', 'id', 'ano', ''),
            ('despesas', 'id', 'ano', 'mes'),
            ('receitas', 'id', 'ano', 'mes'),
            ('despesas_fixas_cartao', 'id', 'ano', ''),
            ('fixas_excecoes', 'id', 'ano', 'mes'),
            ('fixas_aplicadas_manual', 'id', 'ano', 'mes'),
            ('pagamento_status', 'id', 'ano', 'mes'),
            ('rendimentos_realizados', 'id', 'ano', 'mes'),
            ('metas', 'id', 'ano_criacao', ''),
            ('depositos_conta', 'id', 'ano', 'mes'),
            ('movimentacoes_mensais', 'id', 'ano', 'mes'),
            ('rendimentos_locais', 'id', 'ano', ''),
            ('rendimentos_lancamentos', 'id', 'ano', 'mes')
        ) AS t(nome, pk_col, ano_col, mes_col)
    LOOP
        trg_name := 'trg_audit_' || tbl.nome;
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I', trg_name, tbl.nome);
        EXECUTE format(
            'CREATE TRIGGER %I AFTER INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION fn_audit_log(%L, %L, %L)',
            trg_name, tbl.nome, tbl.pk_col, tbl.ano_col, tbl.mes_col
        );
    END LOOP;
END $$;

-- ============================================
-- Fim do Schema
-- ============================================
