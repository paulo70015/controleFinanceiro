var detCtx = {};
var editandoId = null;
var editandoTipo = null;
var depEditandoId = null;
var detOriginalData = null;
var depOriginalData = null;
var detDeleteQueue = [];
var depDeleteQueue = [];
// Guarda contra dupla submissão (double-click / Enter duplicado)
var _guardDet = criarGuardaSubmit();

const detUndoManager = new UndoManager('detBtnUndo', { get queue() { return detDeleteQueue; }, set queue(v) { detDeleteQueue = v; } });
const depUndoManager = new UndoManager('depBtnUndo', { get queue() { return depDeleteQueue; }, set queue(v) { depDeleteQueue = v; } });

function preencherMesesEdicaoDet() {
  const select = document.getElementById('detMesEditar');
  if (!select) return;
  select.innerHTML = MESES.map((mesNome, index) => `<option value="${index + 1}">${mesNome}</option>`).join('');
}

function toggleMesEdicaoDet(isEdit) {
  const container = document.getElementById('detMesContainer');
  const select = document.getElementById('detMesEditar');
  if (!container || !select) return;
  const mostrar = Boolean(isEdit && !detCtx.modoUnicoAtivo);
  container.style.display = mostrar ? 'block' : 'none';
  select.disabled = !mostrar;
  if (!mostrar) select.value = String(detCtx.mes || 1);
}

function cancelarEdicaoDet(focarValor = true) {
  window.cancelarEdicaoInline({
    onReset: () => {
      editandoId = null;
      editandoTipo = null;
      detOriginalData = null;
    },
    campos: [
      { id: 'aV', valor: '' },
      { id: 'aN', valor: '' },
      { id: 'detIgnorar', valor: false, type: 'checkbox' },
      { id: 'detMesEditar', valor: String(detCtx.mes || 1) }
    ],
    toggleFn: isEdit => toggleEditUiDet(isEdit, false),
    focusId: 'aV',
    focar: focarValor
  });
}

function toggleEditUiDet(isEdit, isDep = false) {
  if (isDep) {
    window.atualizarUiEdicaoModal({
      isEdit,
      btnSaveSelector: 'button[onclick="salvarDeposito()"]',
      btnSaveCloseSelector: 'button[onclick="salvarDepositoEFechar()"]',
      btnCancelId: 'depBtnCancelarEdicao'
    });
    return;
  }
  window.atualizarUiEdicaoModal({
    isEdit,
    btnSaveSelector: 'button[onclick="addLanc()"]',
    btnSaveCloseSelector: 'button[onclick="addLancEFechar()"]',
    btnCancelId: 'detBtnCancelarEdicao',
    mostrarCancel: Boolean(isEdit && !detCtx.modoUnicoAtivo),
    permiteMultiplos: detCtx.permiteMultiplos !== false
  });
  toggleMesEdicaoDet(isEdit);
}

function aplicarLayoutModoDet(modoUnico, temRegistroUnico, locked) {
  detCtx.modoUnicoAtivo = modoUnico;
  const detL = document.getElementById('detL');
  const b1 = document.querySelector('button[onclick="addLanc()"]');
  const b2 = document.querySelector('button[onclick="addLancEFechar()"]');
  const btnDelUnico = document.getElementById('detBtnExcluirUnico');
  const ignContainer = document.getElementById('detIgnorarContainer');

  if (modoUnico) {
    if (detL) {
      detL.style.display = 'none';
      detL.innerHTML = '';
    }
    if (b1) b1.style.display = 'none';
    if (b2) {
      b2.style.display = locked ? 'none' : 'inline-block';
      b2.textContent = temRegistroUnico ? 'Alterar e fechar' : 'Salvar e fechar';
    }
    if (btnDelUnico) btnDelUnico.style.display = (temRegistroUnico && !locked) ? 'inline-flex' : 'none';
    const btnCancelEdit = document.getElementById('detBtnCancelarEdicao');
    if (btnCancelEdit) btnCancelEdit.style.display = 'none';
    if (ignContainer) ignContainer.style.display = 'none';
    toggleMesEdicaoDet(false);
  } else {
    if (detL) detL.style.display = '';
    if (b1) b1.style.display = locked ? 'none' : 'inline-block';
    if (b2) b2.style.display = locked ? 'none' : 'inline-block';
    if (btnDelUnico) btnDelUnico.style.display = 'none';
    if (ignContainer) {
      const mostrarIgnorar = detCtx.cat !== '__rec__' && !locked && !detCtx.isCartao;
      ignContainer.style.display = mostrarIgnorar ? 'block' : 'none';
    }
  }
}

