var rendCtx = { local_id: null, mes: null, nome: '' };
var rendProjCtx = { local_id: null, nome: '' };
var rendDeleteQueue = [];
var rendEditandoId = null;
var rendOriginalData = null;

const rendUndoManager = new UndoManager('rendBtnUndo', { get queue() { return rendDeleteQueue; }, set queue(v) { rendDeleteQueue = v; } });

function toggleEditUiRend(isEdit) {
  const b1 = document.querySelector('button[onclick="salvarRendimentoLancamento()"]');
  const b2 = document.querySelector('button[onclick="salvarRendimentoLancamentoEFechar()"]');
  if (b1) b1.textContent = isEdit ? 'Alterar' : '+ Lançar';
  if (b2) b2.textContent = isEdit ? 'Alterar e fechar' : 'Salvar e fechar';
}

function atualizarRendLancDiffUi() {
  const tipoEl = document.getElementById('rendLancTipo');
  const boxEl = document.getElementById('rendLancDiffBox');
  const diffEl = document.getElementById('rendLancDiff');
  const labelEl = document.getElementById('rendLancDiffLabel');
  if (!tipoEl || !boxEl) return;

  const isRendimento = tipoEl.value === 'rendimento';
  boxEl.style.display = isRendimento ? 'block' : 'none';
  if (diffEl && !rendEditandoId) diffEl.checked = isRendimento;
  if (labelEl) {
    labelEl.textContent = `Usar valor final informado e lançar só a diferença em relação ao saldo antes do rendimento (${BRL(obterValorAnteriorRendimentoLancamento())}).`;
  }
  const localId = parseInt(document.getElementById('rendLancLocalId')?.value || rendCtx.local_id || '0');
  atualizarReflexoRendimentoUi({
    infoId: 'rendLancReflexoInfo',
    boxId: 'rendLancIgnorarReflexoBox',
    checkId: 'rendLancIgnorarReflexo',
    localId,
    tipo: tipoEl.value,
  });
}
window.atualizarRendLancDiffUi = atualizarRendLancDiffUi;

function atualizarReflexoRendimentoUi({ infoId, boxId, checkId, localId, tipo }) {
  const infoEl = document.getElementById(infoId);
  const boxEl = boxId ? document.getElementById(boxId) : null;
  const checkEl = checkId ? document.getElementById(checkId) : null;
  const local = (dados.rendimentos_locais || []).find(l => String(l.id) === String(localId));
  const conta = local && local.conta_vinculada_id
    ? (dados.contas || []).find(c => String(c.id) === String(local.conta_vinculada_id))
    : null;

  if (!conta) {
    if (boxEl) boxEl.style.display = 'none';
    if (infoEl) {
      infoEl.style.display = 'none';
      infoEl.innerHTML = '';
    }
    return;
  }

  if (boxEl) boxEl.style.display = 'block';
  if (!infoEl) return;

  const nomeConta = window.formatBankIconsSafe
    ? window.formatBankIconsSafe(conta.nome || '')
    : (conta.nome || '');
  const ignorar = Boolean(checkEl && checkEl.checked);

  if (ignorar) {
    infoEl.innerHTML = `Sem reflexo na conta <b>${nomeConta}</b>: este lançamento não criará movimentação em Movimentações.`;
  } else if (tipo === 'saque') {
    infoEl.innerHTML = `Reflexo automático na conta <b>${nomeConta}</b>: criará débito de <b>-valor</b> ([Saque]) em Movimentações do mês (aumenta o Saldo do mês). Marque <b>"Não refletir na conta vinculada"</b> para ajustes ou transferências internas.`;
  } else if (tipo === 'aporte') {
    infoEl.innerHTML = `Reflexo automático na conta <b>${nomeConta}</b>: criará crédito de <b>+valor</b> ([Aporte]) em Movimentações do mês (reduz o Saldo do mês). Marque <b>"Não refletir na conta vinculada"</b> para transferências entre locais vinculados.`;
  } else {
    infoEl.innerHTML = `Reflexo automático na conta <b>${nomeConta}</b>: criará crédito de <b>+valor</b> ([Rendimento]) em Movimentações do mês (não altera o Saldo do mês).`;
  }
  infoEl.style.display = 'block';
}

function obterValorAnteriorRendimentoLancamento() {
  const localId = parseInt(document.getElementById('rendLancLocalId')?.value || rendCtx.local_id || '0');
  const mes = parseInt(document.getElementById('rendLancMes')?.value || rendCtx.mes || '0');
  if (!localId || !mes) return 0;

  const { historico } = calcularSaldoAcumuladoLocal(localId, mes);
  const mesInfo = historico[mes - 1];
  if (!mesInfo) return 0;
  // Saldo antes do rendimento no mês: saldo anterior + aportes - saques
  return arred2((mesInfo.saldoMesAnterior || 0) + (mesInfo.aporte || 0) - (mesInfo.saque || 0));
}

function obterValorRendimentoPorDiferenca(localId, mes, valorFinalInformado) {
  const { historico } = calcularSaldoAcumuladoLocal(localId, mes);
  const mesInfo = historico[mes - 1];
  if (!mesInfo) return valorFinalInformado;

  const rendimentoOriginal = rendEditandoId && rendOriginalData?.tipo === 'rendimento'
    ? parseFloat(rendOriginalData.valor || 0)
    : 0;
  // O valor final informado inclui saldo anterior + aportes - saques + rendimentos.
  // Para isolar o rendimento: rendimento = valorFinal - saldoAnterior - aportes + saques - outrosRendimentos
  const saldoBase = arred2(mesInfo.saldoMesAnterior);
  const aportes = arred2(mesInfo.aporte || 0);
  const saques = arred2(mesInfo.saque || 0);
  const outrosRendimentos = arred2((mesInfo.qtdRend > 0 ? mesInfo.rendimento : 0) - rendimentoOriginal);
  return arred2(valorFinalInformado - saldoBase - aportes + saques - outrosRendimentos);
}

