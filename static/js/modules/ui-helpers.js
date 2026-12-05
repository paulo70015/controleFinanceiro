/* ========================================= */
/* ÍCONES — Helper centralizado (DRY)        */
/* ========================================= */
window.iconSVG = function(name, size) {
  var cls = 'icon';
  if (size === 'sm') cls = 'icon icon-sm';
  else if (size === 'lg') cls = 'icon icon-lg';
  else if (size === 'xl') cls = 'icon icon-xl';
  return '<svg class="' + cls + '" aria-hidden="true"><use href="/static/icons/sprite.svg#icon-' + name + '"></use></svg>';
};

window.stripHtml = function(html) {
  var doc = new DOMParser().parseFromString(html, 'text/html');
  return doc.body.textContent || '';
};

window.BANK_ICONS_CFG = {
  '[BB]': { label: 'BB', bg: '#F9D342', color: '#003DA5', title: 'Banco do Brasil' },
  '[CX]': { label: 'CX', bg: '#005CA9', color: '#F28E13', title: 'Caixa Econômica' },
  '[NU]': { label: 'NU', bg: '#8A05BE', color: '#FFF', title: 'Nubank' }
};

window.popularSelectContas = function(selectEl, contaVinculadaId, helpEl) {
  if (!selectEl) return;
  selectEl.innerHTML = '<option value="">— Sem vínculo de conta —</option>';
  (window.dados?.contas || []).forEach(c => {
    const opt = document.createElement('option');
    opt.value = c.id;
    opt.textContent = '❖ ' + c.nome;
    if (contaVinculadaId && String(c.id) === String(contaVinculadaId)) opt.selected = true;
    selectEl.appendChild(opt);
  });
  if (helpEl) {
    helpEl.style.display = selectEl.value ? 'block' : 'none';
    selectEl.addEventListener('change', function _toggleHelp() {
      helpEl.style.display = selectEl.value ? 'block' : 'none';
    });
  }
};

window.escapeHtml = function(text) {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
};

window.escapeAttr = window.escapeHtml;

window.escapeJsSingleQuoted = function(text) {
  return String(text ?? '')
    .replace(/\\/g, '\\\\')
    .replace(/'/g, "\\'")
    .replace(/\r/g, '\\r')
    .replace(/\n/g, '\\n')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029');
};

window.formatBankIcons = function(text) {
  if (typeof text !== 'string' || !text.includes('[')) return text;
  
  let newText = text;
  for (const [tag, b] of Object.entries(window.BANK_ICONS_CFG)) {
    const regex = new RegExp(tag.replace(/\[/g, '\\[').replace(/\]/g, '\\]'), 'gi');
    if (regex.test(newText)) {
      const badge = `<span style="display:inline-flex; align-items:center; justify-content:center; background:${b.bg}; color:${b.color}; font-size:10px; font-weight:900; width:22px; height:14px; border-radius:3px; vertical-align:middle; margin:0 3px; line-height:1; transform:translateY(-1px);" title="${b.title}">${b.label}</span>`;
      newText = newText.replace(regex, badge);
    }
  }
  return newText;
};

window.formatBankIconsSafe = function(text) {
  const escaped = window.escapeHtml ? window.escapeHtml(text) : String(text ?? '');
  return window.formatBankIcons ? window.formatBankIcons(escaped) : escaped;
};

window.injectBankSelector = function(inputId) {
  const input = document.getElementById(inputId);
  if (!input || input.dataset.hasBankSelector) return;
  
  const container = document.createElement('div');
  container.className = 'bank-selector-container';
  container.style.cssText = 'display:flex; gap:6px; margin-top:4px; margin-bottom:8px;';
  
  for (const [tag, b] of Object.entries(window.BANK_ICONS_CFG)) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.innerHTML = b.label;
    btn.title = `Adicionar ícone ${b.label}`;
    btn.style.cssText = `background:${b.bg}; color:${b.color}; border:none; border-radius:4px; padding:2px 6px; font-size:11px; font-weight:bold; cursor:pointer; transition: opacity 0.2s;`;
    btn.onmouseover = () => btn.style.opacity = '0.8';
    btn.onmouseout = () => btn.style.opacity = '1';
    btn.onclick = (e) => {
      e.preventDefault();
      input.value = (input.value + ' ' + tag).trim();
      input.focus();
    };
    container.appendChild(btn);
  }
  
  input.parentNode.insertBefore(container, input.nextSibling);
  input.dataset.hasBankSelector = 'true';
};

function buildRowDetalheHtml(valStr, color, text, btnAction, btnEditAction = '', itemId = '') {
  const formattedText = window.formatBankIcons ? window.formatBankIcons(text) : text;
  const attrId = itemId !== '' && itemId !== null && itemId !== undefined ? ` data-item-id="${itemId}"` : '';
  return `<div class="di"${attrId}>
    <div class="di-texts">
      <span class="di-val" style="color:${color}">${valStr}</span>
      ${formattedText ? `<span class="di-desc">${formattedText}</span>` : ''}
    </div>
    ${btnEditAction ? `<button class="btn-edit" onclick="${btnEditAction}" title="Editar">${window.iconSVG('pencil', 'sm')}</button>` : ''}
    ${btnAction ? `<button class="btn-delete" onclick="${btnAction}" title="Excluir">${window.iconSVG('trash-2', 'sm')}</button>` : ''}
  </div>`;
}