async function excluirLancamentoUnicoDet() {
  if (typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) {
    return alert('Este ano está travado. Desbloqueie primeiro para alterar.');
  }
  if (!editandoId) return;
  if (!_guardDet.iniciar('#detBtnExcluirUnico', 'Excluindo...')) return;
  try {
    if (typeof hideUndoCsvButton === 'function') hideUndoCsvButton();
    await fetch('/api/despesa/' + editandoId, { method: 'DELETE' });
    detDeleteQueue = [];
    detUndoManager.clear();
    editandoId = null;
    editandoTipo = null;
    detOriginalData = null;
    toggleEditUiDet(false, false);
    fecharModal('ovDet');
    await debouncedLoad();
  } finally {
    _guardDet.finalizar();
  }
}

window.editarDet = function(id, tipo, valor, nota, ignorar = false, notaOriginal = '') {
  window.iniciarEdicaoInline({
    checkLock: true,
    onInit: () => {
      editandoId = id;
      editandoTipo = tipo;
      detOriginalData = tipo === 'receita'
        ? { valor, nota: notaOriginal || '', ignorar_total: false, descricao: nota || 'Receita' }
        : { valor, nota, ignorar_total: ignorar, descricao: nota };
    },
    campos: [
      { id: 'aV', valor: valor, formatar: v => fmtNum(v) },
      { id: 'aN', valor: nota },
      { id: 'detIgnorar', valor: ignorar, type: 'checkbox' },
      { id: 'detMesEditar', valor: detCtx.mes }
    ],
    toggleFn: isEdit => toggleEditUiDet(isEdit, false),
    focusId: 'aV'
  });
};

window.editarDep = function(id, valor, nota) {
  window.iniciarEdicaoInline({
    checkLock: false, // Mantendo o comportamento original que não bloqueia depósitos da conta
    onInit: () => {
      depEditandoId = id;
      depOriginalData = { valor, nota };
    },
    campos: [
      { id: 'depV', valor: valor, formatar: v => fmtNum(v) },
      { id: 'depN', valor: nota }
    ],
    toggleFn: isEdit => toggleEditUiDet(isEdit, true),
    focusId: 'depV'
  });
};

async function executarLancamentoDet() {
  if (typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) {
    alert('Este ano está travado. Desbloqueie primeiro para alterar.');
    return false;
  }
  const v = parseVal(document.getElementById('aV').value);
  const n = document.getElementById('aN').value;
  const mesEditado = document.getElementById('detMesEditar');
  const mesDestino = mesEditado ? parseInt(mesEditado.value, 10) : detCtx.mes;
  if (v === null && !n) return false;
  if (typeof hideUndoCsvButton === 'function') hideUndoCsvButton();
  
  if (detCtx.cat === '__rec__') {
    const isEdit = editandoId && editandoTipo === 'receita';
    const url = isEdit ? '/api/receita/' + editandoId : '/api/receita';
    const method = isEdit ? 'PUT' : 'POST';
    const body = isEdit 
        ? {descricao: n || 'Receita', valor: v||0, nota: detOriginalData.nota || '', mes: mesDestino}
        : {ano, mes: detCtx.mes, descricao: n || 'Receita', valor: v||0, nota: ''};
    
    await fetch(url, { method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) });
    if (isEdit) {
      detUndoManager.push({ type: 'edit', url, oldBody: {descricao: detOriginalData.descricao || 'Receita', valor: detOriginalData.valor || 0, nota: detOriginalData.nota || '', mes: detCtx.mes} });
    }
  } else {
    const ignEl = document.getElementById('detIgnorar');
    const ign = detCtx.modoUnicoAtivo
      ? Boolean(editandoId && detOriginalData && detOriginalData.ignorar_total)
      : (ignEl ? ignEl.checked : false);
    const isEdit = editandoId && editandoTipo === 'despesa';
    const mesFinal = detCtx.modoUnicoAtivo ? detCtx.mes : mesDestino;
    const url = isEdit ? '/api/despesa/' + editandoId : '/api/despesa';
    const method = isEdit ? 'PUT' : 'POST';
    const body = isEdit
        ? {valor: v||0, nota: n, ignorar_total: ign, mes: mesFinal}
        : {ano, mes: detCtx.mes, categoria: detCtx.cat, valor: v||0, nota: n, ignorar_total: ign};
        
    await fetch(url, { method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) });
    if (isEdit) {
      detUndoManager.push({ type: 'edit', url, oldBody: {valor: detOriginalData.valor || 0, nota: detOriginalData.nota || '', ignorar_total: !!detOriginalData.ignorar_total, mes: detCtx.mes} });
    }
  }
  editandoId = null;
  editandoTipo = null;
  detOriginalData = null;
  toggleEditUiDet(false, false);
  return true;
}