document.addEventListener('change', function(e) {
  if (e.target && e.target.id === 'rendLancTipo') {
    atualizarRendLancDiffUi();
    const valEl = document.getElementById('rendLancValor');
    if (valEl) valEl.focus();
  } else if (e.target && e.target.id === 'rendLancIgnorarReflexo') {
    atualizarRendLancDiffUi();
  } else if (
    e.target &&
    (e.target.id === 'rendAddTipo' || e.target.id === 'rendAddLocal' || e.target.id === 'rendAddIgnorarReflexo')
  ) {
    const localId = parseInt(document.getElementById('rendAddLocal')?.value || '0');
    const tipo = document.getElementById('rendAddTipo')?.value || 'rendimento';
    atualizarReflexoRendimentoUi({
      infoId: 'rendAddReflexoInfo',
      boxId: 'rendAddIgnorarReflexoBox',
      checkId: 'rendAddIgnorarReflexo',
      localId,
      tipo,
    });
    if (e.target.id === 'rendAddTipo') {
      const valEl = document.getElementById('rendAddValor');
      if (valEl) valEl.focus();
    }
  }
});

window.editarRend = function(id, tipo, valor, nota, ignorarReflexo = false) {
  window.iniciarEdicaoInline({
    checkLock: true,
    onInit: () => {
      rendEditandoId = id;
      rendOriginalData = { tipo, valor, nota, ignorar_reflexo: Boolean(ignorarReflexo) };
    },
    campos: [
      { id: 'rendLancTipo', valor: tipo || 'aporte' },
      // Saque é armazenado positivo; exibir com sinal negativo para ficar
      // consistente com a linha do modal ("-R$ 2.700,00"). O salvamento
      // normaliza o sinal de volta.
      { id: 'rendLancValor', valor: tipo === 'saque' ? -Math.abs(parseFloat(valor) || 0) : valor, formatar: v => fmtNum(v) }
    ],
    toggleFn: isEdit => toggleEditUiRend(isEdit),
    focusId: 'rendLancValor'
  });
  const diffEl = document.getElementById('rendLancDiff');
  if (diffEl) diffEl.checked = false;
  const ignorarEl = document.getElementById('rendLancIgnorarReflexo');
  if (ignorarEl) ignorarEl.checked = Boolean(ignorarReflexo);
  atualizarRendLancDiffUi();
};

function arred2(v) {
  return Math.round((parseFloat(v) || 0) * 100) / 100;
}

function classeValorRendimento(valor) {
  if (valor < 0) return 'neg';
  return '';
}

function corValorRendimento(valor, corPositiva = 'var(--text-main)') {
  return valor < 0 ? 'var(--vermelho)' : corPositiva;
}

function obterLancamentosLocalRendimento(localId) {
  return (dados.rendimentos || {})[String(localId)] || {};
}

function calcularSaldoAcumuladoLocal(localId, ateOMes = 12, lancamentosAdicionais = null, taxaProjecaoOverride = null) {
  const localLancs = obterLancamentosLocalRendimento(localId);
  const local = (dados.rendimentos_locais || []).find(l => l.id === localId);
  const taxaProjecao = (taxaProjecaoOverride !== null && taxaProjecaoOverride !== undefined)
    ? (parseFloat(taxaProjecaoOverride) || 0) / 100
    : ((local?.projecao_taxa || 0) / 100);
  
  let saldo = 0;
  const historico = [];
  
  for (let m = 1; m <= ateOMes; m++) {
    const info = localLancs[m] || {};
    let aporte = parseFloat(info.aporte || 0);
    let saque = parseFloat(info.saque || 0);
    let rendimentoReal = parseFloat(info.rendimento || 0);
    let qtdRend = info.qtd_rendimentos || 0;
    
    // Correção: Substituir (em vez de somar) os dados cacheados pelos dados da fila local
    if (m === ateOMes && lancamentosAdicionais !== null) {
      aporte = lancamentosAdicionais.reduce((s, r) => s + (r.tipo === 'aporte' ? r.valor : 0), 0);
      saque = lancamentosAdicionais.reduce((s, r) => s + (r.tipo === 'saque' ? r.valor : 0), 0);
      const rendAdicionais = lancamentosAdicionais.filter(r => r.tipo === 'rendimento');
      qtdRend = rendAdicionais.length;
      rendimentoReal = rendAdicionais.reduce((s, r) => s + r.valor, 0);
    }
    
    const saldoMesAnterior = saldo;
    saldo = arred2(saldo + aporte - saque);
    
    let rendimentoDoMes = rendimentoReal;
    let isProjecao = false;
    
    if (qtdRend === 0 && taxaProjecao > 0 && saldo > 0) {
      rendimentoDoMes = arred2(saldo * taxaProjecao);
      isProjecao = true;
    }
    
    saldo = arred2(saldo + rendimentoDoMes);
    
    historico.push({ 
      mes: m, 
      saldo, 
      saldoMesAnterior,
      aporte, 
      saque,
      rendimento: rendimentoDoMes, 
      isProjecao,
      qtdRend
    });
  }
  
  return { saldo, historico, taxaProjecao };
}

function calcularProjecoesRendimento(localId, percentual) {
  const taxaDecimal = (parseFloat(percentual) || 0) / 100;
  const { historico } = calcularSaldoAcumuladoLocal(localId, 12, null, percentual);
  
  const projecoes = [];
  historico.forEach(h => {
    if (h.qtdRend === 0 && h.isProjecao && taxaDecimal > 0) {
      projecoes.push({ 
        mes: h.mes, 
        valor: h.rendimento, 
        saldo_base: h.saldoMesAnterior + h.aporte - h.saque
      });
    }
  });
  
  return projecoes;
}

