"""Testes de regressão: cada um reproduz um bug encontrado na bateria de testes."""
import json

import numpy as np
import pytest

import arquivos
import atalhos
from audio import bytes_decodificados, validar_corte


# ----- .exe numa pasta sem permissão de escrita (ex.: C:\Program Files) ---------------
# Antes: PASTA_SONS.mkdir() levantava PermissionError e o app nem abria.

def test_dados_vao_para_alternativa_sem_permissao(tmp_path, monkeypatch):
    app = tmp_path / "Program Files" / "MeuSoundpad"
    app.mkdir(parents=True)
    alternativa = tmp_path / "AppData" / "MeuSoundpad"
    monkeypatch.setattr(arquivos, "_pode_escrever", lambda p: p != app)
    assert arquivos.escolher_pasta_dados(app, alternativa) == alternativa
    assert alternativa.is_dir()


def test_dados_ficam_ao_lado_do_app_quando_da(tmp_path):
    assert arquivos.escolher_pasta_dados(tmp_path, tmp_path / "outra") == tmp_path


# ----- config.json estragado ---------------------------------------------------------
# Antes: um config.json com "[]" derrubava o app (list não tem setdefault); um JSON
# quebrado era trocado em silêncio pelo padrão e o próximo salvamento apagava todos os
# atalhos do usuário, sem cópia.

def test_config_quebrado_e_guardado_antes_de_voltar_ao_padrao(tmp_path):
    arq = tmp_path / "config.json"
    arq.write_text('{"atalhos": {"a.wav": "ctrl+1"', encoding="utf-8")   # cortado no meio
    cfg = arquivos.ler_config(arq)
    assert cfg["atalhos"] == {}
    copia = tmp_path / "config.json.corrompido"
    assert copia.read_text(encoding="utf-8").startswith('{"atalhos"')


@pytest.mark.parametrize("conteudo", ["[]", "42", "null", '"texto"'])
def test_config_que_nao_e_objeto_nao_derruba(tmp_path, conteudo):
    arq = tmp_path / "config.json"
    arq.write_text(conteudo, encoding="utf-8")
    cfg = arquivos.ler_config(arq)
    assert cfg["atalhos"] == {} and cfg["desativados"] == [] and cfg["atalho_parar"] == ""


def test_config_com_tipos_errados_e_limpo(tmp_path):
    arq = tmp_path / "config.json"
    arq.write_text(json.dumps({
        "atalhos": {"a.wav": "ctrl+1", "b.wav": 5, "c.wav": None},
        "atalho_parar": ["esc"],
        "volumes": {"a.wav": 150, "b.wav": "alto", "c.wav": 999, "d.wav": True},
        "cortes": {"a.wav": {"inicio": 1, "fim": 0, "loop": True}, "b.wav": "x",
                   "c.wav": {"inicio": -3, "fim": "y"}},
        "desativados": ["a.wav", 3],
        "volume_mic": "muito", "ouvir": "sim", "ao_repetir": "Banana",
        "saida_mic": "CABLE Input", "tutorial_visto": True,
    }), encoding="utf-8")
    cfg = arquivos.ler_config(arq)
    assert cfg["atalhos"] == {"a.wav": "ctrl+1"}
    assert cfg["atalho_parar"] == ""
    assert cfg["volumes"] == {"a.wav": 150, "c.wav": 200}            # 999 vira o máximo
    assert cfg["cortes"] == {"a.wav": {"inicio": 1.0, "fim": 0.0, "loop": True}}
    assert cfg["desativados"] == ["a.wav"]
    for chave in ("volume_mic", "ouvir", "ao_repetir"):
        assert chave not in cfg                                       # o app usa o padrão
    assert cfg["saida_mic"] == "CABLE Input" and cfg["tutorial_visto"] is True


