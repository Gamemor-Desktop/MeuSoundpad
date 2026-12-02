"""Lógica dos atalhos globais do Meu Soundpad (sem interface, testável).

Os atalhos são verificados "na mão" em vez de usar keyboard.add_hotkey, porque o
add_hotkey só dispara quando APENAS as teclas do atalho estão apertadas. Assim o atalho
funciona mesmo segurando outra tecla, como a do "aperte para falar".
"""

import sys

# Códigos (scan codes) dos modificadores e a tecla virtual do Windows de cada um.
# Só eles são conferidos contra o estado real do teclado: são os que ficam "presos"
# quando o Windows engole o "soltar" (Win+L, Alt+Tab, Ctrl+Alt+Del, janela do UAC).
MODIFICADORES = {29: 0x11, 42: 0xA0, 54: 0xA1, 56: 0x12, 91: 0x5B, 92: 0x5C}


def disparar(combos, codigo, pressionadas):
    """Ações a executar quando a tecla `codigo` foi apertada.

    combos: lista de (teclas, ação); teclas é uma lista de conjuntos de códigos
    (cada conjunto = as variantes de uma tecla, ex.: shift esquerdo/direito).

    Vale o atalho que esta tecla completa, mesmo com teclas extras apertadas. Se mais de
    um vale ao mesmo tempo (ex.: ctrl+1 e ctrl+shift+1), só o mais específico dispara.
    """
    validos = [(teclas, acao) for teclas, acao in combos
               if any(codigo in t for t in teclas)
               and all(t & pressionadas for t in teclas)]
    if not validos:
        return []
    maior = max(len(teclas) for teclas, _ in validos)
    return [acao for teclas, acao in validos if len(teclas) == maior]


def podar_presas(pressionadas, atual, apertada):
    """Tira de `pressionadas` os modificadores que não estão mais apertados de verdade.

    apertada(codigo) -> bool consulta o teclado; None = não dá para consultar."""
    if apertada is None:
        return
    for codigo in [c for c in pressionadas if c in MODIFICADORES and c != atual]:
        if not apertada(codigo):
            pressionadas.discard(codigo)


def verificador_do_sistema():
    """Função que diz se um modificador está fisicamente apertado (só no Windows)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        estado = ctypes.windll.user32.GetAsyncKeyState
    except Exception:
        return None

    def apertada(codigo):
        vk = MODIFICADORES.get(codigo)
        return True if vk is None else bool(estado(vk) & 0x8000)

    return apertada