function renderRendimentos() {
  const tw = document.getElementById('tw');
  if (!tw) return;

  const _fixedWrap = document.getElementById('fixedWrap');
  if (_fixedWrap) _fixedWrap.remove();
  if (tw._thObserver) {
    tw._thObserver.disconnect();
    delete tw._thObserver;
  }
  tw.style.maxHeight = '';
  tw.style.overflowY = '';
  tw.removeAttribute('data-scroll');

  const locais = dados.rendimentos_locais || [];
  const lancs = dados.rendimentos || {};
  const rendimentosRealizados = dados.rendimentos_realizados || {};

  const th = (txt, cls='') => `<th${cls?' class="'+cls+'"':''}>${txt}</th>`;
  let h = '<table><thead><tr>' + th('Local', 'cat');
  MESES_ABREV.forEach(m => h += th(m));
  h += '</tr></thead><tbody>';

  const totaisAporteMes = Array(13).fill(0);
  const totaisSaqueMes = Array(13).fill(0);
  const totaisRendimentoMes = Array(13).fill(0);
  const totaisRendimentoProjecaoMes = Array(13).fill(0);

  locais.forEach(local => {
    const localLancs = lancs[String(local.id)] || {};
    const nomeSafe = window.escapeAttr
      ? window.escapeAttr(window.escapeJsSingleQuoted ? window.escapeJsSingleQuoted(local.nome || '') : (local.nome || '').replace(/'/g, "\\'"))
      : (local.nome || '').replace(/'/g, "\\'");
    const percStr = local.projecao_taxa ? String(local.projecao_taxa).replace('.', ',') + '%' : '';
    const nomeFormatado = window.formatBankIconsSafe ? window.formatBankIconsSafe(local.nome) : (window.escapeHtml ? window.escapeHtml(local.nome) : local.nome);
    
    const { historico } = calcularSaldoAcumuladoLocal(local.id, 12);

    const linksLocal = `
      <a href="#" onclick="event.preventDefault(); abrirRendimentoProjecao(${local.id},'${nomeSafe}')">${window.iconSVG('trending-up', 'sm')} Projetar rendimentos</a>
      <a href="#" onclick="event.preventDefault(); abrirRendimentoLoteLocal(${local.id})">${window.iconSVG('calendar-plus', 'sm')} Lançar em todos os meses</a>
      <a href="#" onclick="event.preventDefault(); editarRendimentoLocal(${local.id},'${nomeSafe}')">${window.iconSVG('pencil', 'sm')} Editar local</a>
      <a href="#" class="text-danger" onclick="event.preventDefault(); apagarLancamentosRendimentoLocal(${local.id},'${nomeSafe}')">${window.iconSVG('trash-2', 'sm')} Apagar lançamentos</a>
      <a href="#" class="text-danger" onclick="event.preventDefault(); excluirRendimentoLocal(${local.id},'${nomeSafe}')">${window.iconSVG('trash-2', 'sm')} Excluir local</a>`;
    const localNomeAttr = window.escapeAttr ? window.escapeAttr(local.nome || '') : (local.nome || '');
    h += `<tr draggable="true" data-local-id="${local.id}" class="cat-row" ondragstart="dragLocalStart(event,${local.id})" ondragover="dragLocalOver(event)" ondragleave="dragLocalLeave(event)" ondrop="dropLocal(event,${local.id})"><td class="cat-nome"><div class="cc"><span title="${localNomeAttr}">${nomeFormatado}</span>${window.buildKebabMenuHtml(linksLocal, true)}</div></td>`;

    for (let m = 1; m <= 12; m++) {
      const h_mes = historico[m - 1];
      const saldoLocal = h_mes.saldo;
      const aporte = h_mes.aporte;
      const saque = h_mes.saque;
      const rendimentoDoMes = h_mes.rendimento;
      const isProjecao = h_mes.isProjecao;
      const saldoMesAnterior = h_mes.saldoMesAnterior;
      const mesRealizado = (rendimentosRealizados[m] || 0) > 0;

      totaisAporteMes[m] += aporte;
      totaisSaqueMes[m] += saque;
      totaisRendimentoMes[m] += rendimentoDoMes;
      if (isProjecao) totaisRendimentoProjecaoMes[m] += rendimentoDoMes;

      if (saldoLocal !== 0 || aporte !== 0 || saque !== 0 || rendimentoDoMes !== 0) {
        const linhasRend = [
          { valor: aporte, texto: 'Aportes do mês' },
          { valor: -saque, texto: 'Saques do mês' }
        ];
        let txtRend = 'Rendimentos do mês';
        if (isProjecao) {
          txtRend += ` (Projetado: ${percStr})`;
        } else if (rendimentoDoMes !== 0 && saldoMesAnterior > 0) {
          const pct = ((rendimentoDoMes / saldoMesAnterior) * 100).toFixed(2).replace('.', ',');
          txtRend += ` (${pct}%)`;
        }
        linhasRend.push({ valor: rendimentoDoMes, texto: txtRend });
        linhasRend.push({ valor: saldoLocal, texto: 'Saldo acumulado' });

        let tit = `${local.nome || ''} - ${MESES[m - 1]}`;
        if (window.formatarLinhasTooltip) {
          const txtFormatado = window.formatarLinhasTooltip(linhasRend);
          if (txtFormatado) tit += '\n' + txtFormatado;
        } else {
          tit += `\nAportes do mês: ${BRL(aporte)}\nSaques do mês: ${BRL(saque)}\nRendimentos do mês: ${BRL(rendimentoDoMes)}\nSaldo acumulado: ${BRL(saldoLocal)}`;
        }

        const cellClass = `${isProjecao ? 'rend-projecao ' : ''}${mesRealizado ? 'pg-2 ' : ''}${classeValorRendimento(saldoLocal)}`.trim();
        const titAttr = window.escapeAttr ? window.escapeAttr(tit) : tit;
        h += `<td data-mes="${m}" class="rend-cell ${cellClass}" title="${titAttr}" onmouseenter="carregarTooltipRendimentos(this, ${local.id}, ${m})" onclick="abrirRendimentoLanc(${local.id},'${nomeSafe}',${m})">${BRL(saldoLocal)}</td>`;
      } else {
        h += `<td data-mes="${m}" class="rend-cell ${mesRealizado ? 'pg-2' : ''}" onclick="abrirRendimentoLanc(${local.id},'${nomeSafe}',${m})"><div class="rend-vazio">+</div></td>`;
      }
    }

    h += '</tr>';
  });

  h += '<tr class="tr-rend-rendimentos"><td class="cat-nome"><div class="cc"><span>Rendimentos</span></div></td>';
  let saldoAcumuladoRendimentos = 0;
  for (let m = 1; m <= 12; m++) {
    saldoAcumuladoRendimentos += totaisRendimentoMes[m];
    let tit = '';
    if (window.formatarLinhasTooltip) {
      tit = window.formatarLinhasTooltip([
        { valor: totaisRendimentoMes[m], texto: 'Total de rendimentos no mês' },
        { valor: saldoAcumuladoRendimentos, texto: 'Total acumulado de rendimentos' }
      ]);
    } else {
      tit = `Total de rendimentos no mês: ${BRL(totaisRendimentoMes[m])}\nTotal acumulado de rendimentos: ${BRL(saldoAcumuladoRendimentos)}`;
    }
    h += `<td class="td-num ${(rendimentosRealizados[m] || 0) > 0 ? 'pg-2 ' : ''}${classeValorRendimento(totaisRendimentoMes[m])}" title="${tit}">${totaisRendimentoMes[m] ? BRL(totaisRendimentoMes[m]) : ''}</td>`;
  }
  h += '</tr>';

  // Saldo: inclui rendimentos reais, mas exclui projeções
  h += '<tr class="tr-rend-normal"><td class="cat-nome"><div class="cc"><span>Saldo</span></div></td>';
  let saldoSemProjecoes = 0;
  for (let m = 1; m <= 12; m++) {
    saldoSemProjecoes += totaisAporteMes[m] + totaisRendimentoMes[m] - totaisRendimentoProjecaoMes[m] - totaisSaqueMes[m];
    let tit = '';
    if (window.formatarLinhasTooltip) {
      tit = window.formatarLinhasTooltip([
        { valor: saldoSemProjecoes, texto: 'Saldo com rendimentos reais (sem projeções)' }
      ]);
    } else {
      tit = `Saldo com rendimentos reais (sem projeções): ${BRL(saldoSemProjecoes)}`;
    }
    h += `<td class="td-num ${(rendimentosRealizados[m] || 0) > 0 ? 'pg-2 ' : ''}${classeValorRendimento(saldoSemProjecoes)}" title="${tit}">${saldoSemProjecoes ? BRL(saldoSemProjecoes) : ''}</td>`;
  }
  h += '</tr>';

  h += '<tr class="tr-rend-total"><td class="cat-nome"><div class="cc"><span>Saldo acumulado</span></div></td>';
  let saldoAcumuladoTotal = 0;
  for (let m = 1; m <= 12; m++) {
    saldoAcumuladoTotal += totaisAporteMes[m] + totaisRendimentoMes[m] - totaisSaqueMes[m];
    let tit = '';
    if (window.formatarLinhasTooltip) {
      tit = window.formatarLinhasTooltip([
        { valor: saldoAcumuladoTotal, texto: 'Saldo total no fim do mês' }
      ]);
    } else {
      tit = `Saldo total no fim do mês: ${BRL(saldoAcumuladoTotal)}`;
    }
    h += `<td class="td-num ${(rendimentosRealizados[m] || 0) > 0 ? 'pg-2 ' : ''}${classeValorRendimento(saldoAcumuladoTotal)}" title="${tit}">${saldoAcumuladoTotal ? BRL(saldoAcumuladoTotal) : ''}</td>`;
  }
  h += '</tr>';

  if (!locais.length) {
    h += '<tr><td colspan="13" style="padding:16px;text-align:center;color:var(--text-muted)">Nenhum local cadastrado. Use o botão <strong>+ Local</strong>.</td></tr>';
  }

  h += '</tbody></table>';
  tw.innerHTML = h;
  if(window.CF_AplicarResize) window.CF_AplicarResize();
}

function abrirRendimentoAdd() {
  const locais = dados.rendimentos_locais || [];
  if (!locais.length) {
    alert('Cadastre ao menos um local antes de lançar.');
    abrirRendimentoLocal();
    return;
  }

  const selLocal = document.getElementById('rendAddLocal');
  const selMes = document.getElementById('rendAddMes');
  selLocal.innerHTML = locais.map(l => `<option value="${l.id}">${l.nome}</option>`).join('');
  selMes.innerHTML =
    `<option value="0">— Todos os meses —</option>` +
    MESES.map((m, i) => `<option value="${i + 1}">${m}</option>`).join('');

  selMes.value = String(new Date().getMonth() + 1);
  document.getElementById('rendAddTipo').value = 'rendimento';
  document.getElementById('rendAddValor').value = '';
  const addIgnorarEl = document.getElementById('rendAddIgnorarReflexo');
  if (addIgnorarEl) addIgnorarEl.checked = false;
  atualizarReflexoRendimentoUi({
    infoId: 'rendAddReflexoInfo',
    boxId: 'rendAddIgnorarReflexoBox',
    checkId: 'rendAddIgnorarReflexo',
    localId: selLocal.value,
    tipo: 'rendimento',
  });
  abrirModal('ovRendAdd');
  setTimeout(() => document.getElementById('rendAddValor').focus(), 120);
}

function abrirRendimentoLoteLocal(localId) {
  abrirRendimentoAdd();
  setTimeout(() => {
    const selLocal = document.getElementById('rendAddLocal');
    const selMes = document.getElementById('rendAddMes');
    if (selLocal) selLocal.value = String(localId);
    if (selMes) selMes.value = '0';
    const tipo = document.getElementById('rendAddTipo')?.value || 'rendimento';
    atualizarReflexoRendimentoUi({
      infoId: 'rendAddReflexoInfo',
      boxId: 'rendAddIgnorarReflexoBox',
      checkId: 'rendAddIgnorarReflexo',
      localId,
      tipo,
    });
  }, 20);
}

function abrirRendimentoProjecao(localId, nome) {
  rendProjCtx = { local_id: localId, nome: nome || '' };
  const local = (dados.rendimentos_locais || []).find(l => l.id === localId);
  const taxaAtual = local ? local.projecao_taxa : null;

  document.getElementById('rendProjLocalId').value = localId;
  document.getElementById('rendProjSub').textContent = (nome || 'Local') + ' - lançamento percentual de rendimento em todos os meses';
  document.getElementById('rendProjPct').value = taxaAtual ? String(taxaAtual).replace('.', ',') : '1,00';
  abrirModal('ovRendProj');
  atualizarPreviewRendimentoProjecao();
  setTimeout(() => document.getElementById('rendProjPct').select(), 120);
}

function atualizarPreviewRendimentoProjecao() {
  const localId = parseInt(document.getElementById('rendProjLocalId').value || '0');
  const preview = document.getElementById('rendProjPreview');
  if (!localId || !preview) return;

  const percentual = parseVal(document.getElementById('rendProjPct').value);
  if (percentual === null || percentual <= 0) {
    preview.style.display = 'block';
    preview.innerHTML = 'Informe um percentual maior que zero para ver a projeção.';
    return;
  }

  const projecoes = calcularProjecoesRendimento(localId, percentual);
  if (!projecoes.length) {
    preview.style.display = 'block';
    preview.innerHTML = 'Nenhum mês com saldo suficiente para projetar.';
    return;
  }

  preview.style.display = 'block';
  preview.innerHTML = projecoes.map(item =>
    `<div>${MESES[item.mes - 1]}: ${BRL(item.valor)} sobre saldo de ${BRL(item.saldo_base)}</div>`
  ).join('');
}

async function salvarRendimentoAdd() {
  const local_id = parseInt(document.getElementById('rendAddLocal').value || '0');
  let tipo = document.getElementById('rendAddTipo').value;
  const mes = parseInt(document.getElementById('rendAddMes').value || '0');
  let valor = parseVal(document.getElementById('rendAddValor').value);
  const nota = '';
  const ignorar_reflexo = Boolean(document.getElementById('rendAddIgnorarReflexo')?.checked);

  if (!local_id) return alert('Selecione o local');
  if (valor === null) return alert('Informe o valor');
  // Normalização de sinais: saque aceita valor positivo ou negativo; aporte negativo vira saque.
  if (tipo === 'aporte' && valor !== null && valor < 0) {
    tipo = 'saque';
    valor = -valor;
  }
  if (tipo === 'saque') {
    if (valor === null || valor === 0) return alert('Informe um valor de saque (use positivo ou negativo)');
    if (valor < 0) valor = -valor;
  }

  try {
    if (mes === 0) {
      await safeApiCall('/api/rendimento/lancamento/lote', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ano, mes_inicio: 1, local_id, tipo, valor: valor || 0, nota, ignorar_reflexo }),
      }, 'Falha ao salvar em lote');
    } else {
      await safeApiCall('/api/rendimento/lancamento', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ano, mes, local_id, tipo, valor: valor || 0, nota, ignorar_reflexo }),
      }, 'Falha ao salvar');
    }
    fecharModal('ovRendAdd');
    await debouncedLoad();
    setView('rendimentos', false);
  } catch (error) {
    alert('Erro: ' + error.message);
  }
}

