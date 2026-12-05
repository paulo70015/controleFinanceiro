"""
Testes de CRUD de Despesas: criacao, edicao, exclusao e lote.
"""

import pytest
from playwright.sync_api import Page, expect

from test_browser.helpers import (
    wait_for_load,
    wait_for_table,
    fill_input,
    select_option,
    criar_categoria,
    criar_despesa,
    get_table_data,
    modal_should_be_visible,
    modal_should_be_hidden,
)


@pytest.fixture(autouse=True)
def setup_categoria(page: Page):
    dados = get_table_data(page)
    tem_cat = any("Alimentacao" in (row[0] or "") for row in dados)
    if not tem_cat:
        criar_categoria(page, "Alimentacao")


class TestCriarDespesa:
    def test_abrir_modal_despesa(self, page: Page):
        page.click('button:has-text("+ Despesa")')
        modal_should_be_visible(page, "ovD")

    def test_fechar_modal_despesa_cancelar(self, page: Page):
        page.click('button:has-text("+ Despesa")')
        page.wait_for_selector("#ovD.show")
        page.click("#ovD button:has-text('Cancelar')")
        wait_for_load(page)
        modal_should_be_hidden(page, "ovD")

    def test_criar_despesa_simples(self, page: Page):
        criar_despesa(page, "Alimentacao", 1, "150,00", "Supermercado")
        wait_for_table(page)
        dados = get_table_data(page)
        assert any("Alimentacao" in (row[0] or "") for row in dados), \
            "Categoria Alimentacao nao encontrada"

    def test_criar_despesa_cartao(self, page: Page):
        dados = get_table_data(page)
        if not any("OutrosTest" in (row[0] or "") for row in dados):
            criar_categoria(page, "OutrosTest", permite_multiplos=True)
        page.click('button:has-text("+ Despesa")')
        page.wait_for_selector("#ovD.show")
        select_option(page, "#dC", "OutrosTest")
        select_option(page, "#dM", "2")
        fill_input(page, "#dV", "200,00")
        fill_input(page, "#dN", "Cartao credito")
        page.check("#dIgnorar")
        page.click("#ovD button:has-text('Salvar')")
        wait_for_load(page)
        modal_should_be_hidden(page, "ovD")

    def test_validacao_campos_obrigatorios(self, page: Page):
        page.click('button:has-text("+ Despesa")')
        page.wait_for_selector("#ovD.show")
        select_option(page, "#dC", "Alimentacao")
        select_option(page, "#dM", "1")
        # Nao preenche valor nem nota

        dialog_msg = [None]

        def handle_dialog(dialog):
            dialog_msg[0] = dialog.message
            dialog.accept()

        page.on("dialog", handle_dialog)
        page.click("#ovD button:has-text('Salvar')")
        page.wait_for_timeout(500)
        assert dialog_msg[0] is not None, "Esperado alerta de validacao"
        assert "valor" in dialog_msg[0].lower() or "nota" in dialog_msg[0].lower()