def test_config_bom_e_mantido(tmp_path):
    bom = {"atalhos": {"a.wav": "ctrl+1"}, "atalho_parar": "ctrl+0",
           "volumes": {"a.wav": 80}, "cortes": {}, "desativados": [],
           "saida_mic": "CABLE Input (VB-Audio Virtual Cable)", "saida_fone": "Fones",
           "volume_mic": 80, "volume_fone": 60, "ouvir": True, "sobrepor": False,
           "ao_repetir": "Reiniciar o som", "bandeja": False, "tutorial_visto": True}
    arq = tmp_path / "config.json"
    arq.write_text(json.dumps(bom), encoding="utf-8")
    assert arquivos.ler_config(arq) == bom


def test_salvar_config_e_atomico(tmp_path, monkeypatch):
    # Antes: write_text direto; se o app caísse no meio, o config ficava pela metade.
    arq = tmp_path / "config.json"
    arq.write_text('{"atalhos": {"a.wav": "ctrl+1"}}', encoding="utf-8")

    def falha(*a, **k):
        raise OSError("disco cheio")

    monkeypatch.setattr(arquivos.os, "replace", falha)
    with pytest.raises(OSError):
        arquivos.salvar_config(arq, {"atalhos": {}})
    assert json.loads(arq.read_text(encoding="utf-8")) == {"atalhos": {"a.wav": "ctrl+1"}}
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]     # sem temporários
    monkeypatch.undo()
    arquivos.salvar_config(arq, {"atalhos": {"b.wav": "f5"}})
    assert json.loads(arq.read_text(encoding="utf-8")) == {"atalhos": {"b.wav": "f5"}}


# ----- Adicionar um som com o mesmo nome de outro ---------------------------------------
# Antes: shutil.copy2 sobrescrevia o som que já estava na pasta, sem perguntar.

def test_nome_livre_nao_sobrescreve(tmp_path):
    (tmp_path / "risada.mp3").write_bytes(b"a")
    (tmp_path / "Risada (2).mp3").write_bytes(b"b")
    assert arquivos.nome_livre(tmp_path, "nova.mp3") == "nova.mp3"
    assert arquivos.nome_livre(tmp_path, "risada.mp3") == "risada (3).mp3"
    assert arquivos.nome_livre(tmp_path, "RISADA.mp3") == "RISADA (3).mp3"   # Windows ignora caixa


def test_destino_da_copia(tmp_path):
    pasta = tmp_path / "sons"
    pasta.mkdir()
    (pasta / "risada.mp3").write_bytes(b"original")
    igual = tmp_path / "igual" / "risada.mp3"
    igual.parent.mkdir()
    igual.write_bytes(b"original")
    diferente = tmp_path / "outro" / "risada.mp3"
    diferente.parent.mkdir()
    diferente.write_bytes(b"outro som")
    assert arquivos.destino_da_copia(igual, pasta) is None             # já está lá
    assert arquivos.destino_da_copia(diferente, pasta) == pasta / "risada (2).mp3"
    assert arquivos.destino_da_copia(pasta / "risada.mp3", pasta) is None


# ----- Duas cópias do app abertas ----------------------------------------------------
# Antes: cada uma instalava seu gancho de teclado e o atalho tocava o som duas vezes.

def test_so_uma_instancia(tmp_path):
    a = arquivos.TravaInstancia(tmp_path / "instancia.lock")
    b = arquivos.TravaInstancia(tmp_path / "instancia.lock")
    assert a.adquirir() and not b.adquirir()
    a.liberar()
    assert b.adquirir()
    b.liberar()


def test_sinal_para_mostrar_a_janela(tmp_path):
    sinal = tmp_path / "mostrar.sinal"
    assert not arquivos.receber_sinal(sinal)
    arquivos.enviar_sinal(sinal)
    assert arquivos.receber_sinal(sinal)
    assert not arquivos.receber_sinal(sinal)          # consome o sinal


# ----- Atalhos: um contido no outro ---------------------------------------------------
# Antes: com "ctrl+1" e "ctrl+shift+1" cadastrados, apertar ctrl+shift+1 disparava os dois.

CTRL, SHIFT, UM, DOIS, ALT = {29}, {42, 54}, {2}, {3}, {56}