let draggedLocalId = null;

window.dragLocalStart = function(e, id) {
  draggedLocalId = id;
  e.dataTransfer.effectAllowed = 'move';
  e.currentTarget.classList.add('dragging');
};

window.dragLocalOver = function(e) {
  e.preventDefault();
  e.dataTransfer.dropEffect = 'move';
  const tr = e.currentTarget;
  if (tr && tr.tagName === 'TR') tr.classList.add('drag-over');
};

window.dragLocalLeave = function(e) {
  const tr = e.currentTarget;
  if (tr && tr.tagName === 'TR') tr.classList.remove('drag-over');
};

window.dropLocal = async function(e, targetId) {
  e.preventDefault();
  const tr = e.currentTarget;
  if (tr && tr.tagName === 'TR') tr.classList.remove('drag-over');
  
  if (!draggedLocalId || draggedLocalId === targetId) return;

  const locaisIds = dados.rendimentos_locais.map(l => l.id);
  const fromIndex = locaisIds.indexOf(draggedLocalId);
  const toIndex = locaisIds.indexOf(targetId);

  locaisIds.splice(fromIndex, 1);
  locaisIds.splice(toIndex, 0, draggedLocalId);

  try {
    await safeApiCall('/api/rendimentos/locais/reordenar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ordem_ids: locaisIds })
    });
    await debouncedLoad(); // Recarrega os dados e re-renderiza
  } catch (err) {
    alert('Erro ao reordenar locais: ' + err.message);
  }
};