class TestEditarDespesa:
    def test_abrir_detalhe_clicando_celula(self, page: Page):
        criar_despesa(page, "Alimentacao", 3, "300,00", "Teste edicao")
        wait_for_table(page)
        dados = get_table_data(page)
        linha_idx = _encontrar_indice(dados, "Alimentacao")
        assert linha_idx is not None
        page.click(f"#tw table tbody tr:nth-child({linha_idx + 1}) td:nth-child(4)")
        page.wait_for_selector("#ovDet.show", timeout=3000)
        modal_should_be_visible(page, "ovDet")

    def test_editar_valor_despesa(self, page: Page):
        # Categoria simples (valor único) abre diretamente em modo de edição com foco em #aV
        criar_despesa(page, "Alimentacao", 4, "100,00", "Antes edicao")
        wait_for_table(page)
        dados = get_table_data(page)
        linha_idx = _encontrar_indice(dados, "Alimentacao")
        assert linha_idx is not None
        page.click(f"#tw table tbody tr:nth-child({linha_idx + 1}) td:nth-child(5)")
        page.wait_for_selector("#ovDet.show", timeout=3000)

        btn_add = page.locator('#ovDet button[onclick="addLanc()"]')
        btn_close = page.locator('#ovDet button[onclick="addLancEFechar()"]')
        expect(btn_add).to_be_hidden()
        expect(btn_close).to_have_text("Alterar e fechar")
        expect(page.locator("#detMesContainer")).to_be_hidden()
        expect(page.locator("#detBtnCancelarEdicao")).to_be_hidden()
        expect(page.locator("#detIgnorarContainer")).to_be_hidden()
        expect(page.locator("#aV")).to_have_value("100,00")
        expect(page.locator("#aN")).to_have_value("Antes edicao")

        fill_input(page, "#aV", "250,00")
        btn_close.click()
        wait_for_load(page)
        modal_should_be_hidden(page, "ovDet")

    def test_editar_valor_despesa_multiplos(self, page: Page):
        # Categoria com múltiplos lançamentos mantém lista + botão + Lançar -> Alterar
        dados = get_table_data(page)
        if not any("CartaoEditTest" in (row[0] or "") for row in dados):
            criar_categoria(page, "CartaoEditTest", is_cartao=True)
        criar_despesa(page, "CartaoEditTest", 4, "100,00", "Antes edicao")
        wait_for_table(page)
        dados = get_table_data(page)
        linha_idx = _encontrar_indice(dados, "CartaoEditTest")
        assert linha_idx is not None
        page.click(f"#tw table tbody tr:nth-child({linha_idx + 1}) td:nth-child(5)")
        page.wait_for_selector("#ovDet.show", timeout=3000)

        btn_add = page.locator('#ovDet button[onclick="addLanc()"]')
        btn_close = page.locator('#ovDet button[onclick="addLancEFechar()"]')
        # Cartão com 1 lançamento já abre em modo de edição direto
        expect(btn_add).to_have_text("Alterar")
        expect(btn_close).to_have_text("Alterar e fechar")
        expect(page.locator("#aV")).to_have_value("100,00")

        fill_input(page, "#aV", "250,00")
        btn_add.click()
        wait_for_load(page)

        expect(btn_add).to_have_text("+ Lançar")
        expect(btn_close).to_have_text("Salvar e fechar")

        page.click('#ovDet button:has-text("Fechar")')
        wait_for_load(page)
        modal_should_be_hidden(page, "ovDet")

    def test_cartao_lancar_segundo_item_saindo_da_edicao(self, page: Page):
        # Cartão com 1 item abre em edição, mas botão "+ Novo lançamento" libera inserção do 2º item
        dados = get_table_data(page)
        if not any("CartaoMultiTest" in (row[0] or "") for row in dados):
            criar_categoria(page, "CartaoMultiTest", is_cartao=True)
        criar_despesa(page, "CartaoMultiTest", 6, "100,00", "Fatura base")
        wait_for_table(page)
        dados = get_table_data(page)
        linha_idx = _encontrar_indice(dados, "CartaoMultiTest")
        assert linha_idx is not None

        page.click(f"#tw table tbody tr:nth-child({linha_idx + 1}) td:nth-child(7)")
        page.wait_for_selector("#ovDet.show", timeout=3000)

        btn_add = page.locator('#ovDet button[onclick="addLanc()"]')
        btn_close = page.locator('#ovDet button[onclick="addLancEFechar()"]')
        btn_novo = page.locator("#detBtnCancelarEdicao")

        # Abre em edição do único item, exibindo o botão para inserir novo lançamento
        expect(btn_add).to_have_text("Alterar")
        expect(btn_novo).to_be_visible()

        btn_novo.click()
        expect(page.locator("#detMesContainer")).to_be_hidden()
        expect(btn_novo).to_be_hidden()
        expect(page.locator("#aV")).to_have_value("")
        expect(page.locator("#aN")).to_have_value("")
        expect(btn_add).to_have_text("+ Lançar")
        expect(btn_close).to_have_text("Salvar e fechar")

        fill_input(page, "#aV", "50,00")
        fill_input(page, "#aN", "Extra cartao")
        btn_add.click()
        wait_for_load(page)

        expect(page.locator("#detL .di")).to_have_count(2)
        expect(page.locator("#detTotal")).to_contain_text("150,00")

        page.click('#ovDet button:has-text("Fechar")')
        wait_for_load(page)
        modal_should_be_hidden(page, "ovDet")

    def test_cancelar_edicao_categoria_multiplos(self, page: Page):
        # Em categoria com múltiplos (ex: Outros), clicar no lápis permite sair da edição sem salvar
        dados = get_table_data(page)
        if not any("OutrosCancelTest" in (row[0] or "") for row in dados):
            criar_categoria(page, "OutrosCancelTest", permite_multiplos=True)
        criar_despesa(page, "OutrosCancelTest", 7, "80,00", "Item original")
        wait_for_table(page)
        dados = get_table_data(page)
        linha_idx = _encontrar_indice(dados, "OutrosCancelTest")
        assert linha_idx is not None

        page.click(f"#tw table tbody tr:nth-child({linha_idx + 1}) td:nth-child(8)")
        page.wait_for_selector("#ovDet.show", timeout=3000)

        btn_add = page.locator('#ovDet button[onclick="addLanc()"]')
        expect(btn_add).to_have_text("+ Lançar")

        page.locator("#detL .btn-edit").first.click()
        expect(btn_add).to_have_text("Alterar")
        expect(page.locator("#detBtnCancelarEdicao")).to_be_visible()

        page.locator("#detBtnCancelarEdicao").click()
        expect(page.locator("#detMesContainer")).to_be_hidden()
        expect(page.locator("#detBtnCancelarEdicao")).to_be_hidden()
        expect(page.locator("#aV")).to_have_value("")
        expect(btn_add).to_have_text("+ Lançar")

        page.click('#ovDet button:has-text("Fechar")')
        wait_for_load(page)
        modal_should_be_hidden(page, "ovDet")


