-- ============================================
-- Migração: Tabela de Auditoria (audit_logs) + Triggers Genéricas
-- Compatível com Supabase / PostgreSQL
-- Seguro para reexecutar (idempotente)
-- ============================================

-- Tabela central de logs (SEM FK para `anos`: excluir um ano preserva o histórico)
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

COMMENT ON TABLE audit_logs IS 'Trilha completa de auditoria (triggers SQL antes/depois + eventos HTTP/leituras)';

-- ============================================
-- RLS (Row Level Security) — Trilha imutável (append-only)
-- Permite leitura (drawer/API) e inserção (middleware HTTP);
-- bloqueia UPDATE e DELETE via API pública para preservar integridade dos logs.
-- ============================================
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

-- ============================================
-- Função genérica de trigger (DRY: 1 função para todas as tabelas)
-- SECURITY DEFINER garante que triggers nunca falhem por RLS ao gravar em audit_logs.
-- Parâmetros TG_ARGV: (pk_col, ano_col, mes_col)
-- ============================================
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
    -- Ignora chaves internas de versionamento na tabela config
    IF TG_TABLE_NAME = 'config' AND v_reg_id IN ('schema_version', 'audit_triggers_version') THEN
        RETURN COALESCE(NEW, OLD);
    END IF;

    -- Ignora UPDATE sem alteração efetiva de dados (exceto timestamp)
    IF TG_OP = 'UPDATE' AND (v_old - 'data_alteracao') = (v_new - 'data_alteracao') THEN
        RETURN NEW;
    END IF;

    INSERT INTO audit_logs (
        origem, operacao, tabela, registro_id, ano, mes, acao,
        correlation_id, resumo, dados_antes, dados_depois
    ) VALUES (
        'trigger',
        v_op,
        TG_TABLE_NAME,
        v_reg_id,
        v_ano,
        v_mes,
        v_acao,
        v_corr,
        TG_OP || ' em ' || TG_TABLE_NAME || COALESCE(' #' || v_reg_id, ''),
        CASE WHEN v_old IS NOT NULL THEN v_old::TEXT ELSE NULL END,
        CASE WHEN v_new IS NOT NULL THEN v_new::TEXT ELSE NULL END
    );

    RETURN COALESCE(NEW, OLD);
END;
$$;

-- ============================================
-- Anexação DRY dos triggers em todas as tabelas do sistema
-- ============================================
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