window.carregarTooltipRendimentos = function(el, localId, mes) {
  const cacheKey = `rend_${localId}_${mes}`;
  const baseTit = el.getAttribute('title') || '';
  return carregarTooltipCompleto(el, cacheKey, async function() {
    const r = await fetch(`/api/rendimentos_detalhe/${ano}/${mes}/${localId}?_=${Date.now()}`, {
      cache: 'no-store',
      headers: {
        'Cache-Control': 'no-cache, no-store, must-revalidate',
        'Pragma': 'no-cache',
        'Expires': '0'
      }
    });
    const rows = await r.json();
    let novoTit = baseTit;
    if (rows && rows.length > 0) {
      let maxMod = null;
      let maxTime = 0;
      rows.forEach(r => {
        // Correção de conflito de variáveis e remoção de datas dinâmicas da API
        const dt = r.data_alteracao || r.created_at || r.data_criacao;
        if (dt) {
          const t = new Date(dt.replace(' ', 'T') + 'Z').getTime();
          if (t && t > maxTime) { maxTime = t; maxMod = dt; }
          else if (!maxTime && (!maxMod || dt > maxMod)) maxMod = dt;
        }
      });
      if (maxMod) {
        const tooltipSuffix = `\n\nÚltima alteração: ${formatarDataHoraBR(maxMod)}`;
        if (!novoTit.includes('Última alteração')) {
          novoTit += tooltipSuffix;
        }
      }
    }
    return novoTit;
  }, 'Erro ao carregar tooltip rendimento');
};

async function salvarRendimentoProjecao() {
  const local_id = parseInt(document.getElementById('rendProjLocalId').value || '0');
  const percentual = parseVal(document.getElementById('rendProjPct').value);
  if (!local_id) return alert('Local inválido');

  try {
    if (percentual === null || percentual <= 0) {
      if (!confirm('Deseja limpar a projeção de rendimentos para este local?')) return;
      await safeApiCall('/api/rendimento/projecao', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ local_id, taxa: null }),
      }, 'Falha ao limpar projeção.');
    } else {
      await safeApiCall('/api/rendimento/projecao', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ local_id, taxa: percentual }),
      }, 'Falha ao salvar projeção.');
    }
    fecharModal('ovRendProj');
    await debouncedLoad();
    setView('rendimentos', false);
  } catch (error) {
    alert('Erro: ' + error.message);
  }
}

