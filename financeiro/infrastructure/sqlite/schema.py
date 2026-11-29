"""
Schema do banco SQLite — definição canónica com tabela `anos` e
FOREIGN KEY ... ON DELETE CASCADE em todas as tabelas filhas.

Para bancos legados (sem FKs para `anos`), a rotina `_upgrade_to_anos`
recria as tabelas filhas com as constraints.
"""

import logging

from financeiro.domain.auditoria.entities import (
    AUDIT_TRIGGERS_VERSION,
    CONFIG_CHAVES_INTERNAS,
    TABELAS_AUDITADAS,
)


def init_db(connection_factory):
    """
    Inicializa o banco de dados, ativando chaves estrangeiras,
    criando o schema base (idempotente) e aplicando upgrade se necessário.
    """
    conn = connection_factory()
    cur = conn.cursor()

    # 1. Forçar integridade referencial para permitir 'Cascade Controlado'
    cur.execute("PRAGMA foreign_keys = ON;")

    # 2. Garantir que a tabela config existe para versionamento
    cur.execute(
        """CREATE TABLE IF NOT EXISTS config(
        chave TEXT PRIMARY KEY,
        valor TEXT)"""
    )

    # 3. Schema base (idempotente — IF NOT EXISTS)
    _create_schema(cur)

    # 4. Verificar se banco legado precisa de upgrade (FKs para `anos`)
    if not _has_anos_fks(cur):
        logging.info("Banco legado detectado — aplicando upgrade para FKs `anos`...")
        _upgrade_to_anos(cur)
        logging.info("Upgrade para FKs `anos` concluído.")

    # 4b. Metas vivem independentes do ciclo de anos (ano_meta/ano_criacao
    #     são informativos). Remove FKs de `metas -> anos` em bancos antigos.
    _migrate_metas_sem_fk_ano(cur)

    # 5. Remover unique legada de movimentações para permitir múltiplos lançamentos por mês.
    _migrate_movimentacoes_multiplas(cur)

    # 5b. Adicionar coluna conta_vinculada_id em rendimentos_locais (idempotente).
    _migrate_rendimentos_locais_conta_vinculada(cur)

    # 5c. Adicionar coluna tipo em movimentacoes_mensais (idempotente).
    _migrate_movimentacoes_tipo(cur)

    # 5d. Coluna rendimento_lancamento_id em movimentacoes_mensais (idempotente).
    _migrate_movimentacoes_rendimento_lancamento(cur)

    # 5d-2. Coluna ignorar_reflexo em rendimentos_lancamentos (idempotente).
    _migrate_rendimentos_ignorar_reflexo(cur)

    # 5d-3. Coluna permite_multiplos em categorias (idempotente).
    _migrate_categorias_permite_multiplos(cur)

    # 5e. Índices para consultas frequentes (idempotente).
    _migrate_indexes(cur)

    # 6. Atualizar schema_version para a versão corrente (1 = schema unificado)
    _update_schema_version(cur, 1)

    # 7. Garantir triggers de auditoria em todas as tabelas (sempre ao final,
    #    após todas as migrações e recriações de tabelas)
    _ensure_audit_triggers(cur)

    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Schema canónico
# ---------------------------------------------------------------------------

