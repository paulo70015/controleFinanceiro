-- ============================================
-- Migração: Coluna `ignorar_reflexo` em `rendimentos_lancamentos`
-- Compatível com Supabase / PostgreSQL (idempotente)
-- ============================================

ALTER TABLE rendimentos_lancamentos
    ADD COLUMN IF NOT EXISTS ignorar_reflexo BOOLEAN DEFAULT FALSE;