async function apagarLancamentosRendimentoLocal(localId, nome) {
  const localNome = (nome || 'este local').trim();
  if (!localId) return;
  if (!confirm('Apagar todos os lançamentos de "' + localNome + '" neste ano?')) return;

  try {
    await safeApiCall('/api/rendimentos/' + ano + '/' + localId, { method: 'DELETE' }, 'Falha ao apagar lançamentos');
    await debouncedLoad();
    setView('rendimentos', false);
  } catch (error) {
    alert('Erro: ' + error.message);
  }
}

function popularSelectContaRendLocal(contaVinculadaId) {
  const sel = document.getElementById('rendLocalConta');
  const help = document.getElementById('rendLocalContaInfo');
  window.popularSelectContas(sel, contaVinculadaId, help);
}

function abrirRendimentoLocal() {
  document.getElementById('rendLocalId').value = '';
  document.getElementById('rendLocalNome').value = '';
  document.getElementById('rendLocalDelBtn').style.display = 'none';
  popularSelectContaRendLocal(null);
  abrirModal('ovRendLocal');
  setTimeout(() => document.getElementById('rendLocalNome').focus(), 120);
}

function editarRendimentoLocal(id, nome, contaVinculadaId) {
  document.getElementById('rendLocalId').value = id;
  document.getElementById('rendLocalNome').value = nome || '';
  document.getElementById('rendLocalDelBtn').style.display = 'inline-block';
  if (contaVinculadaId === undefined) {
    const local = (dados.rendimentos_locais || []).find(l => String(l.id) === String(id));
    contaVinculadaId = local ? local.conta_vinculada_id : null;
  }
  popularSelectContaRendLocal(contaVinculadaId);
  abrirModal('ovRendLocal');
  setTimeout(() => document.getElementById('rendLocalNome').focus(), 120);
}

async function salvarRendimentoLocal() {
  const id = parseInt(document.getElementById('rendLocalId').value || '0');
  const nome = (document.getElementById('rendLocalNome').value || '').trim();
  if (!nome) return alert('Informe o nome do local');
  const contaVal = document.getElementById('rendLocalConta')?.value || '';
  const conta_vinculada_id = contaVal ? parseInt(contaVal) : null;

  const url = id ? '/api/rendimento/local/' + id : '/api/rendimento/local';
  const method = id ? 'PUT' : 'POST';
  try {
    await safeApiCall(url, {
      method,
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ano, nome, conta_vinculada_id})
    }, 'Falha ao salvar local');
    fecharModal('ovRendLocal');
    await debouncedLoad();
    setView('rendimentos', false);
  } catch (error) {
    alert('Erro: ' + error.message);
  }
}

async function excluirRendimentoLocal(id, nome) {
  const localId = id !== undefined ? parseInt(id) : parseInt(document.getElementById('rendLocalId').value || '0');
  const localNome = nome || (document.getElementById('rendLocalNome').value || '').trim() || 'este local';
  if (!localId) return;
  if (!confirm('Excluir "' + localNome + '" e todos os seus lançamentos deste ano?')) return;
  try {
    await safeApiCall('/api/rendimento/local/' + localId, {method:'DELETE'}, 'Falha ao excluir local');
    const modalOpen = document.getElementById('ovRendLocal')?.classList.contains('ov-aberta');
    if (modalOpen) fecharModal('ovRendLocal');
    await debouncedLoad();
    setView('rendimentos', false);
  } catch (error) {
    alert('Erro: ' + error.message);
  }
}

function recalcularProjecaoModal(visiveis) {
  const { local_id, mes } = rendCtx;
  const local = (dados.rendimentos_locais || []).find(l => l.id === local_id);
  if (!local) return;

  const percStr = local.projecao_taxa ? String(local.projecao_taxa).replace('.', ',') + '%' : '';
  
  const { historico, taxaProjecao } = calcularSaldoAcumuladoLocal(local_id, mes, visiveis);
  const h_mes = historico[mes - 1];
  
  const qtdRendMes = visiveis.filter(r => r.tipo === 'rendimento').length;
  const projecaoCancelada = visiveis.find(r => r.tipo === 'rendimento' && r.valor === 0 && r.nota === 'Projeção cancelada');
  let valorProjetado = null;

  if (qtdRendMes === 0 && taxaProjecao > 0 && h_mes.saldo > 0) {
    valorProjetado = h_mes.rendimento;
  }

  const projInfoEl = document.getElementById('rendLancProjecaoInfo');
  if (projInfoEl) {
    if (projecaoCancelada) {
      // Mostrar opção de reativar projeção
      projInfoEl.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <span>Projeção cancelada para este mês</span>
          <button class="btn bs" onclick="reativarProjecaoMes()" title="Reativar projeção deste mês" style="background:var(--verde); color:white;">Reativar</button>
        </div>
        <div style="margin-top:4px; font-size:11px; opacity:0.8;">Clique em "Reativar" para restaurar a projeção automática.</div>
      `;
      projInfoEl.style.display = 'block';
    } else if (valorProjetado !== null && valorProjetado > 0) {
      projInfoEl.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <span>Rendimento projetado (${percStr}): <strong style="color:var(--text-main)">${BRL(valorProjetado)}</strong></span>
          <button class="btn-delete" onclick="removerProjecaoMes()" title="Remover projeção deste mês">${window.iconSVG('x', 'sm')}</button>
        </div>
        <div style="margin-top:4px; font-size:11px; opacity:0.8;">Qualquer lançamento de rendimento irá substituir esta projeção.</div>
      `;
      projInfoEl.style.display = 'block';
    } else {
      projInfoEl.style.display = 'none';
    }
  }
}