def _create_schema(cur):
    """
    Cria todas as tabelas na sua forma definitiva.
    `IF NOT EXISTS` garante idempotência.
    """

    # --- Tabela raiz: anos (fonte da verdade) ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS anos(
        ano INTEGER PRIMARY KEY)"""
    )

    # --- categorias ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS categorias(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        ordem INTEGER DEFAULT 0,
        inclui_fixas INTEGER DEFAULT 0,
        conta_vinculada_id INTEGER DEFAULT NULL,
        tooltip TEXT,
        ano INTEGER NOT NULL,
        is_cartao INTEGER DEFAULT 0,
        permite_multiplos INTEGER DEFAULT 0,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE,
        FOREIGN KEY(conta_vinculada_id) REFERENCES contas_correntes(id) ON DELETE SET NULL)"""
    )

    # --- despesas ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS despesas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        categoria TEXT NOT NULL,
        valor REAL NOT NULL,
        nota TEXT DEFAULT '',
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        ignorar_total BOOLEAN DEFAULT 0,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- receitas ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS receitas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        descricao TEXT NOT NULL,
        valor REAL NOT NULL,
        nota TEXT DEFAULT '',
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        status INTEGER DEFAULT 0,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- despesas_fixas_cartao ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS despesas_fixas_cartao(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        descricao TEXT NOT NULL,
        valor REAL NOT NULL,
        dia INTEGER DEFAULT 1,
        ativa INTEGER DEFAULT 1,
        cat_id INTEGER,
        ano INTEGER NOT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- metas (ano_meta/ano_criacao sao informativos — sem FK para `anos`;
    # a meta existe por si propria e aparece nos anos criados ate o ano_meta) ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS metas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        descricao TEXT NOT NULL,
        valor REAL NOT NULL,
        ano_meta INTEGER,
        concluida INTEGER DEFAULT 0,
        ano_criacao INTEGER NOT NULL)"""
    )

    # --- contas_correntes (sem FK para anos — não tem coluna ano) ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS contas_correntes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL UNIQUE,
        ordem INTEGER DEFAULT 0,
        saldo_inicial REAL DEFAULT 0)"""
    )

    # --- depositos_conta ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS depositos_conta(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        conta_id INTEGER NOT NULL,
        valor REAL NOT NULL DEFAULT 0,
        nota TEXT DEFAULT '',
        despesa_id INTEGER DEFAULT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- movimentacoes_mensais ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS movimentacoes_mensais(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        conta_id INTEGER NOT NULL,
        valor REAL NOT NULL DEFAULT 0,
        nota TEXT DEFAULT '',
        tipo TEXT DEFAULT '',
        rendimento_lancamento_id INTEGER DEFAULT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_movimentacoes_ano_mes_conta ON movimentacoes_mensais(ano, mes, conta_id)"
    )

    # --- fixas_excecoes ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS fixas_excecoes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        cat_id INTEGER NOT NULL,
        UNIQUE(ano, mes, cat_id),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- pagamento_status ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS pagamento_status(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        categoria TEXT NOT NULL,
        status INTEGER DEFAULT 0,
        UNIQUE(ano, mes, categoria),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- rendimentos_realizados ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS rendimentos_realizados(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        status INTEGER DEFAULT 0,
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(ano, mes),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- rendimentos_locais ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS rendimentos_locais(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        nome TEXT NOT NULL,
        ordem INTEGER DEFAULT 0,
        projecao_taxa REAL DEFAULT NULL,
        conta_vinculada_id INTEGER DEFAULT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE,
        FOREIGN KEY(conta_vinculada_id) REFERENCES contas_correntes(id) ON DELETE SET NULL)"""
    )

    # --- rendimentos_lancamentos ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS rendimentos_lancamentos(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        local_id INTEGER NOT NULL,
        tipo TEXT NOT NULL,
        valor REAL NOT NULL DEFAULT 0,
        nota TEXT DEFAULT '',
        ignorar_reflexo BOOLEAN DEFAULT 0,
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE,
        FOREIGN KEY(local_id) REFERENCES rendimentos_locais(id) ON DELETE CASCADE)"""
    )

    # --- fixas_aplicadas_manual ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS fixas_aplicadas_manual(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        fixa_id INTEGER NOT NULL,
        UNIQUE(ano, mes, fixa_id),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )

    # --- audit_logs (SEM FK para anos: excluir um ano preserva o histórico) ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS audit_logs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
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
        dados_depois TEXT DEFAULT NULL)"""
    )

    # --- audit_contexto (1 linha: propaga correlation_id/acao do Flask p/ triggers SQLite) ---
    cur.execute(
        """CREATE TABLE IF NOT EXISTS audit_contexto(
        id INTEGER PRIMARY KEY CHECK (id = 1),
        correlation_id TEXT DEFAULT NULL,
        acao TEXT DEFAULT '')"""
    )


# ---------------------------------------------------------------------------
# Detecção de banco legado
# ---------------------------------------------------------------------------

def _has_anos_fks(cur) -> bool:
    """
    Verifica se a tabela `despesas` já possui FK para `anos`.
    Se sim, assume-se que todas as tabelas filhas estão actualizadas.
    """
    fks = cur.execute("PRAGMA foreign_key_list(despesas)").fetchall()
    # fk[2] = nome da tabela referenciada
    return any(fk[2] == "anos" for fk in fks)


# ---------------------------------------------------------------------------
# Upgrade de bancos legados (sem FKs para `anos`)
# ---------------------------------------------------------------------------

def _upgrade_to_anos(cur):
    """
    Aplica FKs com ON DELETE CASCADE a todas as tabelas filhas,
    recriando-as.  SQLite não suporta ALTER TABLE ADD FOREIGN KEY.
    """

    # 1. Criar tabela `anos` (pode já existir em bancos que rodaram
    #    `_create_schema` mas não têm FKs — IF NOT EXISTS garante)
    cur.execute(
        """CREATE TABLE IF NOT EXISTS anos(
        ano INTEGER PRIMARY KEY)"""
    )

    # 2. Popular com todos os anos já existentes
    cur.execute(
        """INSERT OR IGNORE INTO anos(ano)
        SELECT DISTINCT ano FROM despesas
        UNION SELECT DISTINCT ano FROM receitas
        UNION SELECT DISTINCT ano FROM categorias
        UNION SELECT DISTINCT ano FROM despesas_fixas_cartao
        UNION SELECT DISTINCT ano FROM fixas_excecoes
        UNION SELECT DISTINCT ano FROM pagamento_status
        UNION SELECT DISTINCT ano FROM rendimentos_realizados
        UNION SELECT DISTINCT ano FROM depositos_conta
        UNION SELECT DISTINCT ano FROM movimentacoes_mensais
        UNION SELECT DISTINCT ano FROM rendimentos_locais
        UNION SELECT DISTINCT ano FROM rendimentos_lancamentos
        UNION SELECT DISTINCT ano FROM fixas_aplicadas_manual"""
    )

    # 3. Recriar tabelas filhas com FKs.
    #    Ordem: independentes primeiro; `rendimentos_locais` antes de
    #    `rendimentos_lancamentos` (FK entre elas).
    _recreate_with_fk(
        cur, "categorias",
        """CREATE TABLE categorias(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        ordem INTEGER DEFAULT 0,
        inclui_fixas INTEGER DEFAULT 0,
        conta_vinculada_id INTEGER DEFAULT NULL,
        tooltip TEXT,
        ano INTEGER NOT NULL,
        is_cartao INTEGER DEFAULT 0,
        permite_multiplos INTEGER DEFAULT 0,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE,
        FOREIGN KEY(conta_vinculada_id) REFERENCES contas_correntes(id) ON DELETE SET NULL)""",
        columns=["id", "nome", "ordem", "inclui_fixas", "conta_vinculada_id", "tooltip", "ano", "is_cartao"],
    )

    _recreate_with_fk(
        cur, "despesas",
        """CREATE TABLE despesas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        categoria TEXT NOT NULL,
        valor REAL NOT NULL,
        nota TEXT DEFAULT '',
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        ignorar_total BOOLEAN DEFAULT 0,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    _recreate_with_fk(
        cur, "receitas",
        """CREATE TABLE receitas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        descricao TEXT NOT NULL,
        valor REAL NOT NULL,
        nota TEXT DEFAULT '',
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        status INTEGER DEFAULT 0,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    _recreate_with_fk(
        cur, "despesas_fixas_cartao",
        """CREATE TABLE despesas_fixas_cartao(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        descricao TEXT NOT NULL,
        valor REAL NOT NULL,
        dia INTEGER DEFAULT 1,
        ativa INTEGER DEFAULT 1,
        cat_id INTEGER,
        ano INTEGER NOT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    _recreate_with_fk(
        cur, "metas",
        """CREATE TABLE metas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        descricao TEXT NOT NULL,
        valor REAL NOT NULL,
        ano_meta INTEGER,
        concluida INTEGER DEFAULT 0,
        ano_criacao INTEGER NOT NULL)""",
    )

    _recreate_with_fk(
        cur, "depositos_conta",
        """CREATE TABLE depositos_conta(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        conta_id INTEGER NOT NULL,
        valor REAL NOT NULL DEFAULT 0,
        nota TEXT DEFAULT '',
        despesa_id INTEGER DEFAULT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    _recreate_with_fk(
        cur, "movimentacoes_mensais",
        """CREATE TABLE movimentacoes_mensais(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        conta_id INTEGER NOT NULL,
        valor REAL NOT NULL DEFAULT 0,
        nota TEXT DEFAULT '',
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
        columns=["id", "ano", "mes", "conta_id", "valor", "nota"],
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_movimentacoes_ano_mes_conta ON movimentacoes_mensais(ano, mes, conta_id)"
    )

    _recreate_with_fk(
        cur, "fixas_excecoes",
        """CREATE TABLE fixas_excecoes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        cat_id INTEGER NOT NULL,
        UNIQUE(ano, mes, cat_id),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    _recreate_with_fk(
        cur, "pagamento_status",
        """CREATE TABLE pagamento_status(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        categoria TEXT NOT NULL,
        status INTEGER DEFAULT 0,
        UNIQUE(ano, mes, categoria),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    _recreate_with_fk(
        cur, "rendimentos_realizados",
        """CREATE TABLE rendimentos_realizados(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        status INTEGER DEFAULT 0,
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(ano, mes),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    _recreate_with_fk(
        cur, "fixas_aplicadas_manual",
        """CREATE TABLE fixas_aplicadas_manual(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        fixa_id INTEGER NOT NULL,
        UNIQUE(ano, mes, fixa_id),
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)""",
    )

    # `rendimentos_locais` ANTES de `rendimentos_lancamentos`
    # porque a segunda tem FK para a primeira.
    _recreate_with_fk(
        cur, "rendimentos_locais",
        """CREATE TABLE rendimentos_locais(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        nome TEXT NOT NULL,
        ordem INTEGER DEFAULT 0,
        projecao_taxa REAL DEFAULT NULL,
        conta_vinculada_id INTEGER DEFAULT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE,
        FOREIGN KEY(conta_vinculada_id) REFERENCES contas_correntes(id) ON DELETE SET NULL)""",
        columns=["id", "ano", "nome", "ordem", "projecao_taxa"],
    )

    _recreate_with_fk(
        cur, "rendimentos_lancamentos",
        """CREATE TABLE rendimentos_lancamentos(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        local_id INTEGER NOT NULL,
        tipo TEXT NOT NULL,
        valor REAL NOT NULL DEFAULT 0,
        nota TEXT DEFAULT '',
        ignorar_reflexo BOOLEAN DEFAULT 0,
        data_alteracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE,
        FOREIGN KEY(local_id) REFERENCES rendimentos_locais(id) ON DELETE CASCADE)""",
        columns=["id", "ano", "mes", "local_id", "tipo", "valor", "nota", "data_alteracao"],
    )


def _recreate_with_fk(cur, table: str, create_sql: str, columns: list[str] | None = None):
    """
    Recria `table` com a nova definição (que inclui FK para `anos`).
    Preserva todos os dados existentes. Quando `columns` é informado,
    a cópia é restrita a essas colunas (necessário quando a recriação
    introduz colunas novas inexistentes na tabela legada).
    """
    old = f"{table}_old"
    cur.execute(f"ALTER TABLE {table} RENAME TO {old}")
    cur.execute(create_sql)
    if columns:
        col_list = ",".join(columns)
        cur.execute(f"INSERT INTO {table}({col_list}) SELECT {col_list} FROM {old}")
    else:
        cur.execute(f"INSERT INTO {table} SELECT * FROM {old}")
    cur.execute(f"DROP TABLE {old}")
    logging.info("Tabela %s recriada.", table)


def _migrate_metas_sem_fk_ano(cur):
    """
    Remove as FKs de `metas -> anos` e o NOT NULL de `ano_meta`
    (ano_meta/ano_criacao são informativos: a meta existe por si própria
    e aparece nos anos criados até o ano_meta). Recria a tabela preservando
    os dados — idempotente.
    """
    fks = cur.execute("PRAGMA foreign_key_list(metas)").fetchall()
    cols = {row[1]: row for row in cur.execute("PRAGMA table_info('metas')").fetchall()}
    tem_fk = any(fk[2] == "anos" for fk in fks)
    ano_meta_notnull = bool(cols.get("ano_meta") and cols["ano_meta"][3])
    if not tem_fk and not ano_meta_notnull:
        return
    _recreate_with_fk(
        cur, "metas",
        """CREATE TABLE metas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        descricao TEXT NOT NULL,
        valor REAL NOT NULL,
        ano_meta INTEGER,
        concluida INTEGER DEFAULT 0,
        ano_criacao INTEGER NOT NULL)""",
    )
    logging.info("Tabela metas migrada: FKs para `anos` removidas e ano_meta sem NOT NULL (ano informativo).")


def _migrate_rendimentos_locais_conta_vinculada(cur):
    """
    Acrescenta a coluna `conta_vinculada_id` em rendimentos_locais
    quando ausente (bancos atualizados antes da feature de reflexo
    do rendimento na conta corrente). Não recria a tabela: ALTER TABLE
    ADD COLUMN é suficiente porque o vínculo é nullable.
    """
    cols = [row[1] for row in cur.execute("PRAGMA table_info('rendimentos_locais')").fetchall()]
    if "conta_vinculada_id" in cols:
        return
    cur.execute(
        "ALTER TABLE rendimentos_locais ADD COLUMN conta_vinculada_id INTEGER DEFAULT NULL"
    )
    logging.info("Coluna conta_vinculada_id adicionada em rendimentos_locais.")


def _migrate_movimentacoes_multiplas(cur):
    """
    Remove constraints UNIQUE legadas de movimentacoes_mensais.
    A regra atual permite vários lançamentos no mesmo ano/mês/conta.
    """
    unique_cols = []
    for idx in cur.execute("PRAGMA index_list('movimentacoes_mensais')").fetchall():
        is_unique = idx[2]
        if not is_unique:
            continue
        idx_name = idx[1]
        cols = [
            row[2]
            for row in cur.execute(f"PRAGMA index_info('{idx_name}')").fetchall()
        ]
        unique_cols.append(tuple(cols))

    if ("ano", "mes") not in unique_cols and ("ano", "mes", "conta_id") not in unique_cols:
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_movimentacoes_ano_mes_conta ON movimentacoes_mensais(ano, mes, conta_id)"
        )
        return

    old = "movimentacoes_mensais_old_multi"
    cur.execute(f"DROP TABLE IF EXISTS {old}")
    cur.execute(f"ALTER TABLE movimentacoes_mensais RENAME TO {old}")
    cur.execute(
        """CREATE TABLE movimentacoes_mensais(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ano INTEGER NOT NULL,
        mes INTEGER NOT NULL,
        conta_id INTEGER NOT NULL,
        valor REAL NOT NULL DEFAULT 0,
        nota TEXT DEFAULT '',
        tipo TEXT DEFAULT '',
        rendimento_lancamento_id INTEGER DEFAULT NULL,
        FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE)"""
    )
    cur.execute(
        f"""INSERT INTO movimentacoes_mensais(id,ano,mes,conta_id,valor,nota,tipo)
        SELECT id,ano,mes,conta_id,valor,nota,COALESCE(tipo,'') FROM {old}"""
    )
    cur.execute(f"DROP TABLE {old}")
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_movimentacoes_ano_mes_conta ON movimentacoes_mensais(ano, mes, conta_id)"
    )
    logging.info("Tabela movimentacoes_mensais migrada para múltiplos lançamentos.")


def _migrate_movimentacoes_tipo(cur):
    """
    Adiciona a coluna `tipo` em movimentacoes_mensais se ela não existir.
    Idempotente: se a coluna já existir, ignora o erro.
    """
    try:
        cur.execute("ALTER TABLE movimentacoes_mensais ADD COLUMN tipo TEXT DEFAULT ''")
        logging.info("Coluna 'tipo' adicionada em movimentacoes_mensais.")
    except Exception:
        pass  # Coluna já existe — ignorar


def _migrate_movimentacoes_rendimento_lancamento(cur):
    """
    Adiciona a coluna `rendimento_lancamento_id` em movimentacoes_mensais
    se ela não existir. Idempotente: se a coluna já existir, ignora o erro.
    O vínculo identifica a movimentação refletida automaticamente a partir
    de um lançamento da aba Rendimentos (somente leitura na conta).
    """
    try:
        cur.execute(
            "ALTER TABLE movimentacoes_mensais ADD COLUMN rendimento_lancamento_id INTEGER DEFAULT NULL"
        )
        logging.info("Coluna 'rendimento_lancamento_id' adicionada em movimentacoes_mensais.")
    except Exception:
        pass  # Coluna já existe — ignorar


def _migrate_rendimentos_ignorar_reflexo(cur):
    """Adiciona `ignorar_reflexo` em rendimentos_lancamentos se ausente."""
    cols = [row[1] for row in cur.execute("PRAGMA table_info('rendimentos_lancamentos')").fetchall()]
    if "ignorar_reflexo" in cols:
        return
    cur.execute(
        "ALTER TABLE rendimentos_lancamentos ADD COLUMN ignorar_reflexo BOOLEAN DEFAULT 0"
    )
    logging.info("Coluna 'ignorar_reflexo' adicionada em rendimentos_lancamentos.")


def _migrate_categorias_permite_multiplos(cur):
    """Adiciona `permite_multiplos` em categorias se ausente e inicializa Cartão/Outros."""
    cols = [row[1] for row in cur.execute("PRAGMA table_info('categorias')").fetchall()]
    if "permite_multiplos" in cols:
        return
    cur.execute(
        "ALTER TABLE categorias ADD COLUMN permite_multiplos INTEGER DEFAULT 0"
    )
    cur.execute(
        "UPDATE categorias SET permite_multiplos = 1 WHERE is_cartao = 1 OR LOWER(TRIM(nome)) = 'outros'"
    )
    logging.info("Coluna 'permite_multiplos' adicionada em categorias.")


def _migrate_indexes(cur):
    """
    Cria índices para as consultas mais frequentes (hot path do dashboard,
    detalhe de despesas/receitas/rendimentos e cálculo de saldos iniciais).
    Idempotente — CREATE INDEX IF NOT EXISTS — e seguro para bancos novos
    e legados (roda no init_db após os upgrades de schema).
    """
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_despesas_ano_mes_cat ON despesas(ano, mes, categoria)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_receitas_ano_mes ON receitas(ano, mes)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_depositos_ano_conta ON depositos_conta(ano, conta_id)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_depositos_conta_ano ON depositos_conta(conta_id, ano)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_movimentacoes_conta_ano ON movimentacoes_mensais(conta_id, ano)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_rendimentos_lanc_ano ON rendimentos_lancamentos(ano, mes, local_id)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_categorias_ano ON categorias(ano)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_fixas_ano ON despesas_fixas_cartao(ano)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_rendimentos_locais_ano ON rendimentos_locais(ano)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_metas_anos ON metas(ano_criacao, ano_meta)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_logs_criado_em ON audit_logs(criado_em)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_logs_tabela_op ON audit_logs(tabela, operacao)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_logs_ano_mes ON audit_logs(ano, mes)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_logs_correlation ON audit_logs(correlation_id)"
    )
    logging.info("Índices de consulta garantidos (idempotente).")


# ---------------------------------------------------------------------------
# Triggers de Auditoria (geração DRY a partir de TABELAS_AUDITADAS)
# ---------------------------------------------------------------------------

def _json_object_sql(prefixo: str, colunas: tuple[str, ...]) -> str:
    pares = ", ".join(f"'{col}', {prefixo}.{col}" for col in colunas)
    return f"json_object({pares})"


def _ensure_audit_triggers(cur) -> None:
    """Cria/atualiza triggers AFTER INSERT/UPDATE/DELETE para todas as tabelas
    em `TABELAS_AUDITADAS` usando SQLite padrão (sem UDFs Python).
    """
    row_ver = cur.execute(
        "SELECT valor FROM config WHERE chave='audit_triggers_version'"
    ).fetchone()
    versao_atual = row_ver[0] if row_ver else None

    existentes = {
        r[0]
        for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'trg_audit_%'"
        ).fetchall()
    }
    esperados = {
        f"trg_audit_{tabela}_{op.lower()}"
        for tabela, _, _, _, _ in TABELAS_AUDITADAS
        for op in ("INSERT", "UPDATE", "DELETE")
    }

    if versao_atual == AUDIT_TRIGGERS_VERSION and esperados.issubset(existentes):
        return

    # Remove triggers obsoletos/antigos antes de recriar
    for nome_trg in existentes:
        cur.execute(f"DROP TRIGGER IF EXISTS {nome_trg}")

    chaves_internas_sql = ", ".join(f"'{k}'" for k in CONFIG_CHAVES_INTERNAS)
    corr_expr = "(SELECT correlation_id FROM audit_contexto WHERE id = 1)"

    for tabela, pk_col, ano_col, mes_col, colunas in TABELAS_AUDITADAS:
        json_new = _json_object_sql("NEW", colunas)
        json_old = _json_object_sql("OLD", colunas)

        for op in ("INSERT", "UPDATE", "DELETE"):
            trg_name = f"trg_audit_{tabela}_{op.lower()}"
            ref = "OLD" if op == "DELETE" else "NEW"
            reg_id_expr = f"CAST({ref}.{pk_col} AS TEXT)"
            ano_expr = f"{ref}.{ano_col}" if ano_col else "NULL"
            mes_expr = f"{ref}.{mes_col}" if mes_col else "NULL"
            antes_expr = "NULL" if op == "INSERT" else json_old
            depois_expr = "NULL" if op == "DELETE" else json_new
            acao_fallback = f"'trigger.{tabela}.{op}'"
            acao_expr = f"COALESCE(NULLIF((SELECT acao FROM audit_contexto WHERE id = 1), ''), {acao_fallback})"
            resumo_expr = f"'{op} em {tabela} #' || COALESCE(CAST({ref}.{pk_col} AS TEXT), '')"

            condicoes = []
            if tabela == "config":
                condicoes.append(f"{ref}.chave NOT IN ({chaves_internas_sql})")
            if op == "UPDATE":
                condicoes.append(f"{json_old} != {json_new}")
            when_clause = f"WHEN {' AND '.join(condicoes)}" if condicoes else ""

            cur.execute(
                f"""CREATE TRIGGER {trg_name}
                AFTER {op} ON {tabela}
                FOR EACH ROW
                {when_clause}
                BEGIN
                    INSERT INTO audit_logs(
                        origem, operacao, tabela, registro_id, ano, mes,
                        acao, correlation_id, resumo, dados_antes, dados_depois
                    ) VALUES (
                        'trigger', '{op}', '{tabela}', {reg_id_expr}, {ano_expr}, {mes_expr},
                        {acao_expr}, {corr_expr}, {resumo_expr}, {antes_expr}, {depois_expr}
                    );
                END;"""
            )

    cur.execute(
        """INSERT INTO config (chave, valor)
        VALUES ('audit_triggers_version', ?)
        ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor""",
        (AUDIT_TRIGGERS_VERSION,),
    )
    logging.info(
        "Triggers de auditoria SQLite garantidos (%d triggers, v%s).",
        len(esperados),
        AUDIT_TRIGGERS_VERSION,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _update_schema_version(cur, version: int):
    cur.execute(
        """INSERT INTO config (chave, valor)
        VALUES ('schema_version', ?)
        ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor""",
        (str(version),),
    )
    logging.info("Schema version actualizado para %s.", version)
