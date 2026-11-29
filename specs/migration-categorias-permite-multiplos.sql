-- ============================================
-- Migração: Coluna `permite_multiplos` em `categorias`
-- Compatível com Supabase / PostgreSQL (idempotente)
-- ============================================

BEGIN;

ALTER TABLE categorias
    ADD COLUMN IF NOT EXISTS permite_multiplos INTEGER DEFAULT 0;

-- Marca automaticamente Cartão e Outros em 2026 e 2027
UPDATE categorias
SET permite_multiplos = 1
WHERE ano IN (2026, 2027)
  AND (is_cartao = 1 OR LOWER(TRIM(nome)) = 'outros');

COMMIT;