async function abrirRendimentoLanc(localId, localNome, mes) {
  const tit = localNome + ' - ' + MESES[mes - 1];
  rendCtx = { local_id: localId, mes, nome: localNome, tit };
  rendDeleteQueue = [];
  rendUndoManager.clear();
  document.getElementById('rendLancLocalId').value = localId;
  document.getElementById('rendLancMes').value = mes;
  document.getElementById('rendLancTit').textContent = tit;
  const tituloFormatado = window.formatBankIcons ? window.formatBankIcons(tit) : tit;
  document.getElementById('rendLancTit').innerHTML = tituloFormatado;
  const tipoEl = document.getElementById('rendLancTipo');
  if (!tipoEl) return;
  tipoEl.value = 'aporte';
  const valEl = document.getElementById('rendLancValor');
  if (valEl) valEl.value = '';
  const diffEl = document.getElementById('rendLancDiff');
  if (diffEl) diffEl.checked = true;
  const ignorarEl = document.getElementById('rendLancIgnorarReflexo');
  if (ignorarEl) ignorarEl.checked = false;

  const locked = typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado;
  tipoEl.disabled = locked;
  if (valEl) valEl.disabled = locked;
  if (diffEl) diffEl.disabled = locked;
  if (ignorarEl) ignorarEl.disabled = locked;
  atualizarRendLancDiffUi();
  const b1 = document.querySelector('button[onclick="salvarRendimentoLancamento()"]');
  const b2 = document.querySelector('button[onclick="salvarRendimentoLancamentoEFechar()"]');
  if (b1) b1.style.display = locked ? 'none' : 'inline-block';
  if (b2) b2.style.display = locked ? 'none' : 'inline-block';

  let projInfoEl = document.getElementById('rendLancProjecaoInfo');
  const headerEl = document.getElementById('rendLancHeader');
  if (!projInfoEl && headerEl) {
      projInfoEl = document.createElement('div');
      projInfoEl.id = 'rendLancProjecaoInfo';
      projInfoEl.style.cssText = 'display:none; background:var(--bg-linha-total-contas); color:var(--azul); border-radius:6px; padding:8px 10px; font-size:12px; margin-bottom:10px;';
      headerEl.parentNode.insertBefore(projInfoEl, headerEl.nextSibling);
  }
  if (projInfoEl) projInfoEl.style.display = 'none';

  const undoBtn = document.getElementById('rendBtnUndo');
  if (undoBtn) undoBtn.style.display = 'none';
  rendEditandoId = null;
  toggleEditUiRend(false);

  abrirModal('ovRendLanc');
  await carregarRendimentoDetalhe();
  setTimeout(() => document.getElementById('rendLancValor').focus(), 120);
}

async function desfazerRend() {
  await rendUndoManager.undo(async () => { await debouncedLoad(); setView('rendimentos', false); }, carregarRendimentoDetalhe);
}

async function carregarRendimentoDetalhe() {
  const { local_id, mes } = rendCtx || {};
  const el = document.getElementById('rendLancLista');
  if (!local_id || !mes || !el) return;

  try {
    const response = await safeApiCall('/api/rendimentos_detalhe/' + ano + '/' + mes + '/' + local_id + '?_=' + Date.now(), {}, 'Falha ao carregar');
    const rows = await response.json();
    
    const visiveis = rows.filter(r => !rendDeleteQueue.includes(r.id));
    recalcularProjecaoModal(visiveis);

    const { historico } = calcularSaldoAcumuladoLocal(local_id, mes, visiveis);
    const saldoMesAnterior = historico[mes - 1]?.saldoMesAnterior || 0;
    const totalMes = visiveis.reduce((s, r) => s + (r.tipo === 'saque' ? -(r.valor || 0) : (r.valor || 0)), 0);
    const total = arred2(saldoMesAnterior + totalMes);
    const tituloFormatado = window.formatBankIcons ? window.formatBankIcons(rendCtx.tit || '') : (rendCtx.tit || '');
    document.getElementById('rendLancTit').innerHTML = `${tituloFormatado} <span style="font-size:13px; font-weight:bold; color:${corValorRendimento(total, 'var(--azul)')}; background:var(--bg-linha-total-contas); padding:3px 8px; border-radius:12px; margin-left:6px; vertical-align:middle">${BRL(total)}</span>`;

    if (!visiveis.length) {
      el.innerHTML = '<p class="empty-state">Nenhum lançamento.</p>';
      return;
    }

    el.innerHTML = visiveis.map(row => {
      const tipoTxt = row.tipo === 'aporte' ? 'Aporte' : (row.tipo === 'saque' ? 'Saque' : 'Rendimento');
      const valor = row.valor || 0;
      let tipoColor = row.tipo === 'aporte' ? 'var(--azul)' : (row.tipo === 'saque' ? 'var(--vermelho)' : 'var(--text-main)');
      if (row.tipo === 'rendimento' && valor < 0) tipoColor = 'var(--vermelho)';
      const valorTxt = (row.tipo === 'saque' || valor < 0) ? `-${BRL(valor)}` : BRL(valor);
      const notaBase = formatarValorMonetario(row.nota);
      const semReflexoTag = row.ignorar_reflexo
        ? '<span style="font-size:11px;color:var(--text-muted);margin-left:4px">[Sem reflexo]</span>'
        : '';
      const notaExibicao = notaBase ? `${notaBase}${semReflexoTag}` : semReflexoTag.trim();
      const notaEscaped = (row.nota || '').replace(/'/g, "\\'").replace(/"/g, "&quot;");
      const locked = typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado;
      return buildRowDetalheHtml(`${tipoTxt}: ${valorTxt}`, tipoColor, notaExibicao, locked ? '' : `excluirRendimentoLancamento(${row.id})`, locked ? '' : `editarRend(${row.id}, '${row.tipo}', ${valor}, '${notaEscaped}', ${Boolean(row.ignorar_reflexo)})`, row.id);
    }).join('');
  } catch (error) {
    el.innerHTML = `<p style="color:var(--vermelho);font-size:12px;padding:6px 0">Erro: ${error.message}</p>`;
  }
}