function fecharMenusKebab() {
  // Se temos um menu transportado para o body, nós o devolvemos para a tabela primeiro
  if (window._activeKebab) {
    const { menu, parent, nextSibling, btn } = window._activeKebab;
    menu.classList.remove('show');
    menu.style.position = '';
    menu.style.top = '';
    menu.style.left = '';
    menu.style.bottom = '';
    menu.style.zIndex = '';
    if (btn) btn.classList.remove('menu-open');
    
    if (parent && document.body.contains(parent)) parent.insertBefore(menu, nextSibling);
    else menu.remove();
    
    window._activeKebab = null;
  }

  document.querySelectorAll('.dropdown-content.show').forEach(el => {
    el.classList.remove('show');
    el.style.position = '';
    el.style.top = '';
    el.style.left = '';
    el.style.bottom = '';
  });
}

window.toggleCatMenu = function(e) {
  e.preventDefault();
  e.stopPropagation();
  const btn = e.currentTarget;
  
  // Se o botão clicado for o que já está aberto, apenas fechamos
  if (btn.classList.contains('menu-open')) {
    fecharMenusKebab();
    return;
  }
  
  fecharMenusKebab();
  
  const menu = btn.parentElement.querySelector('.dropdown-content');
  if (!menu) return;

  // Armazenamos a referência original antes de teleportá-lo para o body
  window._activeKebab = {
    menu: menu,
    parent: btn.parentElement,
    nextSibling: menu.nextSibling,
    btn: btn
  };
  
  // O pulo do gato: mover para o body quebra qualquer restrição de tabela ou rolagem
  document.body.appendChild(menu);
  btn.classList.add('menu-open');
  
  const rect = btn.getBoundingClientRect();
  menu.style.position = 'fixed';
  menu.style.zIndex = '999999';
    
  const spaceBelow = window.innerHeight - rect.bottom;
  if (spaceBelow < 150) {
    menu.style.top = 'auto';
    menu.style.bottom = (window.innerHeight - rect.top + 4) + 'px';
  } else {
    menu.style.bottom = 'auto';
    menu.style.top = (rect.bottom + 4) + 'px';
  }
    
  let leftPos = rect.left;
  if (leftPos + 220 > window.innerWidth) leftPos = window.innerWidth - 230;
  menu.style.left = leftPos + 'px';
    
  menu.classList.add('show');
};

document.addEventListener('click', function(e) {
  if (!e.target.matches('.btn-kebab')) fecharMenusKebab();
});

window.addEventListener('scroll', function(e) {
  if (e.target.closest && e.target.closest('.dropdown-content')) return;
  fecharMenusKebab();
}, true);

// Utilitário DRY para gerar o Kebab Menu dinamicamente
window.buildKebabMenuHtml = function(linksHtml, dragHandle = false) {
  let h = `<div class="cat-actions-menu">
    <button class="eb btn-kebab" onclick="toggleCatMenu(event)" title="Opções">⋮</button>
    <div class="dropdown-content">${linksHtml}</div>
  </div>`;
  if (dragHandle) h += `<span class="drag-handle" title="Arrastar para reordenar">&#8801;</span>`;
  return `<div class="cc-actions">${h}</div>`;
};

function debounce(func, wait) {
  let timeout;
  return function executedFunction(...args) {
    const later = () => {
      clearTimeout(timeout);
      func(...args);
    };
    clearTimeout(timeout);
    timeout = setTimeout(later, wait);
  };
}

// Guarda contra dupla submissão (DRY — usado por salvarD, salvarR, addLanc, addLancEFechar, salvarLote)
function criarGuardaSubmit() {
  let _submitting = false;
  let _btn = null;
  let _originalHTML = '';
  let _loadingHTML = '';
  return {
    iniciar(buttonSelector, loadingText) {
      if (_submitting) return false;
      _submitting = true;
      _btn = document.querySelector(buttonSelector);
      if (_btn) {
        _originalHTML = _btn.innerHTML;
        _btn.disabled = true;
        _btn.textContent = loadingText || 'Salvando...';
        _loadingHTML = _btn.innerHTML;
      }
      return true;
    },
    finalizar() {
      _submitting = false;
      if (_btn) {
        _btn.disabled = false;
        if (_btn.innerHTML === _loadingHTML) {
          _btn.innerHTML = _originalHTML;
        }
      }
    }
  };
}

const tooltipCache = new Map();
const tooltipInflight = new Map();
let tooltipRequestSeq = 0;
const TOOLTIP_CACHE_MAX = 500;

function limparCacheTooltip() {
  tooltipCache.clear();
  tooltipInflight.clear();
}