def test_dispara_so_o_atalho_mais_especifico():
    combos = [([CTRL, UM], "a"), ([CTRL, SHIFT, UM], "b"), ([UM], "c")]
    assert atalhos.disparar(combos, 2, {29, 42, 2}) == ["b"]
    assert atalhos.disparar(combos, 2, {29, 2}) == ["a"]
    assert atalhos.disparar(combos, 2, {2}) == ["c"]


def test_tecla_extra_segurada_ainda_funciona():
    # Comportamento original que precisa continuar: aperte-para-falar (ex.: alt) segurado.
    combos = [([CTRL, UM], "a")]
    assert atalhos.disparar(combos, 2, {56, 29, 2}) == ["a"]


def test_dispara_so_quando_a_tecla_completa_o_atalho():
    combos = [([CTRL, UM], "a")]
    assert atalhos.disparar(combos, 29, {29, 2}) == ["a"]      # ordem inversa também vale
    assert atalhos.disparar(combos, 3, {29, 2, 3}) == []       # tecla que não faz parte


def test_atalhos_iguais_disparam_juntos_se_cadastrados_duas_vezes():
    combos = [([CTRL, UM], "a"), ([CTRL, UM], "b")]
    assert atalhos.disparar(combos, 2, {29, 2}) == ["a", "b"]


# ----- Atalhos: tecla "presa" ---------------------------------------------------------
# Antes: se o Windows engolia o "soltar" de um Ctrl (Win+L, Alt+Tab, UAC), o app achava
# que o Ctrl continuava apertado: "1" sozinho disparava "ctrl+1" e a captura de atalho
# nunca terminava.

def test_remove_modificador_preso():
    pressionadas = {29, 56, 2}            # ctrl e alt "presos", 1 apertado agora
    atalhos.podar_presas(pressionadas, atual=2, apertada=lambda c: c != 29)
    assert pressionadas == {56, 2}


def test_nao_remove_a_tecla_atual_nem_teclas_comuns():
    # Só modificadores (ctrl, shift, alt, win) são conferidos; a tecla atual nunca sai.
    pressionadas = {29, 30, 2}            # ctrl (atual), "a" e "1"
    atalhos.podar_presas(pressionadas, atual=29, apertada=lambda c: False)
    assert pressionadas == {29, 30, 2}


def test_sem_verificador_nada_muda():
    pressionadas = {29, 2}
    atalhos.podar_presas(pressionadas, atual=2, apertada=None)
    assert pressionadas == {29, 2}


# ----- Som longo demais travava o PC ----------------------------------------------------
# Antes: um MP3 de 30 min virava ~700 MB por saída (e o dobro durante a conversão).

def test_tamanho_decodificado():
    assert bytes_decodificados(60, 48000, 2) == 60 * 48000 * 2 * 4
    assert bytes_decodificados(0, 48000, 2) == 0


# ----- Editar som: início depois do fim do arquivo ---------------------------------------
# Antes: aceitava e o som simplesmente não tocava mais ("trecho vazio").

@pytest.mark.parametrize("inicio,fim,duracao,ok", [
    (0, 0, 10, True), (2, 5, 10, True), (2, 0, 10, True), (2, 20, 10, True),
    (12, 0, 10, False), (10, 0, 10, False),          # começa depois (ou no) fim
    (5, 5, 10, False), (5, 3, 10, False), (-1, 0, 10, False),
    (12, 0, 0, True),                                # duração desconhecida: não dá para checar
])
def test_validar_corte(inicio, fim, duracao, ok):
    assert (validar_corte(inicio, fim, duracao) is None) is ok


def test_loop_com_trecho_curtissimo_nao_trava():
    # Proteção extra no Tocador: loop com 0 frames ficava num while infinito.
    from audio import preencher_loop
    saida = np.zeros((8, 1), dtype=np.float32)
    dados = np.array([[0.5]], dtype=np.float32)
    assert preencher_loop(saida, dados, 0) == 0
    assert np.all(saida == 0.5)
    with pytest.raises(ValueError):
        preencher_loop(saida, np.zeros((0, 1), dtype=np.float32), 0)