async function salvarRendimentoLancamento() {
  if (typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) return alert('Este ano está travado. Desbloqueie para alterar.');
  const local_id = parseInt(document.getElementById('rendLancLocalId').value || '0');
  const mes = parseInt(document.getElementById('rendLancMes').value || '0');
  let tipo = document.getElementById('rendLancTipo').value;
  let valor = parseVal(document.getElementById('rendLancValor').value);
  const nota = rendEditandoId ? (rendOriginalData?.nota || '') : '';
  const diffEl = document.getElementById('rendLancDiff');
  if (!local_id || !mes) {
    alert('Local/mês inválido');
    return false;
  }
  if (valor === null && rendDeleteQueue.length === 0) {
      alert('Informe o valor');
      return false;
  }
  // Normalização de sinais: saque aceita valor positivo ou negativo (o saldo é
  // calculado como saldo + aporte - saque); aporte negativo vira saque.
  if (tipo === 'aporte' && valor !== null && valor < 0) {
      tipo = 'saque';
      valor = -valor;
  }
  if (tipo === 'saque') {
      if (valor === null || valor === 0) {
          alert('Informe um valor de saque (use positivo ou negativo)');
          return false;
      }
      if (valor < 0) valor = -valor;
  }

  try {
    if (valor !== null) {
      const valorLancamento = tipo === 'rendimento' && valor !== null && diffEl?.checked
        ? obterValorRendimentoPorDiferenca(local_id, mes, valor)
        : valor;
      const ignorarEl = document.getElementById('rendLancIgnorarReflexo');
      const ignorar_reflexo = Boolean(ignorarEl && ignorarEl.checked);
      const url = rendEditandoId ? '/api/rendimento/lancamento/' + rendEditandoId : '/api/rendimento/lancamento';
      const method = rendEditandoId ? 'PUT' : 'POST';
      const body = rendEditandoId 
          ? { tipo, valor: valorLancamento || 0, nota, ignorar_reflexo }
          : { ano, mes, local_id, tipo, valor: valorLancamento || 0, nota, ignorar_reflexo };
          
      await safeApiCall(url, { method, headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) }, 'Falha ao salvar');
      if (rendEditandoId) {
        rendUndoManager.push({ type: 'edit', url, oldBody: rendOriginalData });
      }
    }
    rendEditandoId = null;
    toggleEditUiRend(false);

    for (const id of rendDeleteQueue) {
      await fetch('/api/rendimento/lancamento/' + id, {method: 'DELETE'});
    }
    rendDeleteQueue = [];
    rendUndoManager.clear();

    const valInput = document.getElementById('rendLancValor');
    if (valInput) valInput.value = '';
    if (diffEl && !rendEditandoId) diffEl.checked = tipo === 'rendimento';
    const ignorarResetEl = document.getElementById('rendLancIgnorarReflexo');
    if (ignorarResetEl) ignorarResetEl.checked = false;
    atualizarRendLancDiffUi();
    await debouncedLoad();
    setView('rendimentos', false);
    await carregarRendimentoDetalhe();
    return true;
  } catch (error) {
    alert('Erro: ' + error.message);
    return false;
  }
}

async function salvarRendimentoLancamentoEFechar() {
  const valor = parseVal(document.getElementById('rendLancValor')?.value);

  if (valor !== null || rendDeleteQueue.length > 0) {
    const ok = await salvarRendimentoLancamento();
    if (ok) fecharModal('ovRendLanc');
  } else {
    fecharModal('ovRendLanc');
  }
}

async function fecharEefetivarRend() {
  if (rendDeleteQueue.length > 0) {
    for (const id of rendDeleteQueue) {
      await fetch('/api/rendimento/lancamento/' + id, {method: 'DELETE'});
    }
    rendDeleteQueue = [];
    rendUndoManager.clear();
    await debouncedLoad();
  }
  rendEditandoId = null;
  const ignorarEl = document.getElementById('rendLancIgnorarReflexo');
  if (ignorarEl) ignorarEl.checked = false;
  toggleEditUiRend(false);
  fecharModal('ovRendLanc');
}

function excluirRendimentoLancamento(lancamentoId) {
  if (typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) return alert('Este ano está travado.');
  rendDeleteQueue.push(lancamentoId);
  rendUndoManager.push({type: 'delete', id: lancamentoId});
  carregarRendimentoDetalhe();
}

async function reativarProjecaoMes() {
  if (typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) return alert('Este ano está travado. Desbloqueie para alterar.');
  const { local_id, mes } = rendCtx || {};
  if (!local_id || !mes) return;

  try {
    // Buscar e excluir o lançamento de "Projeção cancelada"
    const response = await safeApiCall('/api/rendimentos_detalhe/' + ano + '/' + mes + '/' + local_id + '?_=' + Date.now(), {}, 'Falha ao carregar');
    const rows = await response.json();
    
    const projecaoCancelada = rows.find(r => r.tipo === 'rendimento' && r.valor === 0 && r.nota === 'Projeção cancelada');
    if (projecaoCancelada) {
      await fetch('/api/rendimento/lancamento/' + projecaoCancelada.id, {method: 'DELETE'});
      
      rendUndoManager.push({
        type: 'reactivate_projection',
        id: projecaoCancelada.id,
        local_id,
        mes,
        ano
      });
      
      await debouncedLoad();
      setView('rendimentos', false);
      await carregarRendimentoDetalhe();
    }
  } catch (error) {
    alert('Erro: ' + error.message);
  }
}

async function removerProjecaoMes() {
  if (typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) return alert('Este ano está travado. Desbloqueie para alterar.');
  const { local_id, mes } = rendCtx || {};
  if (!local_id || !mes) return;

  try {
    const response = await safeApiCall('/api/rendimento/lancamento', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ano, mes, local_id, tipo: 'rendimento', valor: 0, nota: 'Projeção cancelada' })
    }, 'Falha ao remover projeção');

    const responseData = await response.json();
    if (responseData.ok && responseData.id) {
      rendUndoManager.push({
        type: 'remove_projection',
        id: responseData.id,
        local_id,
        mes,
        ano
      });
    }

    for (const id of rendDeleteQueue) {
      await fetch('/api/rendimento/lancamento/' + id, {method: 'DELETE'});
    }
    rendDeleteQueue = [];

    await debouncedLoad();
    setView('rendimentos', false);
    await carregarRendimentoDetalhe();
  } catch (error) {
    alert('Erro: ' + error.message);
  }
}