async function carregarTooltipCompleto(el, cacheKey, buildTooltip, errorMessage = 'Erro ao carregar tooltip') {
  if (!el || !cacheKey || typeof buildTooltip !== 'function') return;

  if (el.dataset.tooltipLoadedKey === cacheKey) return;

  const cached = tooltipCache.get(cacheKey);
  if (cached) {
    el.setAttribute('title', window.stripHtml ? window.stripHtml(cached) : cached);
    el.dataset.tooltipLoadedKey = cacheKey;
    return cached;
  }

  const requestId = String(++tooltipRequestSeq);
  el.dataset.tooltipRequestId = requestId;

  try {
    let promise = tooltipInflight.get(cacheKey);
    if (!promise) {
      promise = Promise.resolve()
        .then(buildTooltip)
        .then(tooltip => {
          if (tooltip) {
            const clean = window.stripHtml ? window.stripHtml(tooltip) : tooltip;
            if (tooltipCache.size >= TOOLTIP_CACHE_MAX) {
              const firstKey = tooltipCache.keys().next().value;
              tooltipCache.delete(firstKey);
            }
            tooltipCache.set(cacheKey, clean);
          }
          return tooltip;
        })
        .finally(() => tooltipInflight.delete(cacheKey));
      tooltipInflight.set(cacheKey, promise);
    }

    const tooltip = await promise;
    if (el.dataset.tooltipRequestId !== requestId || !tooltip) return tooltip;

    el.setAttribute('title', window.stripHtml ? window.stripHtml(tooltip) : tooltip);
    el.dataset.tooltipLoadedKey = cacheKey;
    return tooltip;
  } catch(e) {
    console.error(errorMessage, e);
  }
}

window.iniciarEdicaoInline = function(config) {
  if (config.checkLock !== false && typeof isAnoBloqueado !== 'undefined' && isAnoBloqueado) {
    alert('Este ano está travado. Desbloqueie primeiro para editar.');
    return;
  }

  if (typeof config.onInit === 'function') {
    config.onInit();
  }

  if (Array.isArray(config.campos)) {
    config.campos.forEach(campo => {
      const el = document.getElementById(campo.id);
      if (el) {
        if (campo.type === 'checkbox') {
          el.checked = !!campo.valor;
        } else {
          const val = (campo.valor !== undefined && campo.valor !== null) ? campo.valor : '';
          el.value = typeof campo.formatar === 'function' ? campo.formatar(val) : val;
        }
      }
    });
  }

  if (typeof config.toggleFn === 'function') {
    config.toggleFn(true);
  }

  if (config.focusId) {
    if (typeof focarCampo === 'function') {
      focarCampo(config.focusId);
    } else {
      const focusEl = document.getElementById(config.focusId);
      if (focusEl) focusEl.focus();
    }
  }
};

window.atualizarUiEdicaoModal = function({
  isEdit,
  btnSaveSelector,
  btnSaveCloseSelector,
  btnCancelId,
  mostrarCancel = isEdit,
  permiteMultiplos = true
}) {
  const b1 = btnSaveSelector ? document.querySelector(btnSaveSelector) : null;
  const b2 = btnSaveCloseSelector ? document.querySelector(btnSaveCloseSelector) : null;
  if (b1) b1.textContent = isEdit ? 'Alterar' : '+ Lançar';
  if (b2) b2.textContent = isEdit ? 'Alterar e fechar' : 'Salvar e fechar';
  if (btnCancelId) {
    const btnCancel = document.getElementById(btnCancelId);
    if (btnCancel) {
      btnCancel.style.display = mostrarCancel ? 'inline-flex' : 'none';
      btnCancel.classList.toggle('bv', permiteMultiplos);
      const icon = typeof window.iconSVG === 'function'
        ? window.iconSVG(permiteMultiplos ? 'plus' : 'x', 'sm')
        : '';
      btnCancel.innerHTML = permiteMultiplos
        ? `${icon} Novo`
        : `${icon} Cancelar edição`;
      btnCancel.title = permiteMultiplos
        ? 'Sair da edição e inserir novo lançamento'
        : 'Cancelar edição';
    }
  }
};

window.cancelarEdicaoInline = function(config) {
  if (typeof config.onReset === 'function') {
    config.onReset();
  }

  if (Array.isArray(config.campos)) {
    config.campos.forEach(campo => {
      const el = document.getElementById(campo.id);
      if (!el) return;
      if (campo.type === 'checkbox') {
        el.checked = Boolean(campo.valor);
      } else {
        el.value = (campo.valor !== undefined && campo.valor !== null) ? campo.valor : '';
      }
    });
  }

  if (typeof config.toggleFn === 'function') {
    config.toggleFn(false);
  }

  if (typeof config.afterReset === 'function') {
    config.afterReset();
  }

  if (config.focar !== false && config.focusId) {
    const focusEl = document.getElementById(config.focusId);
    if (focusEl && !focusEl.disabled) focusEl.focus();
  }
};
