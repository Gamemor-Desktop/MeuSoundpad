"""Pastas, configuração e instância única do Meu Soundpad (sem interface, testável)."""

import json
import os
import sys
import tempfile
from pathlib import Path

REINICIAR = "Reiniciar o som"
ALTERNAR = "Alternar tocar/parar"
VOLUME_MAX_SOM = 200


# ----- onde gravar --------------------------------------------------------------

def _pode_escrever(pasta):
    try:
        teste = Path(pasta) / f".teste-escrita-{os.getpid()}"
        teste.write_bytes(b"")
        teste.unlink()
        return True
    except OSError:
        return False


def pasta_alternativa():
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "MeuSoundpad"


def escolher_pasta_dados(app, alternativa):
    """Onde ficam sons/, config.json e o log: ao lado do programa (modo portátil) se der
    para escrever lá; senão (ex.: C:\\Program Files) em %LOCALAPPDATA%\\MeuSoundpad."""
    app = Path(app)
    if _pode_escrever(app):
        return app
    alternativa = Path(alternativa)
    alternativa.mkdir(parents=True, exist_ok=True)
    return alternativa


# ----- config.json ----------------------------------------------------------------

def _numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# Chaves simples: tipo esperado (e valores permitidos, quando houver)
_SIMPLES = {
    "saida_mic": (str, None), "saida_fone": (str, None),
    "volume_mic": ("numero", None), "volume_fone": ("numero", None),
    "ouvir": (bool, None), "sobrepor": (bool, None), "bandeja": (bool, None),
    "tutorial_visto": (bool, None), "ao_repetir": (str, (REINICIAR, ALTERNAR)),
}


def _limpar(bruto):
    """Mantém só o que tem o formato certo. O que não tem some, e o app usa o padrão."""
    cfg = {}
    for chave, (tipo, permitidos) in _SIMPLES.items():
        v = bruto.get(chave)
        ok = _numero(v) if tipo == "numero" else isinstance(v, tipo)
        if ok and (permitidos is None or v in permitidos):
            cfg[chave] = v

    atalhos = bruto.get("atalhos")
    cfg["atalhos"] = ({k: v for k, v in atalhos.items() if isinstance(v, str) and v}
                      if isinstance(atalhos, dict) else {})
    parar = bruto.get("atalho_parar")
    cfg["atalho_parar"] = parar if isinstance(parar, str) else ""

    volumes = bruto.get("volumes")
    cfg["volumes"] = ({k: min(max(v, 0), VOLUME_MAX_SOM) for k, v in volumes.items()
                       if _numero(v)} if isinstance(volumes, dict) else {})

    cortes = {}
    if isinstance(bruto.get("cortes"), dict):
        for nome, c in bruto["cortes"].items():
            if (isinstance(c, dict) and _numero(c.get("inicio", 0)) and c.get("inicio", 0) >= 0
                    and _numero(c.get("fim", 0)) and c.get("fim", 0) >= 0):
                cortes[nome] = {"inicio": float(c.get("inicio", 0)),
                                "fim": float(c.get("fim", 0)),
                                "loop": c.get("loop") is True}
    cfg["cortes"] = cortes

    desativados = bruto.get("desativados")
    cfg["desativados"] = ([n for n in desativados if isinstance(n, str)]
                          if isinstance(desativados, list) else [])

    # Chaves que o app não conhece (de versões futuras) passam adiante sem mexer.
    for chave, v in bruto.items():
        if chave not in cfg and chave not in _SIMPLES and chave not in (
                "atalhos", "atalho_parar", "volumes", "cortes", "desativados"):
            cfg[chave] = v
    return cfg


def ler_config(caminho):
    """Lê o config.json. Se ele estiver quebrado, guarda uma cópia em
    config.json.corrompido (para o usuário não perder os atalhos) e usa o padrão."""
    caminho = Path(caminho)
    try:
        texto = caminho.read_text(encoding="utf-8")
    except OSError:
        return _limpar({})
    try:
        bruto = json.loads(texto)
    except ValueError:
        try:
            caminho.with_name(caminho.name + ".corrompido").write_text(texto, encoding="utf-8")
        except OSError:
            pass
        return _limpar({})
    return _limpar(bruto if isinstance(bruto, dict) else {})


def salvar_config(caminho, dados):
    """Grava num arquivo temporário e troca de uma vez: o config nunca fica pela metade."""
    caminho = Path(caminho)
    fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=caminho.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)
        os.replace(tmp, caminho)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ----- adicionar sons ------------------------------------------------------------

def nome_livre(pasta, nome):
    """'risada.mp3' -> 'risada (2).mp3' se já existir (sem diferenciar maiúsculas)."""
    pasta = Path(pasta)
    existentes = {p.name.lower() for p in pasta.iterdir()} if pasta.is_dir() else set()
    base, ext = Path(nome).stem, Path(nome).suffix
    candidato, n = nome, 2
    while candidato.lower() in existentes:
        candidato = f"{base} ({n}){ext}"
        n += 1
    return candidato


def _mesmo_conteudo(a, b):
    a, b = Path(a), Path(b)
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(1 << 16), fb.read(1 << 16)
            if x != y:
                return False
            if not x:
                return True


def destino_da_copia(origem, pasta):
    """Para onde copiar `origem`. None = não precisa (já está na pasta, igualzinho)."""
    origem, pasta = Path(origem), Path(pasta)
    destino = pasta / origem.name
    if origem.resolve() == destino.resolve():
        return None
    for existente in (pasta.iterdir() if pasta.is_dir() else ()):
        if existente.name.lower() == origem.name.lower():
            if _mesmo_conteudo(origem, existente):
                return None
            return pasta / nome_livre(pasta, origem.name)
    return destino


# ----- uma janela por vez -----------------------------------------------------------

class TravaInstancia:
    """Impede duas cópias do app abertas (cada uma teria seu próprio gancho de teclado e
    os atalhos tocariam tudo em dobro)."""

    def __init__(self, caminho):
        self.caminho = Path(caminho)
        self._arq = None

    def adquirir(self):
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        arq = open(self.caminho, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt
                arq.seek(0)
                msvcrt.locking(arq.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(arq.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            arq.close()
            return False
        self._arq = arq
        return True

    def liberar(self):
        if self._arq is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt
                self._arq.seek(0)
                msvcrt.locking(self._arq.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._arq.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self._arq.close()
        self._arq = None


def enviar_sinal(caminho):
    """A segunda cópia avisa a primeira para aparecer (ex.: estava na bandeja)."""
    try:
        Path(caminho).write_bytes(b"")
    except OSError:
        pass


def receber_sinal(caminho):
    """True (uma vez) se outra cópia pediu para a janela aparecer."""
    try:
        Path(caminho).unlink()
        return True
    except OSError:
        return False