async function addLancEFechar() {
  if (!_guardDet.iniciar('#ovDet .ba', 'Salvando...')) return;
  try {
    await executarLancamentoDet();
    await flushDeleteQueue(detDeleteQueue, item => item.tipo === 'receita' ? '/api/receita/' + item.id : '/api/despesa/' + item.id);
    detDeleteQueue = [];
    detUndoManager.clear();
    editandoId = null;
    editandoTipo = null;
    detOriginalData = null;
    toggleEditUiDet(false, false);
    fecharModal('ovDet');
    await debouncedLoad();
  } finally {
    _guardDet.finalizar();
  }
}

function setDetTotal(total, isReceita) {
  const el = document.getElementById('detTotal');
  if (!el) return;
  el.style.display = '';
  el.className = 'det-total' + (isReceita ? ' det-total-rec' : '');
  el.textContent = BRL(total);
}

async function carregarDetLocal() {
  const cat = detCtx.cat;
  const mes = detCtx.mes;
  const el = document.getElementById('detL');
  const idsRemovidos = detDeleteQueue.map(x => x.id);
  const locked = typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado;
  
  if (cat === '__rec__') {
    const r = await fetch(`/api/receitas/${ano}/${mes}?_=${Date.now()}`);
    const rows = await r.json();
    const visiveis = rows.filter(r => !idsRemovidos.includes(r.id));
    
    const total = visiveis.reduce((s, r) => s + (r.valor || 0), 0);
    const tituloFormatado = window.formatBankIcons ? window.formatBankIcons(detCtx.tit || '') : (detCtx.tit || '');
    document.getElementById('detT').innerHTML = tituloFormatado;
    setDetTotal(total, true);

    if (!visiveis.length) { el.innerHTML = '<p class="empty-state">Nenhuma receita.</p>'; return; }
    
    el.innerHTML = visiveis.map(r => {
      const descricaoEscaped = window.escapeJsSingleQuoted ? window.escapeJsSingleQuoted(r.descricao || 'Receita') : (r.descricao || 'Receita').replace(/'/g, "\\'");
      const notaEscaped = window.escapeJsSingleQuoted ? window.escapeJsSingleQuoted(r.nota || '') : (r.nota || '').replace(/'/g, "\\'");
      let notaFormatada = r.descricao + (r.nota ? ` (${r.nota})` : '');
      if (window.formatBankIcons) notaFormatada = window.formatBankIcons(notaFormatada);
      return buildRowDetalheHtml(BRL(r.valor), 'var(--verde)', notaFormatada, locked ? '' : `delR(${r.id})`, locked ? '' : `editarDet(${r.id}, 'receita', ${r.valor}, '${descricaoEscaped}', false, '${notaEscaped}')`, r.id);
    }).join('');
  } else {
    const r = await fetch(`/api/despesas_detalhe/${ano}/${mes}/${encodeURIComponent(cat)}?_=${Date.now()}`);
    const rows = await r.json();
    if (detCtx.cat !== cat || detCtx.mes !== mes) return;
    const visiveis = rows.filter(r => !idsRemovidos.includes(r.id));
    
    let htmlFixas = '';
    let totalFixas = 0;
    const catObj = (dados.categorias || []).find(c => c.nome === cat);
    if (catObj) {
      const excKey = catObj.id + '_' + mes;
      const fixaExcluida = (dados.fixas_excecoes || {})[excKey] || false;
      const fixasApp = (dados.fixas || []).filter(f => f.cat_id === catObj.id || (catObj.inclui_fixas && !f.cat_id));
      const fixasAplicadasManual = dados.fixas_aplicadas_manual || {};
      
      let somaFixasAtivas = 0;
      let somaFixasExpiradas = 0;
      fixasApp.forEach(f => {
          const isExpiredAuto = window.isFixaExpirada && window.isFixaExpirada(f, mes, ano);
          const isAplicadaManual = fixasAplicadasManual[`${f.id}_${mes}`];
          if (isExpiredAuto || isAplicadaManual) somaFixasExpiradas += f.valor;
          else somaFixasAtivas += f.valor;
      });
      const somaFixasOriginal = somaFixasAtivas + somaFixasExpiradas;
      
      if (somaFixasOriginal > 0) {
        if (!fixaExcluida) {
          totalFixas = somaFixasAtivas;
          let label = window.iconSVG('pin', 'sm') + ' ' + BRL(somaFixasAtivas);
          if (somaFixasExpiradas > 0) label += ` <span style="text-decoration:line-through;color:var(--text-muted);font-size:11px;margin-left:4px" title="Já aplicadas neste mês">${BRL(somaFixasExpiradas)}</span>`;
          htmlFixas = buildRowDetalheHtml(label, 'var(--azul)', 'Despesas Fixas (Restantes)', locked ? '' : `toggleFixaExcecaoModal(${catObj.id}, ${mes}, true)`, '');
        } else {
          htmlFixas = `<div class="di" style="opacity:0.6; background:var(--cinza)">
            <div class="di-texts">
              <span class="di-val" style="color:var(--text-muted); text-decoration:line-through">${window.iconSVG('pin', 'sm')} ${BRL(somaFixasOriginal)}</span>
              <span class="di-desc" style="color:var(--text-muted)">Despesas Fixas (Removidas)</span>
            </div>
            ${locked ? '' : `<button class="btn-restore" onclick="toggleFixaExcecaoModal(${catObj.id}, ${mes}, false)" title="Restaurar fixas neste mês">${window.iconSVG('undo-2', 'sm')}</button>`}
          </div>`;
        }
      }
    }

    const total = visiveis.reduce((s, r) => s + (r.ignorar_total === 1 || r.ignorar_total === true ? 0 : (r.valor || 0)), 0) + totalFixas;
    const tituloFormatado = window.formatBankIcons ? window.formatBankIcons(detCtx.tit || '') : (detCtx.tit || '');
    document.getElementById('detT').innerHTML = tituloFormatado;
    setDetTotal(total, false);

    // Modo valor único: categorias sem `is_cartao`/`permite_multiplos` abrem
    // diretamente em edição do registro único (fallback para lista se houver
    // >1 lançamento legado ou fixas para nunca ocultar histórico).
    const modoUnico = detCtx.permiteMultiplos === false && !htmlFixas && visiveis.length <= 1;
    if (modoUnico) {
      const aV = document.getElementById('aV');
      const aN = document.getElementById('aN');
      const detIgn = document.getElementById('detIgnorar');
      if (visiveis.length === 1) {
        const r = visiveis[0];
        editandoId = r.id;
        editandoTipo = 'despesa';
        detOriginalData = {
          valor: r.valor,
          nota: r.nota || '',
          ignorar_total: !!(r.ignorar_total === 1 || r.ignorar_total === true),
          descricao: r.nota || ''
        };
        if (aV) aV.value = fmtNum(r.valor);
        if (aN) aN.value = r.nota || '';
        if (detIgn) detIgn.checked = detOriginalData.ignorar_total;
        aplicarLayoutModoDet(true, true, locked);
      } else {
        editandoId = null;
        editandoTipo = null;
        detOriginalData = null;
        if (aV) aV.value = '';
        if (aN) aN.value = '';
        if (detIgn) detIgn.checked = false;
        aplicarLayoutModoDet(true, false, locked);
      }
      return;
    }

    aplicarLayoutModoDet(false, false, locked);

    if (!visiveis.length && !htmlFixas) { el.innerHTML = '<p class="empty-state">Nenhum lançamento.</p>'; return; }
    const htmlDesp = visiveis.map(r => {
      const ehCartao = r.ignorar_total === 1 || r.ignorar_total === true;
      const icone = ehCartao ? window.iconSVG('credit-card', 'sm') + ' ' : '';
      const cor = ehCartao ? 'var(--text-muted)' : (r.valor < 0 ? 'var(--vermelho)' : 'var(--verde)');
      let notaFormatada = ehCartao ? (r.nota ? r.nota + ' (Não somado)' : 'Cartão (Não somado)') : r.nota;
      if (window.formatBankIcons) notaFormatada = window.formatBankIcons(notaFormatada);
      const notaEscaped = window.escapeJsSingleQuoted ? window.escapeJsSingleQuoted(r.nota || '') : (r.nota || '').replace(/'/g, "\\'");
      return buildRowDetalheHtml(icone + BRL(r.valor), cor, notaFormatada, locked ? '' : `delD(${r.id})`, locked ? '' : `editarDet(${r.id}, 'despesa', ${r.valor}, '${notaEscaped}', ${ehCartao})`, r.id);
    }).join('');
    
    el.innerHTML = htmlDesp + htmlFixas; // Adiciona as fixas no final da lista

    // Cartão com apenas 1 lançamento: abre diretamente em modo de edição com foco no valor
    if (detCtx.isCartao && detCtx.autoEditInicial && !locked && visiveis.length === 1) {
      detCtx.autoEditInicial = false;
      const r = visiveis[0];
      const ehCartao = r.ignorar_total === 1 || r.ignorar_total === true;
      window.editarDet(r.id, 'despesa', r.valor, r.nota || '', ehCartao);
    } else if (detCtx.autoEditInicial) {
      detCtx.autoEditInicial = false;
    }
  }
}

window.toggleFixaExcecaoModal = async function(catId, mes, excluir) {
  if (typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) {
    alert('Este ano está travado. Desbloqueie primeiro para alterar.');
    return;
  }
  try {
    const res = await fetch('/api/fixa_excecao', {
      method: excluir ? 'POST' : 'DELETE',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ano: ano, mes: mes, cat_id: catId})
    });
    if (!res.ok) throw new Error('Falha ao alterar fixas');
    
    detUndoManager.push({ type: 'toggle_fixas', catId, mes, excluir: !excluir });
    
    await debouncedLoad();
    await carregarDetLocal();
  } catch (error) { alert(error.message); }
};

async function desfazerDet() {
  await detUndoManager.undo(debouncedLoad, carregarDetLocal);
}

async function fecharEefetivarDet() {
  if (await flushDeleteQueue(detDeleteQueue, item => item.tipo === 'receita' ? '/api/receita/' + item.id : '/api/despesa/' + item.id)) {
    detDeleteQueue = [];
    detUndoManager.clear();
    await debouncedLoad();
  }
  editandoId = null;
  editandoTipo = null;
  detOriginalData = null;
  const btnDelUnico = document.getElementById('detBtnExcluirUnico');
  if (btnDelUnico) btnDelUnico.style.display = 'none';
  toggleEditUiDet(false, false);
  fecharModal('ovDet');
}

async function addLanc() {
  if (!_guardDet.iniciar('#ovDet .bv.bs', 'Salvando...')) return;
  try {
    const sucesso = await executarLancamentoDet();
    if (!sucesso) return;
    document.getElementById('aV').value = '';
    document.getElementById('aN').value = '';
    if (document.getElementById('detMesEditar')) document.getElementById('detMesEditar').value = String(detCtx.mes || 1);
    if (document.getElementById('detIgnorar')) document.getElementById('detIgnorar').checked = false;
    await carregarDetLocal();
    await debouncedLoad();
  } finally {
    _guardDet.finalizar();
  }
}
