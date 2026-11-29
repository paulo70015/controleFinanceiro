/* ========================================= */
/* MÓDULO: Logs de Auditoria (Drawer UI)     */
/* Vanilla JS modular, null-safe e DRY       */
/* ========================================= */

(function() {
  let _logsSeq = 0;
  let _logsOffset = 0;
  let _logsTotal = 0;
  let _logsItens = [];
  let _logsCorrelacaoAtiva = null;
  let _filtrosInicializados = false;
  const _LOGS_LIMITE = 40;

  function _esc(texto) {
    return window.escapeHtml ? window.escapeHtml(texto) : String(texto ?? '');
  }

  function _formatarValorJson(valor) {
    if (valor === null || valor === undefined) return 'null';
    if (typeof valor === 'object') {
      try {
        return JSON.stringify(valor, null, 2);
      } catch (e) {
        return String(valor);
      }
    }
    return String(valor);
  }

  function _formatarValorCurto(valor) {
    if (valor === null || valor === undefined) return 'vazio';
    if (typeof valor === 'boolean') return valor ? 'sim' : 'não';
    return String(valor);
  }

  function _inicializarFiltros() {
    const selMes = document.getElementById('logFiltroMes');
    if (selMes && selMes.options.length <= 1) {
      const mesesLista = (typeof MESES_ABREV !== 'undefined' && Array.isArray(MESES_ABREV))
        ? MESES_ABREV
        : ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];
      mesesLista.forEach((nome, idx) => {
        const opt = document.createElement('option');
        opt.value = String(idx + 1);
        opt.textContent = nome;
        selMes.appendChild(opt);
      });
    }

    const selAno = document.getElementById('logFiltroAno');
    if (selAno) {
      const valorAtual = selAno.value;
      const anosDisponiveis = new Set();
      if (typeof anos_srv !== 'undefined' && Array.isArray(anos_srv)) {
        anos_srv.forEach(a => anosDisponiveis.add(Number(a)));
      }
      if (typeof ano !== 'undefined' && ano) {
        anosDisponiveis.add(Number(ano));
      }
      const ordenados = Array.from(anosDisponiveis).filter(Boolean).sort((a, b) => b - a);
      selAno.innerHTML = '<option value="">Todos os anos</option>';
      ordenados.forEach(a => {
        const opt = document.createElement('option');
        opt.value = String(a);
        opt.textContent = String(a);
        selAno.appendChild(opt);
      });
      if (valorAtual) selAno.value = valorAtual;
    }

    if (!_filtrosInicializados) {
      _filtrosInicializados = true;
      const inputBusca = document.getElementById('logFiltroBusca');
      if (inputBusca) {
        inputBusca.addEventListener('keydown', function(e) {
          if (e.key === 'Enter') {
            e.preventDefault();
            window.carregarLogsAuditoria(true);
          }
        });
      }
      ['logFiltroAno', 'logFiltroMes', 'logFiltroOp', 'logFiltroTabela', 'logFiltroOrigem'].forEach(id => {
        const el = document.getElementById(id);
        if (el) {
          el.addEventListener('change', function() {
            window.carregarLogsAuditoria(true);
          });
        }
      });
    }
  }

  function _popularTabelasDisponiveis(tabelas) {
    const sel = document.getElementById('logFiltroTabela');
    if (!sel || !Array.isArray(tabelas) || sel.options.length > 1) return;
    const valorAtual = sel.value;
    tabelas.forEach(t => {
      const opt = document.createElement('option');
      opt.value = t;
      opt.textContent = t;
      sel.appendChild(opt);
    });
    if (valorAtual) sel.value = valorAtual;
  }

  function _lerFiltros() {
    const getVal = id => {
      const el = document.getElementById(id);
      return el ? el.value.trim() : '';
    };
    return {
      ano: getVal('logFiltroAno'),
      mes: getVal('logFiltroMes'),
      operacao: getVal('logFiltroOp'),
      tabela: getVal('logFiltroTabela'),
      origem: getVal('logFiltroOrigem'),
      busca: getVal('logFiltroBusca'),
    };
  }

  function _atualizarBannerCorrelacao() {
    const banner = document.getElementById('logsCorrelacaoBanner');
    const texto = document.getElementById('logsCorrelacaoTexto');
    if (!banner || !texto) return;
    if (_logsCorrelacaoAtiva) {
      texto.textContent = `Cadeia causal #${_logsCorrelacaoAtiva} (ordem cronológica)`;
      banner.style.display = 'flex';
    } else {
      banner.style.display = 'none';
    }
  }

  function _badgeClasseOperacao(op) {
    const map = {
      INSERT: 'log-op-insert',
      UPDATE: 'log-op-update',
      DELETE: 'log-op-delete',
      ACAO: 'log-op-acao',
      LEITURA: 'log-op-leitura',
    };
    return map[op] || 'log-op-leitura';
  }

  function _classeStatusHttp(status) {
    if (!status) return '';
    if (status >= 500) return 'log-status-err';
    if (status >= 400) return 'log-status-warn';
    return 'log-status-ok';
  }

  function _renderDiffHtml(diff) {
    if (!Array.isArray(diff) || diff.length === 0) return '';
    const linhas = diff.map(d => (
      `<div class="log-diff-row">
        <span class="log-diff-campo">${_esc(d.campo)}:</span>
        <span class="log-diff-antes">${_esc(_formatarValorCurto(d.antes))}</span>
        <span class="log-diff-seta">→</span>
        <span class="log-diff-depois">${_esc(_formatarValorCurto(d.depois))}</span>
      </div>`
    )).join('');
    return `<div class="log-diff-box">${linhas}</div>`;
  }

  function _renderItemHtml(item) {
    const op = item.operacao || 'ACAO';
    const origemLabel = item.origem === 'trigger' ? 'Banco' : (item.origem === 'http' ? 'HTTP' : 'Sistema');
    const dataFmt = (typeof formatarDataHoraBR === 'function' && item.criado_em)
      ? formatarDataHoraBR(item.criado_em)
      : (item.criado_em || '');
    const periodo = item.ano
      ? (item.mes ? `${String(item.mes).padStart(2, '0')}/${item.ano}` : String(item.ano))
      : '';
    const regTag = item.registro_id ? `#${_esc(item.registro_id)}` : '';
    const statusHtml = item.status_http
      ? `<span class="log-pill ${_classeStatusHttp(item.status_http)}">${_esc(item.metodo_http || '')} ${_esc(item.status_http)}</span>`
      : '';
    const corrHtml = item.correlation_id
      ? `<button type="button" class="log-corr-btn" onclick="verCadeiaLogs('${_esc(item.correlation_id)}')" title="Ver todos os eventos disparados por esta ação">cadeia:${_esc(item.correlation_id)}</button>`
      : '';

    const diffHtml = _renderDiffHtml(item.diff);

    const temAntes = item.dados_antes !== null && item.dados_antes !== undefined;
    const temDepois = item.dados_depois !== null && item.dados_depois !== undefined;
    let detalhesHtml = '';
    if (temAntes || temDepois || item.rota) {
      detalhesHtml = `<details class="log-details">
        <summary>Detalhes técnicos (${_esc(item.acao || item.rota || item.tabela)})</summary>
        ${item.rota ? `<div class="log-meta-linha"><strong>Rota:</strong> <code>${_esc(item.metodo_http || '')} ${_esc(item.rota)}</code></div>` : ''}
        ${temAntes ? `<div class="log-json-blk"><strong>Antes:</strong><pre>${_esc(_formatarValorJson(item.dados_antes))}</pre></div>` : ''}
        ${temDepois ? `<div class="log-json-blk"><strong>Depois / Dados:</strong><pre>${_esc(_formatarValorJson(item.dados_depois))}</pre></div>` : ''}
      </details>`;
    }

    return `<div class="log-card" data-log-id="${_esc(item.id)}">
      <div class="log-card-top">
        <span class="log-op ${_badgeClasseOperacao(op)}">${_esc(op)}</span>
        <span class="log-origem">${_esc(origemLabel)}</span>
        <span class="log-tabela">${_esc(item.tabela)}${regTag ? ' ' + regTag : ''}</span>
        ${periodo ? `<span class="log-pill">${_esc(periodo)}</span>` : ''}
        ${statusHtml}
        <span class="log-data">${_esc(dataFmt)}</span>
      </div>
      <div class="log-resumo">${_esc(item.resumo || item.acao || '')}</div>
      ${diffHtml}
      <div class="log-card-foot">
        ${corrHtml}
      </div>
      ${detalhesHtml}
    </div>`;
  }

  function _renderLista() {
    const listaEl = document.getElementById('logsLista');
    const contadorEl = document.getElementById('logsContador');
    const btnMais = document.getElementById('btnCarregarMaisLogs');
    if (!listaEl) return;

    if (!_logsItens.length) {
      listaEl.innerHTML = '<div class="logs-vazio">Nenhum log encontrado para os filtros selecionados.</div>';
    } else {
      listaEl.innerHTML = _logsItens.map(_renderItemHtml).join('');
    }

    if (contadorEl) {
      contadorEl.textContent = `${_logsItens.length} de ${_logsTotal} registros`;
    }
    if (btnMais) {
      const temMais = !_logsCorrelacaoAtiva && _logsItens.length < _logsTotal;
      btnMais.style.display = temMais ? 'block' : 'none';
    }
  }

  async function _buscarLogs(reset) {
    const seq = ++_logsSeq;
    const listaEl = document.getElementById('logsLista');
    if (reset) {
      _logsOffset = 0;
      _logsItens = [];
      if (listaEl) listaEl.innerHTML = '<div class="logs-vazio">Carregando logs...</div>';
    }

    _atualizarBannerCorrelacao();

    try {
      let data;
      if (_logsCorrelacaoAtiva) {
        const res = await safeApiCall(`/api/logs/correlacao/${encodeURIComponent(_logsCorrelacaoAtiva)}`, {}, 'Erro ao carregar cadeia de logs');
        const corpo = await res.json();
        data = { itens: corpo.itens || [], total: (corpo.itens || []).length };
      } else {
        const f = _lerFiltros();
        const qs = new URLSearchParams();
        Object.entries(f).forEach(([k, v]) => { if (v) qs.set(k, v); });
        qs.set('limite', String(_LOGS_LIMITE));
        qs.set('offset', String(_logsOffset));
        const res = await safeApiCall(`/api/logs?${qs.toString()}`, {}, 'Erro ao carregar logs');
        data = await res.json();
        if (data.filtros_disponiveis && data.filtros_disponiveis.tabelas) {
          _popularTabelasDisponiveis(data.filtros_disponiveis.tabelas);
        }
      }

      if (seq !== _logsSeq) return; // Proteção contra race condition

      const novos = data.itens || [];
      _logsItens = reset ? novos : _logsItens.concat(novos);
      _logsTotal = Number(data.total || _logsItens.length);
      _logsOffset = _logsItens.length;
      _renderLista();
    } catch (err) {
      if (seq !== _logsSeq) return;
      if (listaEl) {
        listaEl.innerHTML = `<div class="logs-vazio logs-erro">${_esc(err.message || 'Erro ao carregar logs.')}</div>`;
      }
    }
  }

  window.abrirLogsAuditoria = function() {
    _inicializarFiltros();
    _buscarLogs(true);
  };

  window.abrirModalLogs = function() {
    if (typeof fecharModal === 'function') fecharModal('ovCfgApp');
    if (typeof abrirModal === 'function') abrirModal('ovLogs');
    window.abrirLogsAuditoria();
  };

  window.carregarLogsAuditoria = function(reset = true) {
    _logsCorrelacaoAtiva = null;
    _buscarLogs(reset);
  };

  window.carregarMaisLogsAuditoria = function() {
    _buscarLogs(false);
  };

  window.verCadeiaLogs = function(correlationId) {
    if (!correlationId) return;
    _logsCorrelacaoAtiva = correlationId;
    _buscarLogs(true);
  };

  window.sairCadeiaLogs = function() {
    _logsCorrelacaoAtiva = null;
    _buscarLogs(true);
  };

  window.limparFiltrosLogs = function() {
    ['logFiltroAno', 'logFiltroMes', 'logFiltroOp', 'logFiltroTabela', 'logFiltroOrigem', 'logFiltroBusca'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    _logsCorrelacaoAtiva = null;
    _buscarLogs(true);
  };
})();