class TestExcluirDespesa:
    def test_excluir_despesa_modal(self, page: Page):
        criar_despesa(page, "Alimentacao", 5, "50,00", "Para excluir")
        wait_for_table(page)
        dados = get_table_data(page)
        linha_idx = _encontrar_indice(dados, "Alimentacao")
        assert linha_idx is not None
        page.click(f"#tw table tbody tr:nth-child({linha_idx + 1}) td:nth-child(6)")
        page.wait_for_selector("#ovDet.show", timeout=3000)
        btn_excluir = page.locator("#detBtnExcluirUnico")
        expect(btn_excluir).to_be_visible()
        btn_excluir.click()
        wait_for_load(page)
        modal_should_be_hidden(page, "ovDet")


class TestLoteLancamentos:
    def test_abrir_modal_lote(self, page: Page):
        # Garante que existe categoria para o kebab aparecer
        criar_categoria(page, "LoteTestCat")
        wait_for_table(page)

        # Abre o kebab menu da categoria (o link fica dentro do dropdown)
        kebabs = page.locator("#tw .btn-kebab")
        assert kebabs.count() > 0, "Nenhum menu kebab encontrado"
        kebabs.first.click(force=True)
        page.wait_for_selector(".dropdown-content.show", timeout=3000)

        link_lote = page.locator(".dropdown-content.show a:has-text('Lançar todos os meses')")
        assert link_lote.count() > 0, "Link de lote nao disponivel"
        link_lote.first.click(force=True)
        page.wait_for_selector("#ovLote.show", timeout=3000)
        modal_should_be_visible(page, "ovLote")

    def test_criar_lote_despesas(self, page: Page):
        criar_categoria(page, "LoteTestCat2")
        wait_for_table(page)

        kebabs = page.locator("#tw .btn-kebab")
        assert kebabs.count() > 0, "Nenhum menu kebab encontrado"
        kebabs.first.click(force=True)
        page.wait_for_selector(".dropdown-content.show", timeout=3000)

        link_lote = page.locator(".dropdown-content.show a:has-text('Lançar todos os meses')")
        assert link_lote.count() > 0, "Link de lote nao disponivel"
        link_lote.first.click(force=True)
        page.wait_for_selector("#ovLote.show", timeout=3000)
        fill_input(page, "#ltV", "100,00")
        fill_input(page, "#ltN", "Lote teste")
        page.wait_for_selector("#ltPreview[style*='block']", timeout=3000)
        page.click('#ovLote button:has-text("Salvar Lote")')
        wait_for_load(page)
        modal_should_be_hidden(page, "ovLote")


def _encontrar_indice(dados, nome):
    for i, row in enumerate(dados):
        if row and nome in (row[0] or ""):
            return i
    return None
